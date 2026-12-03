import pytest
from django.urls import reverse
from apps.platform_admin.models import SubscriptionPlan
from tests.test_platform_admin import platform_operator, platform_client

@pytest.mark.django_db
def test_subscription_tabs(platform_client):
    url=reverse("platform_admin:subscriptions")
    for tab in ("overview","subscriptions","plans","renewals","orders","history"):
        assert platform_client.get(url,{"tab":tab}).status_code==200

@pytest.mark.django_db
def test_plan_create_is_inactive_by_default(platform_client):
    url=reverse("platform_admin:subscriptions")
    response=platform_client.post(url+"?tab=plans",{"code":"new-plan","name":"New plan","price_toman":500000,"period_days":30,"trial_days":0,"description":""})
    assert response.status_code==302
    assert not SubscriptionPlan.objects.get(code="new-plan").is_active
