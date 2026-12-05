import pytest
from django.urls import reverse
from django.utils import timezone
from apps.core.utils.dates import jalali_ym_for_date
from apps.platform_admin.models import PlatformMonthlyBudget, PlatformExpense
from apps.platform_admin.platform_budget import month_report


@pytest.mark.django_db
def test_budget_validation_and_actuals(client, admin_user, owner_membership):
    url = reverse("platform_admin:platform_budget")
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
    assert client.post(url, {"receipts_target": 1000, "expense_limit": 500, "marketing_limit": 501}).status_code == 200
    assert not PlatformMonthlyBudget.objects.exists()
    assert client.post(url, {"receipts_target": 1000, "expense_limit": 500, "marketing_limit": 200}).status_code == 302
    PlatformExpense.objects.create(title="test", category="marketing", amount_toman=100, paid_on=timezone.localdate())
    year, month = jalali_ym_for_date(timezone.localdate())
    report = month_report(year, month)
    assert report["spent"] == 100
    assert report["marketing"] == 100
    assert report["lines"][1]["variance"] == 400
    assert report["lines"][2]["variance"] == 100


def test_budget_controls_distinguish_missing_zero_and_exceeded():
    from apps.platform_admin.platform_budget import budget_controls
    report = {"budget": None, "elapsed": 10, "length": 30, "forecast": None,
              "lines": [{"label": "receipts", "actual": 0, "target": None, "variance": None},
                        {"label": "expense", "actual": 10, "target": 0, "variance": -10},
                        {"label": "marketing", "actual": 10, "target": 20, "variance": 10}]}
    result = budget_controls(report)
    assert result["controls"][0]["ratio"] is None
    assert result["controls"][1]["ratio"] is None
    assert result["controls"][2]["ratio"] == 50
    assert any(a["level"] == "danger" for a in result["alerts"])
    assert not result["scenarios"]
