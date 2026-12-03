import pytest
from django.urls import reverse
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, PlatformSubscriptionOrder, SubscriptionChangeLog
from tests.test_platform_admin import platform_operator, platform_client

@pytest.mark.django_db
def test_gift_assignment_no_payment(platform_client,salon):
    plan=SubscriptionPlan.objects.create(code="gift-test",name="Gift",period_days=30,is_active=True)
    url=reverse("platform_admin:subscriptions")+"?tab=subscriptions"
    data={"action":"assign","salon":salon.pk,"plan":plan.pk,"kind":"gift","reason":"تخصیص هدیه آزمایشی مدیر"}
    assert platform_client.post(url,data).status_code==302
    sub=SalonSubscription.objects.get(salon=salon)
    assert sub.status=="active"
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
    assert SubscriptionChangeLog.objects.filter(subscription=sub).count()==1
    platform_client.post(url,data)
    assert SubscriptionChangeLog.objects.filter(subscription=sub).count()==1

@pytest.mark.django_db
def test_unassigned_tab(platform_client,salon):
    response=platform_client.get(reverse("platform_admin:subscriptions"),{"tab":"subscriptions","scope":"unassigned"})
    assert response.status_code==200
    assert salon in response.context["page"].object_list
