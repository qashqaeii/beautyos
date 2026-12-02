from datetime import timedelta
import pytest
from django.test import RequestFactory
from django.utils import timezone
from apps.platform_admin.attribution import FirstTouchMiddleware, capture_registration_attribution, SESSION_KEY, attribution_metrics
from apps.platform_admin.models import MarketingChannel, MarketingCampaign


@pytest.mark.django_db
def test_first_valid_touch_and_verified_registration_record(salon):
    channel = MarketingChannel.objects.create(name="Organic", code="organic", kind="organic")
    today = timezone.localdate()
    campaign = MarketingCampaign.objects.create(name="Test", code="test", channel="organic",
        channel_ref=channel, objective="test", status="active", starts_on=today, ends_on=today+timedelta(days=1))
    request = RequestFactory().get("/", {"utm_campaign": "test", "utm_source": "wrong"})
    request.session = {}
    FirstTouchMiddleware.capture(request)
    assert SESSION_KEY not in request.session
    request = RequestFactory().get("/", {"utm_campaign": "test", "utm_source": "organic"})
    request.session = {}
    FirstTouchMiddleware.capture(request)
    assert request.session[SESSION_KEY]["campaign"] == campaign.pk
    first = capture_registration_attribution(request=request, salon=salon)
    assert first.campaign == campaign
    assert capture_registration_attribution(request=request, salon=salon).pk == first.pk
    assert attribution_metrics()["registered"] == 1
    assert attribution_metrics()["buyers"] == 0
