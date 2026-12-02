import pytest
from django.urls import reverse
from apps.platform_admin.models import MarketingChannel, MarketingCampaign


@pytest.mark.django_db
def test_channel_registry_and_explicit_campaign_link(client, admin_user, owner_membership):
    url = reverse("platform_admin:marketing_channels")
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.post(url, {"name": "Organic", "code": "organic", "kind": "organic", "is_active": "on"}).status_code == 302
    channel = MarketingChannel.objects.get()
    payload = {"name": "test", "code": "campaign-test", "channel_ref": channel.pk,
        "objective": "test", "starts_on": "1405/09/01", "ends_on": "1405/09/30",
        "budget_toman": 5000, "target_leads": 10, "status": "draft"}
    assert client.post(reverse("platform_admin:marketing_campaign_new"), payload).status_code == 302
    campaign = MarketingCampaign.objects.get()
    assert campaign.channel_ref == channel
    assert campaign.channel == "organic"
    assert client.get(url).status_code == 200
