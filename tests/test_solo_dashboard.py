from datetime import timedelta
import pytest
from django.urls import reverse
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription


@pytest.mark.django_db
def test_solo_owner_home_uses_shared_dashboard(client, salon, owner_membership):
    plan = SubscriptionPlan.objects.create(code="solo-dashboard-test", name="Solo", product_tier="solo")
    now = timezone.now()
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 200
    assert response.context["solo_workspace"]
    assert not response.context["analytics"]["staff_visible"]
    assert "dashboard/solo_workspace.html" in [t.name for t in response.templates]
    assert "میز کار من" in response.content.decode()


@pytest.mark.django_db
def test_legacy_owner_home_keeps_overview(client, salon, owner_membership):
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 200
    assert "dashboard/overview.html" in [t.name for t in response.templates]
    assert "dashboard/solo_workspace.html" not in [t.name for t in response.templates]
