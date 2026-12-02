import pytest
from django.utils import timezone
from apps.platform_admin.models import MarketingCampaign, PlatformExpense, CampaignExpenseLink
from apps.platform_admin.marketing_returns import campaign_returns


@pytest.mark.django_db
def test_only_linked_nonvoided_expenses_count():
    today=timezone.localdate()
    c=MarketingCampaign.objects.create(name="test",code="return-test",channel="test",
        objective="test",starts_on=today,ends_on=today)
    expense=PlatformExpense.objects.create(title="test",category="marketing",amount_toman=100,paid_on=today)
    assert campaign_returns()["rows"][0]["roas"] is None
    assert campaign_returns()["unallocated"] == 100
    CampaignExpenseLink.objects.create(expense=expense,campaign=c)
    assert campaign_returns()["rows"][0]["spend"] == 100
    assert campaign_returns()["rows"][0]["cash_return"] == -100
    expense.voided_at=timezone.now()
    expense.save()
    assert campaign_returns()["rows"][0]["roas"] is None
