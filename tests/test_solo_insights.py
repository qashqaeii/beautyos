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
