from datetime import timedelta
from uuid import uuid4
import pytest
from django.utils import timezone
from apps.platform_admin.models import PlatformSubscriptionOrder, SubscriptionPlan, PlatformExpense
from apps.platform_admin.unit_economics import unit_economics


@pytest.mark.django_db
def test_first_purchase_counts_and_missing_costs(salon, salon_b):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="unit-test", name="test")
    for i, (s, age) in enumerate([(salon, 60), (salon, 2), (salon_b, 1)]):
        PlatformSubscriptionOrder.objects.create(salon=s, plan=plan, request_key=uuid4(),
            amount_toman=1000, period_days=30, status="verified", verified_at=now-timedelta(days=age),
            provider="test", provider_reference=f"unit-{i}")
    report = unit_economics(now=now)
    assert report["new_buyers"] == 1
    assert report["lifetime_buyers"] == 2
    assert report["cac"] is None
    assert report["observed_value"] == 1500
    PlatformExpense.objects.create(title="marketing", category="marketing", amount_toman=600,
        paid_on=timezone.localdate(now))
    report = unit_economics(now=now)
    assert report["cac"] == 600
    assert report["predictive_ltv"] is None
    assert report["marketing_roi"] is None
