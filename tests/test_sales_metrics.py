from uuid import uuid4
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SalesLead, PlatformSubscriptionOrder, SubscriptionPlan
from apps.platform_admin.sales_metrics import sales_metrics


@pytest.mark.django_db
def test_manual_won_and_pending_order_are_not_revenue(salon):
    SalesLead.objects.create(name="manual", stage="won")
    SalesLead.objects.create(name="linked", salon=salon, source="website")
    plan = SubscriptionPlan.objects.create(code="metrics", name="metrics")
    order = PlatformSubscriptionOrder.objects.create(salon=salon, plan=plan, request_key=uuid4(), amount_toman=1000, period_days=30)
    report = sales_metrics()
    assert report["receipts"] == 0
    assert report["conversion"] == 0
    order.status = PlatformSubscriptionOrder.Status.VERIFIED
    order.verified_at = timezone.now()
    order.provider = "test"
    order.provider_reference = "metrics-test"
    order.save()
    report = sales_metrics()
    assert report["receipts"] == 1000
    assert report["paid_orders"] == 1
    assert report["conversion"] == 50


@pytest.mark.django_db
def test_dashboard_access_and_empty_state(client, admin_user, owner_membership):
    url = reverse("platform_admin:sales_dashboard")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    response = client.get(url, {"days": "invalid"})
    assert response.status_code == 200
    assert response.context["days"] == 30
    assert response.context["conversion"] is None
