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


@pytest.mark.django_db
def test_channel_directory_filters_and_modal(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:marketing_channels")
    active = MarketingChannel.objects.create(name="Instagram", code="ig", kind="organic", is_active=True)
    MarketingChannel.objects.create(name="Ads", code="ads", kind="paid", is_active=False)
    response = client.get(url, {"q":"Instagram", "kind":"organic", "state":"active", "layout":"table"})
    assert response.status_code == 200
    assert list(response.context["page"]) == [active]
    assert response.context["layout"] == "table"
    assert not response.context["show_form"]
    assert client.get(url, {"new":"1"}).context["show_form"]
    edit = reverse("platform_admin:marketing_channel_edit", args=[active.pk])
    assert client.get(edit).context["form"].fields["code"].disabled
    response = client.post(edit, {"name":"Instagram updated","code":"changed","kind":"organic","is_active":"on"})
    assert response.status_code == 302
    active.refresh_from_db()
    assert active.code == "ig"
    assert active.name == "Instagram updated"
