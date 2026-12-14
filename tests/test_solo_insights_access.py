import pytest
from django.urls import reverse
from django.utils import timezone
from datetime import timedelta
from apps.accounts.models import User
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership


@pytest.mark.django_db
def test_solo_insights_access(client, salon, owner_membership):
    url = reverse("dashboard:solo_insights")
    assert client.get(url).status_code == 302
    client.force_login(owner_membership.user)
    assert client.get(url).status_code == 403
    now = timezone.now()
    plan = SubscriptionPlan.objects.create(code="solo-insights-access", name="Solo", product_tier="solo")
    SalonSubscription.objects.create(salon=salon, plan=plan, status="active", starts_at=now, ends_at=now+timedelta(days=30))
    response = client.get(url, {"period":"invalid"})
    assert response.status_code == 200
    assert response.context["period"] == "30"
    assert response.context["last"] == timezone.localdate()-timedelta(days=1)
    assert response.context["performance"]["totals"]["scheduled"] == 0
    assert response.context["forecast"]["sufficient_history"] is False
    assert client.post(url, {}).status_code == 405
    for role, phone in ((SalonMembership.Role.RECEPTIONIST, "+989121116501"), (SalonMembership.Role.SPECIALIST, "+989121116502"), (SalonMembership.Role.MANAGER, "+989121116503")):
        user = User.objects.create_user(phone=phone, full_name="کاربر آزمون")
        SalonMembership.objects.create(salon=salon,user=user,role=role)
        client.force_login(user)
        assert client.get(url).status_code == 403
