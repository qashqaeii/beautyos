import pytest
from django.urls import reverse
from apps.platform_admin.models import MarketingCampaign


@pytest.mark.django_db
def test_campaign_creation_validation_and_permissions(client, admin_user, owner_membership):
    url = reverse("platform_admin:marketing_campaign_new")
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    payload = {"name": "test", "code": "test-campaign", "channel": "organic",
        "objective": "test", "starts_on": "1405/09/01", "ends_on": "1405/08/01",
        "budget_toman": 5000, "target_leads": 10, "status": "draft"}
    assert client.post(url, payload).status_code == 200
    assert not MarketingCampaign.objects.exists()
    payload["ends_on"] = "1405/09/30"
    assert client.post(url, payload).status_code == 302
    item = MarketingCampaign.objects.get()
    assert item.updated_by == admin_user
    assert client.get(reverse("platform_admin:marketing_campaigns")).status_code == 200
    assert client.get(reverse("platform_admin:marketing_campaign_edit", args=[item.pk])).status_code == 200
    assert client.post(url, payload).status_code == 200
    assert MarketingCampaign.objects.count() == 1


@pytest.mark.django_db
def test_campaign_modal_accepts_iso_dates_and_grouped_budget(client, admin_user):
    client.force_login(admin_user)
    url = reverse("platform_admin:marketing_campaign_new")
    response = client.get(url)
    assert response.status_code == 200
    assert response.context["show_form"]
    assert b'id="sub-plan-dialog"' in response.content
    assert response.context["form"].fields["starts_on"].widget.attrs["portal_target"] == "#sub-plan-dialog"
    response = client.post(url, {"name":"modal", "code":"modal-test", "channel":"organic", "objective":"Lead Generation", "starts_on":"2026-12-05", "ends_on":"2026-12-31", "budget_toman":"۱٬۰۰۰٬۰۰۰", "target_leads":20, "status":"draft"})
    assert response.status_code == 302
    assert MarketingCampaign.objects.get(code="modal-test").budget_toman == 1000000
