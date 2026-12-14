import pytest
from django.urls import reverse
from apps.accounts.models import User
from apps.salons.models import SalonMembership
from apps.salons.entitlements import entitlements_for
from apps.platform_admin.models import SalonSubscription


@pytest.mark.django_db
@pytest.mark.parametrize("tier", ["solo", "salon"])
def test_register_workspace_after_otp(client, settings, tier):
    settings.DEBUG = True
    client.post(reverse("accounts:register"), {"phone":"09121115549"})
    code = client.session["dev_otp_code"]
    response = client.post(reverse("accounts:verify"), {"code":code})
    selection = reverse("accounts:register_workspace")
    profile = reverse("accounts:register_profile")
    assert response.url == selection
    assert client.post(profile, {"full_name":"مالک"}).url == selection
    assert client.post(selection, {"workspace_tier":"invalid"}).status_code == 200
    assert client.post(selection, {"workspace_tier":tier}).url == profile
    assert client.post(profile, {"full_name":"مالک", "workspace_tier":"salon" if tier=="solo" else "solo"}).status_code == 302
    salon = SalonMembership.objects.get(user=User.objects.get(phone="+989121115549")).salon
    assert salon.workspace_tier == tier
    assert entitlements_for(salon).is_solo == (tier == "solo")
    assert not SalonSubscription.objects.filter(salon=salon).exists()
