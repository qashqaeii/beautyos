from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, SubscriptionPaidPeriod

@pytest.mark.django_db
def test_credit_workspace_superuser_read_only(client, salon, admin_user, owner_membership):
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="credit-workspace",name="Solo",product_tier="solo")
    sub=SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now-timedelta(days=1),ends_at=now+timedelta(days=29))
    url=reverse("platform_admin:subscriptions")+"?tab=credit"
    client.force_login(owner_membership.user)
    assert client.get(url).status_code==403
    client.force_login(admin_user)
    response=client.get(url+"&detail="+str(sub.pk))
    assert response.status_code==200
    assert response["Cache-Control"]=="private, no-store"
    assert response.context["credit_detail"]["status"]=="unpaid"
    assert client.post(url,{"action":"assign"}).status_code==405
    assert not SubscriptionPaidPeriod.objects.filter(subscription=sub).exists()
