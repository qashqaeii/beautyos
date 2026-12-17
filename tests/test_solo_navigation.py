from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription


@pytest.mark.django_db
def test_solo_navigation_and_management(client, salon, owner_membership):
    plan = SubscriptionPlan.objects.create(code="solo-nav-test", name="Solo", product_tier="solo")
    now = timezone.now()
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    response = client.get(reverse("dashboard:management"))
    assert response.status_code == 200
    assert response.context["solo_navigation"]
    assert "partials/solo_nav.html" in [t.name for t in response.templates]
    icons = {link["icon"] for link in response.context["links"]}
    assert not icons.intersection({"percent", "user-plus", "clipboard-check", "clipboard-list"})
    assert {"wallet", "scissors", "user-round"}.issubset(icons)


@pytest.mark.django_db
def test_legacy_owner_keeps_team_navigation(client, salon, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    response = client.get(reverse("dashboard:management"))
    assert response.status_code == 200
    assert not response.context["solo_navigation"]
    assert "partials/solo_nav.html" not in [t.name for t in response.templates]
    assert "percent" in {link["icon"] for link in response.context["links"]}



@pytest.mark.django_db
def test_solo_reception_is_primary_navigation_and_shared_workspace(client, salon, owner_membership):
    plan = SubscriptionPlan.objects.create(code="solo-reception-nav", name="Solo", product_tier="solo")
    now = timezone.now()
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    desk_url = reverse("reception:desk")
    response = client.get(desk_url)
    assert response.status_code == 200
    assert response.context["solo_navigation"]
    html = response.content.decode()
    assert f'href="{desk_url}" class="nav-link nav-link-active"' in html
    assert f'href="{desk_url}" class="maison-mobile-bar__link is-active"' in html
    assert "پذیرش مشتری، خدمات و تسویه حساب سالن شخصی" in html
    assert "receipt-dialog.js" in html
    assert "dashboard/reception_desk.html" in [t.name for t in response.templates]
    # Existing direct list URLs remain accessible for old bookmarks.
    assert client.get(reverse("appointments:list")).status_code == 200
