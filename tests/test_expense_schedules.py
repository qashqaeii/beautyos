import pytest
from django.urls import reverse
from django.utils import timezone
from apps.core.utils.dates import parse_jalali_date, to_jalali
from apps.platform_admin.expense_schedules import next_due_date
from apps.platform_admin.models import PlatformExpenseSchedule, PlatformExpense
from apps.platform_admin.platform_expenses import expense_summary


def test_jalali_anchor_restores_after_short_month():
    short = next_due_date(parse_jalali_date("1405/06/31"), 1, 31)
    assert to_jalali(short) == "1405/07/30"
    restored = next_due_date(short, 6, 31)
    assert to_jalali(restored) == "1406/01/31"


@pytest.mark.django_db
def test_schedule_never_creates_cash_until_confirmed_and_replay_is_rejected(client, admin_user):
    today = timezone.localdate()
    item = PlatformExpenseSchedule.objects.create(title="server", category="hosting", expected_toman=100,
        anchor_day=1, next_due=today)
    assert expense_summary()["total"] == 0
    client.force_login(admin_user)
    url = reverse("platform_admin:expense_schedule_pay", args=[item.pk])
    payload = {"due": today.isoformat(), "amount": "120", "paid_on": to_jalali(today), "reference": "test", "confirmed": "on"}
    assert client.post(url, payload).status_code == 302
    assert client.post(url, payload).status_code == 400
    assert PlatformExpense.objects.count() == 1
    assert expense_summary()["total"] == 120


@pytest.mark.django_db
def test_schedule_workspace_modal_and_upcoming(client, admin_user):
    from datetime import timedelta
    client.force_login(admin_user)
    url = reverse("platform_admin:expense_schedules")
    today = timezone.localdate()
    response = client.post(url, {"title":"server", "category":"hosting", "expected_toman":"1,000", "interval_months":"3", "next_due":(today+timedelta(days=3)).isoformat()})
    assert response.status_code == 302
    response = client.get(url, {"state":"upcoming", "new":"1"})
    assert response.status_code == 200
    assert response.context["show_form"]
    assert response.context["cards"][3][1] == 1000
    assert response.context["page"].paginator.count == 1
    assert PlatformExpense.objects.count() == 0
    assert b'id="sub-plan-dialog"' in response.content
