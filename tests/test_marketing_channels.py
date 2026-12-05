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


@pytest.mark.django_db
def test_channel_directory_empty_filter_and_return_context(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:marketing_channels")
    response = client.get(url)
    assert response.status_code == 200
    assert not response.context["has_filters"]
    assert response.context["page"].paginator.count == 0
    assert "channel-clear" not in response.content.decode()
    response = client.get(url, {"q": "missing", "layout": "table"})
    assert response.context["has_filters"]
    assert response.context["layout"] == "table"
    assert "نمایش همه کانال‌ها" in response.content.decode()
    response = client.post(url + "?layout=table&new=1", {"name":"Search","code":"search","kind":"organic","is_active":"on"})
    assert response.status_code == 302
    assert response.url == url + "?layout=table"

@pytest.mark.django_db
def test_channel_directory_counts_and_order(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:marketing_channels")
    first = MarketingChannel.objects.create(name="A", code="a", kind="organic")
    second = MarketingChannel.objects.create(name="B", code="b", kind="paid", is_active=False)
    response = client.get(url)
    assert [item.pk for item in response.context["page"]] == [first.pk, second.pk]
    assert all(item.campaign_count == 0 for item in response.context["page"])
    assert response.context["unmapped"] == 0
    assert response.context["inactive_usage"] == 0


@pytest.mark.django_db
@pytest.mark.parametrize("layout", ["grid", "table"])
@pytest.mark.parametrize("populated", [False, True])
def test_channel_layout_has_distinct_results(client, admin_user, layout, populated):
    client.force_login(admin_user)
    if populated:
        MarketingChannel.objects.create(name="Instagram", code="ig", kind="organic")
    response = client.get(reverse("platform_admin:marketing_channels"), {"layout": layout})
    assert response.status_code == 200
    html = response.content.decode()
    assert 'id="channel-results-grid"' in html
    assert 'id="channel-results-table"' in html
    assert 'class="sales-team-table channel-directory-table"' in html
    hidden = "grid" if layout == "table" else "table"
    assert f'id="channel-results-{hidden}" class="channel-results" hidden' in html
    if populated:
        assert 'class="pc-panel channel-card"' in html
        assert "<th>Instagram</th>" in html
    else:
        assert 'colspan="7"' in html
