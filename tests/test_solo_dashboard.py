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


@pytest.mark.django_db
def test_personal_workspace_setup_and_quick_actions(client, salon, owner_membership):
    from apps.inventory.models import InventoryItem
    salon.workspace_tier = "solo"
    salon.public_phone = ""
    salon.save(update_fields=["workspace_tier", "public_phone"])
    InventoryItem.objects.create(salon=salon, name="مواد تست", quantity=1, minimum_quantity=2)
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    response = client.get(reverse("dashboard:home"))
    assert response.status_code == 200
    assert len(response.context["solo_setup_checks"]) == 4
    assert response.context["solo_setup_percent"] == response.context["solo_setup_done"] * 25
    assert not response.context["solo_setup_complete"]
    assert response.context["solo_stock"]["low"] == 1
    html = response.content.decode()
    assert "راه‌اندازی سالن من" in html
    assert "مدیریت سالن زیبایی شخصی" in html
    assert reverse("customers:create") in html
    assert reverse("expenses:create") in html
    assert reverse("inventory:list") in html


@pytest.mark.django_db
def test_personal_dashboard_uses_operational_partitions_without_empty_charts(client, salon, owner_membership):
    salon.workspace_tier = "solo"
    salon.is_accepting_bookings = False
    salon.save(update_fields=["workspace_tier", "is_accepting_bookings"])
    client.force_login(owner_membership.user)
    session = client.session
    session["active_salon_id"] = str(salon.pk)
    session.save()
    html = client.get(reverse("dashboard:home")).content.decode()
    assert 'class="overview-analytics-grid solo-day-grid"' in html
    assert 'class="overview-analytics-grid solo-business-grid"' in html
    assert 'class="overview-panel solo-action-panel"' in html
    assert 'id="solo-public-booking-url"' not in html
    assert 'id="overview-revenue-title"' not in html
    assert 'id="overview-status-title"' not in html
    assert reverse("dashboard:solo_insights") in html
