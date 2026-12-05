from datetime import timedelta
from uuid import uuid4
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.conversion_funnel import funnel_metrics
from apps.platform_admin.models import (MarketingChannel, MarketingCampaign, RegistrationAttribution,
    PlatformActivityEvent, PlatformSubscriptionOrder, SubscriptionPlan)


@pytest.mark.django_db
def test_funnel_excludes_immature_and_counts_ordered_milestones(salon, salon_b):
    now=timezone.now()
    channel=MarketingChannel.objects.create(name="Test",code="test",kind="organic")
    campaign=MarketingCampaign.objects.create(name="Test",code="test",channel="test",
        channel_ref=channel,objective="test",starts_on=timezone.localdate(now)-timedelta(days=60),
        ends_on=timezone.localdate(now))
    registered=now-timedelta(days=20)
    for s,when in ((salon,registered),(salon_b,now-timedelta(days=1))):
        record=RegistrationAttribution.objects.create(salon=s,campaign=campaign,channel=channel,
            source="test",campaign_code="test",touched_at=when)
        RegistrationAttribution.objects.filter(pk=record.pk).update(created_at=when)
    salon.settings.onboarding_completed_at=registered+timedelta(days=1)
    salon.settings.save(update_fields=["onboarding_completed_at"])
    PlatformActivityEvent.objects.create(salon=salon,kind=PlatformActivityEvent.Kind.APPOINTMENT_COMPLETED,
        occurred_at=registered+timedelta(days=2))
    plan=SubscriptionPlan.objects.create(code="funnel-test",name="test")
    order=PlatformSubscriptionOrder.objects.create(salon=salon,plan=plan,request_key=uuid4(),
        amount_toman=1000,period_days=30,status="verified",verified_at=registered+timedelta(hours=1),
        provider="test",provider_reference="funnel-test")
    report=funnel_metrics(days=90,horizon=7,now=now)
    assert report["pending"] == 1
    assert report["totals"] == {"registered":1,"setup":1,"activated":1,"purchased":0,"any_paid":1}
    assert report["outside_path"] == 1
    order.verified_at=registered+timedelta(days=3)
    order.save(update_fields=["verified_at"])
    assert funnel_metrics(days=90,horizon=7,now=now)["conversion"] == 100


@pytest.mark.django_db
def test_funnel_access_and_empty(client,admin_user,owner_membership):
    url=reverse("platform_admin:conversion_funnel")
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    response=client.get(url)
    assert response.status_code == 200
    assert response.context["conversion"] is None


@pytest.mark.django_db
def test_empty_funnel_has_no_fake_rates_or_bottleneck():
    report=funnel_metrics(days=90,horizon=30,source="not-present",detail="setup")
    assert report["bottleneck"] is None
    assert report["trend"] == []
    assert report["details"].paginator.count == 0
    assert all(stage["rate"] is None for stage in report["stages"])
