from datetime import timedelta

import pytest
from django.utils import timezone

from apps.appointments.models import Appointment
from apps.customers.models import Customer
from apps.dashboard.solo_insights import appointment_insights
from apps.services.models import Service
from apps.staff.models import StaffProfile


@pytest.mark.django_db
def test_appointment_insights_scope_and_status(salon, salon_b, owner_membership):
    now = timezone.localtime().replace(hour=10, minute=0, second=0, microsecond=0)
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon, name="مانیکور", duration_minutes=30, price_toman=500000)
    customer = Customer.objects.create(salon=salon, full_name="مشتری", phone="+989121115512")
    for offset, status in enumerate([Appointment.Status.COMPLETED, Appointment.Status.CANCELLED, Appointment.Status.NO_SHOW]):
        start = now + timedelta(minutes=30 * offset)
        Appointment.objects.create(salon=salon, staff=staff, service=service, customer=customer,
            start_at=start, end_at=start+timedelta(minutes=30), status=status, price_toman=500000)
    end = now + timedelta(hours=2)
    result = appointment_insights(salon=salon, start=now, end=end)
    assert result["totals"] == dict(scheduled=3, completed=1, cancelled=1, no_show=1, completed_booked_value=500000)
    assert result["services"][0]["booked_value"] == 500000
    assert result["hours"] == [{"hour": 10, "visits": 1, "booked_value": 500000}]
    assert appointment_insights(salon=salon_b, start=now, end=end)["totals"]["scheduled"] == 0
    assert appointment_insights(salon=salon, start=now-timedelta(hours=1), end=now)["totals"]["scheduled"] == 0
    with pytest.raises(ValueError):
        appointment_insights(salon=salon, start=end, end=now)
    with pytest.raises(ValueError):
        appointment_insights(salon=salon, start=now, end=now+timedelta(days=367))


@pytest.mark.django_db
def test_financial_insights_uses_shared_projection(salon, salon_b):
    from apps.dashboard.solo_insights import financial_insights
    from apps.dashboard.role_services import day_bounds
    from apps.finance.dashboard import finance_dashboard
    from apps.finance.models import Payment

    today = timezone.localdate()
    first = today - timedelta(days=2)
    customer = Customer.objects.create(salon=salon, full_name="مشتری مالی", phone="+989121115513")
    other = Customer.objects.create(salon=salon_b, full_name="مشتری دیگر", phone="+989121115514")
    for tenant, person, day, amount in (
        (salon, customer, first, 120000),
        (salon, customer, first-timedelta(days=3), 100000),
        (salon_b, other, first, 900000),
    ):
        receipt = Payment.objects.create(salon=tenant, customer=person,
            total_amount_toman=amount, paid_amount_toman=amount, status=Payment.Status.PAID)
        start, _ = day_bounds(day)
        Payment.objects.filter(pk=receipt.pk).update(created_at=start+timedelta(hours=12))

    result = financial_insights(salon=salon, first=first, last=today)
    assert result["previous_first"] == first-timedelta(days=3)
    assert result["previous_last"] == first-timedelta(days=1)
    assert result["metrics"]["received"] == {
        "current": 120000, "previous": 100000,
        "difference": 20000, "change_percent": 20.0,
    }
    start, _ = day_bounds(first)
    _, end = day_bounds(today)
    existing = finance_dashboard(salon, {"start_dt": start, "end_dt": end,
        "start_date": first, "end_date": today})
    for key, metric in result["metrics"].items():
        assert metric["current"] == existing[key]
    assert result["includes_partial_today"]
    assert financial_insights(salon=salon_b, first=first, last=today)["metrics"]["received"]["change_percent"] is None
    with pytest.raises(ValueError):
        financial_insights(salon=salon, first=first, last=today+timedelta(days=1))
    with pytest.raises(ValueError):
        financial_insights(salon=salon, first=today, last=first)


@pytest.mark.django_db
def test_customer_insights_cadence_and_follow_up(salon, salon_b, owner_membership):
    from apps.dashboard.solo_insights import customer_insights
    from apps.dashboard.role_services import day_bounds

    today = timezone.localdate()
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    service = Service.objects.create(salon=salon, name="خدمت آزمایشی", duration_minutes=30, price_toman=100000)

    def customer(index, tenant=salon, **kwargs):
        return Customer.objects.create(salon=tenant, full_name=f"مشتری {index}",
            phone=f"+989121116{index:03d}", **kwargs)

    def visit(person, days_ago, status=Appointment.Status.COMPLETED, hour=10):
        start, _ = day_bounds(today-timedelta(days=days_ago))
        start += timedelta(hours=hour)
        return Appointment.objects.create(salon=salon, customer=person, staff=staff,
            service=service, start_at=start, end_at=start+timedelta(minutes=30),
            status=status, price_toman=100000)

    overdue = customer(1)
    booked = customer(2, marketing_consent=True)
    loyal = customer(3)
    empty = customer(4)
    stale = customer(5)
    deleted = customer(6, is_deleted=True)
    other = customer(7, tenant=salon_b)
    for person, offsets in ((overdue, [75,55,35]), (booked, [75,55,35]),
                            (loyal, [45,25,5]), (stale, [200,180,160])):
        for offset in offsets:
            visit(person, offset)
    visit(loyal, 5, hour=12)
    visit(booked, -3, status=Appointment.Status.CONFIRMED)
    visit(empty, 10, status=Appointment.Status.CANCELLED)
    visit(deleted, 10)
    result = customer_insights(salon=salon)
    assert result["segments"] == {"no_recent_history":1, "one_visit":0,
        "returning":0, "loyal":1, "overdue":2, "long_overdue":1}
    assert result["visited_customers"] == 4
    assert result["repeat_rate"] == 100.0
    assert result["median_visit_gap_days"] == 20
    assert result["follow_up_count"] == 2
    rows = result["follow_up_candidates"]
    assert [row["customer_id"] for row in rows] == [stale.pk, overdue.pk]
    assert rows[1]["cadence_days"] == 20
    assert rows[1]["next_suggested_day"] == today-timedelta(days=15)
    assert rows[1]["marketing_consent"] is False
    assert result["loyal_customers"][0]["visit_days"] == 3
    assert len(customer_insights(salon=salon, limit=1)["follow_up_candidates"]) == 1
    assert customer_insights(salon=salon_b)["segments"]["no_recent_history"] == 1
    with pytest.raises(ValueError):
        customer_insights(salon=salon, limit=0)
    with pytest.raises(ValueError):
        customer_insights(salon=salon, as_of=today-timedelta(days=1))


@pytest.mark.django_db
def test_capacity_insights_clips_hours_merges_bookings_and_excludes_leave(salon, salon_b, owner_membership):
    from datetime import time
    from apps.dashboard.solo_insights import capacity_insights
    from apps.dashboard.role_services import day_bounds
    from apps.staff.models import StaffWorkHours, StaffTimeOff
    from apps.salons.models import SalonWorkHours

    day = timezone.localdate() + timedelta(days=2)
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    staff.is_bookable = True
    staff.save(update_fields=["is_bookable"])
    for d in (day, day+timedelta(days=1)):
        weekday = (d.weekday()+2)%7
        StaffWorkHours.objects.update_or_create(staff=staff, weekday=weekday,
            defaults={"salon":salon,"start_time":time(9),"end_time":time(17),"is_closed":False})
        SalonWorkHours.objects.update_or_create(salon=salon, weekday=weekday,
            defaults={"start_time":time(10),"end_time":time(16),"is_closed":False})
    StaffTimeOff.objects.create(salon=salon, staff=staff,
        start_date=day+timedelta(days=1),end_date=day+timedelta(days=1))
    service = Service.objects.create(salon=salon,name="ظرفیت",duration_minutes=60,price_toman=100000)
    customer = Customer.objects.create(salon=salon,full_name="مشتری ظرفیت",phone="+989121115515")
    midnight,_=day_bounds(day)
    for a,b,status in ((9,11,Appointment.Status.CONFIRMED),
                       (10,12,Appointment.Status.CONFIRMED),
                       (13,14,Appointment.Status.CANCELLED)):
        Appointment.objects.create(salon=salon,staff=staff,customer=customer,service=service,
            start_at=midnight+timedelta(hours=a),end_at=midnight+timedelta(hours=b),
            status=status,price_toman=100000)
    result=capacity_insights(salon=salon,staff_id=staff.pk,first=day,last=day+timedelta(days=1))
    first,second=result["days"]
    assert first["capacity_minutes"]==360
    assert first["occupied_minutes"]==120
    assert first["future_free_minutes"]==240
    assert first["future_gaps"]==[(midnight+timedelta(hours=12),midnight+timedelta(hours=16))]
    assert first["utilization_percent"]==33.3
    assert second["capacity_minutes"]==0
    assert second["utilization_percent"] is None
    assert result["totals"]["capacity_minutes"]==360
    with pytest.raises(ValueError):
        capacity_insights(salon=salon_b,staff_id=staff.pk,first=day,last=day)
    with pytest.raises(ValueError):
        capacity_insights(salon=salon,staff_id=staff.pk,first=day,last=day+timedelta(days=92))


@pytest.mark.django_db
def test_guest_insights_separates_visit_value_and_recorded_cash(salon, salon_b):
    from datetime import time
    from uuid import uuid4
    from apps.dashboard.solo_insights import guest_insights
    from apps.dashboard.role_services import day_bounds
    from apps.staff.models import GuestProvider, GuestVisit, GuestVisitObligation, GuestVisitPayment
    from apps.commissions.models import CommissionEntry

    day = timezone.localdate()-timedelta(days=2)
    guest = GuestProvider.objects.create(salon=salon,name="همکار")
    profile = StaffProfile.objects.create(salon=salon,guest=guest,is_bookable=False)
    service = Service.objects.create(salon=salon,name="خدمت مهمان",duration_minutes=30,price_toman=500000)
    customer = Customer.objects.create(salon=salon,full_name="مشتری مهمان",phone="+989121115516")
    start,_ = day_bounds(day)
    for index,mode in enumerate(("percent","fixed","rent")):
        visit = GuestVisit.objects.create(salon=salon,guest=guest,day=day,
            start_time=time(9+index*2),end_time=time(11+index*2),
            mode=mode,amount=30 if mode=="percent" else 100000)
        at = start+timedelta(hours=9+index*2)
        appt = Appointment.objects.create(salon=salon,guest_visit=visit,staff=profile,
            service=service,customer=customer,start_at=at,end_at=at+timedelta(minutes=30),
            status=Appointment.Status.COMPLETED,price_toman=500000)
        CommissionEntry.objects.update_or_create(appointment=appt,defaults={
            "salon":salon,"staff":profile,"base_amount_toman":500000,
            "commission_amount_toman":150000 if mode=="percent" else 0,
            "status":CommissionEntry.Status.RECOGNIZED})
        if mode!="percent":
            obligation = GuestVisitObligation.objects.create(salon=salon,visit=visit,
                kind=mode,amount_toman=100000)
            GuestVisitPayment.objects.create(salon=salon,obligation=obligation,
                request_key=uuid4(),amount_toman=40000)
    GuestVisit.objects.create(salon=salon,guest=guest,day=day,start_time=time(16),
        end_time=time(17),mode="fixed",amount=100000,cancelled=True)
    result = guest_insights(salon=salon,first=day,last=day)
    assert len(result["visits"])==3
    assert result["guests"][0]["scheduled_minutes"]==360
    assert result["guests"][0]["completed_services"]==3
    assert result["modes"]["percent"]["commission_cost"]==150000
    assert result["modes"]["fixed"]["fixed_due"]==60000
    assert result["modes"]["rent"]["rent_received"]==40000
    assert result["modes"]["rent"]["rent_due"]==60000
    assert result["modes"]["rent"]["booked_service_value"]==500000
    assert result["guests"][0]["missing_commission_count"]==0
    assert not guest_insights(salon=salon_b,first=day,last=day)["guests"]
    with pytest.raises(ValueError):
        guest_insights(salon=salon,first=day,last=timezone.localdate()+timedelta(days=1))


@pytest.mark.django_db
def test_revenue_forecast_history_guard_and_weekday_scenarios(salon, salon_b, owner_membership):
    from uuid import uuid4
    from apps.dashboard.solo_insights import revenue_forecast
    from apps.dashboard.role_services import day_bounds
    from apps.finance.models import Payment, Refund

    today = timezone.localdate()
    customer = Customer.objects.create(salon=salon, full_name="مشتری پیش‌بینی", phone="+989121115517")
    other = Customer.objects.create(salon=salon_b, full_name="مشتری دیگر", phone="+989121115518")
    assert not revenue_forecast(salon=salon)["sufficient_history"]
    for offset in range(1,57):
        day = today-timedelta(days=offset)
        start,_ = day_bounds(day)
        receipt = Payment.objects.create(salon=salon,customer=customer,
            total_amount_toman=100000,paid_amount_toman=100000,status=Payment.Status.PAID)
        Payment.objects.filter(pk=receipt.pk).update(created_at=start+timedelta(hours=10))
        refund = Refund.objects.create(salon=salon,payment=receipt,request_key=uuid4(),
            amount_toman=10000,reason="استرداد آزمایشی")
        Refund.objects.filter(pk=refund.pk).update(created_at=start+timedelta(hours=11))
    Payment.objects.create(salon=salon_b,customer=other,total_amount_toman=900000,
        paid_amount_toman=900000,status=Payment.Status.PAID)
    staff,_ = StaffProfile.objects.get_or_create(salon=salon,membership=owner_membership)
    service = Service.objects.create(salon=salon,name="خدمت آینده",duration_minutes=30,price_toman=500000)
    start,_ = day_bounds(today+timedelta(days=1))
    for status,hour in ((Appointment.Status.CONFIRMED,10),(Appointment.Status.CANCELLED,11)):
        at=start+timedelta(hours=hour)
        Appointment.objects.create(salon=salon,staff=staff,service=service,customer=customer,
            start_at=at,end_at=at+timedelta(minutes=30),status=status,price_toman=500000)
    result=revenue_forecast(salon=salon)
    assert result["sufficient_history"] and result["data_support"]=="substantial"
    assert result["receipt_days"]==56 and result["observed_weeks"]==8
    assert result["trend_percent"]==0
    for horizon in result["horizons"]:
        expected=90000*horizon["days"]
        assert horizon["net_receipt_scenarios"]==dict.fromkeys(("conservative","baseline","optimistic"),expected)
        assert horizon["future_booking_count"]==1
        assert horizon["future_booked_value"]==500000
    assert revenue_forecast(salon=salon_b)["horizons"][0]["net_receipt_scenarios"] is None
    with pytest.raises(ValueError):
        revenue_forecast(salon=salon,as_of=today-timedelta(days=1))


def test_business_advice_priorities_and_safety_guards():
    from apps.dashboard.solo_insights import business_advice
    customers = {"follow_up_candidates": [
        {"customer_id":1,"marketing_consent":False,"has_upcoming_booking":False},
        {"customer_id":2,"marketing_consent":True,"has_upcoming_booking":True},
        {"customer_id":3,"marketing_consent":True,"has_upcoming_booking":False},
    ]}
    financial = {"includes_partial_today":False,
        "metrics":{"net_received":{"previous":100000,"change_percent":-20,"difference":-20000},
                   "general_expenses":{"previous":100000,"change_percent":25,"difference":25000}},
        "current_receivables":50000,
        "service_contribution":[{"name":"خدمت","count":3,"contribution":-10000}]}
    day=timezone.localdate()
    capacity={"busiest_days":[{"day":day-timedelta(days=i),"utilization_percent":90} for i in (1,2,3)],
        "future_capacity_days":[{"day":day+timedelta(days=1),"future_free_minutes":180}],
        "schedule_basis":"current_weekly_hours"}
    guests={"guests":[{"guest_id":1,"active":True,"presence_count":3,"completed_services":3,
        "missing_commission_count":0,"unconfirmed_fixed_or_rent":0},
        {"guest_id":2,"active":True,"presence_count":3,"completed_services":3,
        "missing_commission_count":0,"unconfirmed_fixed_or_rent":1}]}
    forecast={"sufficient_history":False,"receipt_days":3,"observed_weeks":1}
    inputs=dict(customers=customers,financial=financial,capacity=capacity,guests=guests,forecast=forecast)
    result=business_advice(**inputs,limit=20)
    actions=result["actions"]
    by_code={a["code"]:a for a in actions}
    assert len(actions)==10
    assert [a["priority"] for a in actions]==sorted(a["priority"] for a in actions)
    assert by_code["customer_followup"]["evidence"]["customer_ids"]==[3]
    assert by_code["guest_review"]["evidence"]["guest_ids"]==[1]
    assert by_code["guest_obligation_review"]["priority"]==1
    assert business_advice(**inputs,limit=1)["actions"]==actions[:1]
    financial["includes_partial_today"]=True
    codes={a["code"] for a in business_advice(**inputs,limit=20)["actions"]}
    assert "receipt_decline" not in codes and "expense_increase" not in codes
    with pytest.raises(ValueError):
        business_advice(**inputs,limit=0)


@pytest.mark.django_db
def test_finance_comparison_skips_current_balance_queries(salon):
    from django.db import connection
    from django.test.utils import CaptureQueriesContext
    from apps.finance.dashboard import finance_dashboard
    from apps.dashboard.role_services import day_bounds

    day = timezone.localdate()-timedelta(days=1)
    start,end = day_bounds(day)
    ctx = {"start_dt":start,"end_dt":end,"start_date":day,"end_date":day}
    with CaptureQueriesContext(connection) as full:
        normal = finance_dashboard(salon,ctx)
    with CaptureQueriesContext(connection) as compact:
        comparison = finance_dashboard(salon,ctx,include_current_balances=False)
    assert len(compact) < len(full)
    for field in ("received","refunded","net_received","earned","total_earned",
        "general_expenses","material_total","specialist_cost","product_cost",
        "inventory_purchases","guest_fixed","guest_rent","operating_estimate"):
        assert normal[field] == comparison[field]
