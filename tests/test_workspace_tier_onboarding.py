import pytest
from django.urls import reverse
from apps.accounts.models import User
from apps.salons.models import Salon
from apps.salons.entitlements import entitlements_for
from apps.platform_admin.models import SalonSubscription


@pytest.mark.django_db
@pytest.mark.parametrize("tier", ["solo", "salon"])
def test_new_owner_selects_workspace_without_fake_subscription(client, tier):
    user = User.objects.create_user(phone="+989121115549", full_name="مالک جدید")
    client.force_login(user)
    first = reverse("salons_onboarding:wizard", kwargs={"step":1})
    second = reverse("salons_onboarding:wizard", kwargs={"step":2})
    assert client.post(first, {"name":"سالن تست", "workspace_tier":"invalid"}).status_code == 200
    assert client.get(second).status_code == 302
    assert client.post(first, {"name":"سالن تست", "workspace_tier":tier}).status_code == 302
    assert client.post(second, {"slug":"tier-test", "public_phone":"09121112233", "city":"تهران"}).status_code == 302
    salon = Salon.objects.get(slug="tier-test")
    assert salon.workspace_tier == tier
    assert entitlements_for(salon).is_solo == (tier == "solo")
    assert not SalonSubscription.objects.filter(salon=salon).exists()
    assert client.get(reverse("salons_onboarding:wizard", kwargs={"step":4})).context["solo_setup"] == (tier == "solo")
    # Returning to onboarding must not change an existing salon's commercial tier.
    assert client.post(first, {"name":"سالن تست", "workspace_tier":"salon" if tier=="solo" else "solo"}).status_code == 302
    salon.refresh_from_db()
    assert salon.workspace_tier == tier


@pytest.mark.django_db
def test_legacy_create_post_cannot_bypass_existing_membership(client, owner_membership):
    client.force_login(owner_membership.user)
    before = Salon.objects.count()
    response = client.post(reverse("salons_onboarding:create"), {"name": "سالن اضافی", "slug": "unexpected-salon"})
    # Legacy endpoint is a GET-only redirect; direct writes must be rejected.
    assert response.status_code == 405
    assert Salon.objects.count() == before
