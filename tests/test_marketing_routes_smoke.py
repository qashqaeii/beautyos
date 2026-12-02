import pytest
from django.urls import reverse

ROUTES = ("growth_dashboard", "marketing_campaigns", "marketing_campaign_new",
          "marketing_channels", "marketing_attribution", "conversion_funnel",
          "marketing_returns", "audience_segments", "subscription_coupons",
          "referrals", "growth_experiments", "utm_builder")


@pytest.mark.django_db
@pytest.mark.parametrize("route", ROUTES)
def test_marketing_pages_render_and_restrict_access(client, admin_user, owner_membership, route):
    url = reverse("platform_admin:" + route)
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    client.force_login(admin_user)
    assert client.get(url).status_code == 200
