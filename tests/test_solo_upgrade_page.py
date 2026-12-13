from datetime import timedelta
import pytest
from django.utils import timezone
from django.test import RequestFactory
from django.urls import reverse
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.platform_admin.solo_upgrade import upgrade_preview


@pytest.mark.django_db
def test_upgrade_route_and_private_preview(salon,owner_membership):
    assert reverse("salons_settings:upgrade").endswith("/upgrade/")
    now=timezone.now()
    plan=SubscriptionPlan.objects.create(code="solo-page",name="Solo",product_tier="solo")
    SalonSubscription.objects.create(salon=salon,plan=plan,status="active",starts_at=now-timedelta(days=1),ends_at=now+timedelta(days=29))
    data=upgrade_preview(salon,membership=owner_membership,now=now)
    assert data is not None and not data["can_checkout"]
