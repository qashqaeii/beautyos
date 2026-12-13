from datetime import timedelta

import pytest

from apps.core.utils.dates import parse_jalali_date
from apps.finance import solo_monthly


@pytest.mark.parametrize("today, selected, expected", [
    ("1403/12/01", "1403/12/01", None),
    ("1403/12/15", "1404/01/01", None),
    ("1404/01/10", "1404/01/10", ("1404/01/01", "1404/01/09", "1403/12/01", "1403/12/09")),
    ("1404/02/01", "1404/01/15", ("1404/01/01", "1404/01/31", "1403/12/01", "1403/12/30")),
    ("1403/01/31", "1403/01/15", ("1403/01/01", "1403/01/29", "1402/12/01", "1402/12/29")),
])
def test_monthly_comparison_boundaries(monkeypatch, today, selected, expected):
    calls = []

    def projection(salon, span, *, include_current_balances):
        assert include_current_balances is False
        calls.append((span["start_date"], span["end_date"]))
        return {"total_earned": 100, "net_received": 80, "other_cost": 40,
                "specialist_cost": 10, "operating_estimate": 50}

    monkeypatch.setattr(solo_monthly, "finance_dashboard", projection)
    result = solo_monthly.monthly_review(object(), parse_jalali_date(selected), today=parse_jalali_date(today))
    if expected is None:
        assert result is None and not calls
    else:
        dates = tuple(map(parse_jalali_date, expected))
        assert calls == [dates[:2], dates[2:]]
        assert len(result["rows"]) == 4
        assert result["rows"][2]["current"] == 50
        assert all(row["difference"] == 0 and row["percent"] == 0 for row in result["rows"])


def test_monthly_review_negative_baseline(monkeypatch):
    values = iter([
        {"total_earned": 100, "net_received": 80, "other_cost": 40, "specialist_cost": 10, "operating_estimate": 50},
        {"total_earned": 0, "net_received": -10, "other_cost": 20, "specialist_cost": 0, "operating_estimate": -20},
    ])
    monkeypatch.setattr(solo_monthly, "finance_dashboard", lambda *a, **kw: next(values))
    day = parse_jalali_date("1404/02/10")
    result = solo_monthly.monthly_review(object(), day, today=day)
    assert result["rows"][0]["percent"] is None
    assert result["rows"][1]["percent"] is None
    assert result["rows"][3]["percent"] is None
    assert result["rows"][3]["difference"] == 70


@pytest.mark.django_db
def test_financial_integrity_and_tenant_isolation(salon, salon_b, owner_membership):
    from uuid import uuid4
    from django.utils import timezone
    from apps.appointments.models import Appointment
    from apps.customers.models import Customer
    from apps.dashboard.role_services import day_bounds
    from apps.expenses.models import Expense
    from apps.finance.dashboard import finance_dashboard, _chart
    from apps.finance.models import Payment, Refund
    from apps.services.models import Service
    from apps.staff.models import StaffProfile

    day = timezone.localdate() - timedelta(days=1)
    start, end = day_bounds(day)
    span = {"start_dt": start, "end_dt": end, "start_date": day, "end_date": day}
    staff, _ = StaffProfile.objects.get_or_create(salon=salon, membership=owner_membership)
    customer = Customer.objects.create(salon=salon, full_name="مشتری مالی", phone="+989121115521")
    other = Customer.objects.create(salon=salon_b, full_name="مشتری دیگر", phone="+989121115522")
    service = Service.objects.create(salon=salon, name="خدمت آزمایشی", duration_minutes=60, price_toman=600000)
    at = start + timedelta(hours=10)
    visit = Appointment.objects.create(salon=salon, customer=customer, staff=staff, service=service,
        start_at=at, end_at=at+timedelta(hours=2), completed_at=at+timedelta(hours=2),
        status=Appointment.Status.COMPLETED, price_toman=600000)
    Appointment.objects.create(salon=salon, customer=customer, staff=staff, service=service,
        start_at=at+timedelta(hours=3), end_at=at+timedelta(hours=3),
        status=Appointment.Status.COMPLETED, price_toman=300000)
    receipt = Payment.objects.create(salon=salon, customer=customer, appointment=visit,
        total_amount_toman=600000, paid_amount_toman=400000, status=Payment.Status.PARTIAL)
    Payment.objects.filter(pk=receipt.pk).update(created_at=at)
    refund = Refund.objects.create(salon=salon, payment=receipt, request_key=uuid4(),
        amount_toman=50000, reason="تست")
    Refund.objects.filter(pk=refund.pk).update(created_at=at)
    foreign = Payment.objects.create(salon=salon_b, customer=other,
        total_amount_toman=900000, paid_amount_toman=900000, status=Payment.Status.PAID)
    Payment.objects.filter(pk=foreign.pk).update(created_at=at)
    Expense.objects.create(salon=salon, expense_date=day, category=Expense.Category.RENT, amount_toman=100000)
    Expense.objects.create(salon=salon, expense_date=day, category=Expense.Category.INVENTORY_PURCHASE, amount_toman=200000)
    Expense.objects.create(salon=salon_b, expense_date=day, category=Expense.Category.RENT, amount_toman=999000)

    before = (Payment.objects.count(), Refund.objects.count(), Expense.objects.count(), Appointment.objects.count())
    data = finance_dashboard(salon, span, include_current_balances=False)
    assert data["received"] == 400000
    assert data["refunded"] == 50000
    assert data["net_received"] == 350000
    assert data["earned"] == 900000
    assert data["expenses"] == 300000
    assert data["inventory_purchases"] == 200000
    assert data["general_expenses"] == 100000
    assert data["operating_estimate"] == data["total_earned"] - data["other_cost"] - data["specialist_cost"]
    row = data["service_rows"][0]
    assert row["count"] == 2
    assert row["timed_count"] == 1
    assert row["average_revenue"] == 450000
    assert row["revenue_per_hour"] == 300000
    chart = _chart(Payment.scoped(salon).filter(pk=receipt.pk), Expense.scoped(salon),
        day, day, refunds=Refund.scoped(salon))
    assert chart["rows"][0]["net_received"] == 350000
    assert chart["rows"][0]["expense"] == 300000
    refund_only = _chart(Payment.scoped(salon).none(), Expense.scoped(salon).none(),
        day, day, refunds=Refund.scoped(salon))
    assert refund_only["has_data"]
    assert refund_only["rows"][0]["net_received"] == -50000
    assert before == (Payment.objects.count(), Refund.objects.count(), Expense.objects.count(), Appointment.objects.count())
