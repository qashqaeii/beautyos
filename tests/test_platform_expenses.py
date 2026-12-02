import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import PlatformExpense
from apps.platform_admin.platform_expenses import expense_summary
from apps.core.utils.dates import to_jalali


@pytest.mark.django_db
def test_expenses_are_private_and_void_retains_record(client, admin_user, owner_membership):
    url = reverse("platform_admin:platform_expenses")
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
    response = client.post(url, {"title": "سرور", "category": "hosting", "amount_toman": 10000,
        "paid_on": to_jalali(timezone.localdate())})
    assert response.status_code == 302
    expense = PlatformExpense.objects.get()
    assert expense_summary()["total"] == 10000
    void = reverse("platform_admin:platform_expense_void", args=[expense.pk])
    assert client.get(void).status_code == 405
    assert client.post(void, {"reason": "x"}).status_code == 400
    assert client.post(void, {"reason": "ثبت اشتباه سند"}).status_code == 302
    expense.refresh_from_db()
    assert expense.voided_by == admin_user
    assert expense_summary()["total"] == 0
    assert PlatformExpense.objects.count() == 1
