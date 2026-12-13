from datetime import timedelta
import pytest
from django.utils import timezone
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, PlatformSubscriptionOrder
from apps.platform_admin.solo_upgrade import upgrade_preview
from apps.salons.entitlements import entitlements_for
from apps.salons.models import SalonMembership


@pytest.mark.django_db
def test_upgrade_preview_is_read_only_and_owner_scoped(salon,salon_b,owner_membership):
    now=timezone.now()
    solo=SubscriptionPlan.objects.create(code="solo-preview",name="Solo",product_tier="solo")
    team=SubscriptionPlan.objects.create(code="team-preview",name="Salon",product_tier="salon",is_active=True,price_toman=500000,period_days=30)
    SubscriptionPlan.objects.create(code="hidden-preview",name="Hidden",product_tier="salon",is_active=False,price_toman=100000,period_days=30)
    sub=SalonSubscription.objects.create(salon=salon,plan=solo,status="active",starts_at=now-timedelta(days=10),ends_at=now+timedelta(days=20))
    preview=upgrade_preview(salon,membership=owner_membership,now=now)
    assert preview["remaining_days"]==20
    assert preview["currently_valid"]
    assert preview["plans"]==[team]
    assert not preview["can_checkout"]
    assert upgrade_preview(salon_b,membership=owner_membership,now=now) is None
    sub.refresh_from_db()
    assert sub.plan_id==solo.pk and entitlements_for(salon).is_solo
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
