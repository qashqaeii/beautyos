import pytest
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from uuid import uuid4
from apps.platform_admin.models import SalesLead, SubscriptionPlan, PlatformSubscriptionOrder
from apps.platform_admin.growth_dashboard import growth_metrics


@pytest.mark.django_db
def test_growth_distinguishes_manual_won_and_verified_purchase(salon):
    lead = SalesLead.objects.create(name="linked", source="organic", salon=salon)
    SalesLead.objects.create(name="manual", source="manual", stage="won")
    plan = SubscriptionPlan.objects.create(code="growth-test", name="test")
    order = PlatformSubscriptionOrder.objects.create(salon=salon, plan=plan, request_key=uuid4(),
        amount_toman=1000, period_days=30)
    assert growth_metrics()["totals"]["purchased"] == 0
    order.status = "verified"
    order.verified_at = lead.created_at + timedelta(seconds=1)
    order.provider = "test"
    order.provider_reference = "growth-test"
    order.save()
    report = growth_metrics(now=order.verified_at + timedelta(seconds=1))
    assert report["totals"] == {"total": 2, "linked": 1, "purchased": 1}
    assert report["ratio"] == 50


@pytest.mark.django_db
def test_growth_dashboard_private(client, admin_user, owner_membership):
    url = reverse("platform_admin:growth_dashboard")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
