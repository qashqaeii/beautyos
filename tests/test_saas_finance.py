from datetime import timedelta
from uuid import uuid4
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SalonSubscription, SubscriptionPlan, PlatformSubscriptionOrder
from apps.platform_admin.saas_finance import finance_metrics


@pytest.mark.django_db
def test_recurring_estimate_uses_verified_snapshot_not_catalog_price(salon):
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="finance-test", name="test", price_toman=999999, period_days=90)
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now-timedelta(days=1), ends_at=now+timedelta(days=89))
    order = PlatformSubscriptionOrder.objects.create(salon=salon, plan=plan, request_key=uuid4(), amount_toman=90000, period_days=90)
    report = finance_metrics(now=now)
    assert report["receipts"] == 0
    assert report["mrr"] is None
    assert report["missing"] == 1
    order.status = "verified"
    order.verified_at = now
    order.provider = "test"
    order.provider_reference = "finance-test"
    order.save()
    report = finance_metrics(now=now)
    assert report["receipts"] == 90000
    assert report["mrr"] == 30000
    assert report["arr"] == 360000


@pytest.mark.django_db
def test_finance_dashboard_private(client, admin_user, owner_membership):
    url = reverse("platform_admin:saas_finance")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
