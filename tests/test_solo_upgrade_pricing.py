from datetime import timedelta
import pytest
from django.utils import timezone
from django.core.exceptions import ValidationError
from apps.platform_admin.upgrade_pricing import prorated_credit, simulate_upgrade
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription, PlatformSubscriptionOrder


def test_proration_exact_integer_and_bounds():
    start=timezone.now()
    end=start+timedelta(days=30)
    assert prorated_credit(paid_toman=900000,start=start,end=end,now=start+timedelta(days=10))==600000
    assert prorated_credit(paid_toman=900000,start=start,end=end,now=end)==0
    assert prorated_credit(paid_toman=900000,start=start,end=end,now=start-timedelta(days=1))==900000
    with pytest.raises(ValidationError):
        prorated_credit(paid_toman=-1,start=start,end=end,now=start)


@pytest.mark.django_db
def test_unproven_paid_credit_is_not_guessed(salon,owner_membership):
    now=timezone.now()
    solo=SubscriptionPlan.objects.create(code="solo-price",name="Solo",product_tier="solo",price_toman=900000)
    team=SubscriptionPlan.objects.create(code="salon-price",name="Salon",product_tier="salon",price_toman=1800000,is_active=True)
    SalonSubscription.objects.create(salon=salon,plan=solo,status="active",starts_at=now-timedelta(days=10),ends_at=now+timedelta(days=20))
    quote=simulate_upgrade(salon=salon,membership=owner_membership,target_plan_id=team.pk,now=now)
    assert quote["credit_toman"] is None and quote["payable_toman"] is None
    assert not quote["can_checkout"]
    assert not PlatformSubscriptionOrder.objects.filter(salon=salon).exists()
