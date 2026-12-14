from datetime import timedelta

import pytest
from django.utils import timezone

from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.entitlements import entitlements_for, require_team_invitation, validate_solo_eligibility
from apps.customers.models import Customer


@pytest.mark.django_db
def test_solo_expiry_and_upgrade_preserve_customer_history(salon, owner_membership):
    now = timezone.now()
    solo = SubscriptionPlan.objects.create(code="release-solo", name="Solo", product_tier="solo")
    team = SubscriptionPlan.objects.create(code="release-team", name="Salon", product_tier="salon")
    validate_solo_eligibility(salon)
    subscription = SalonSubscription.objects.update_or_create(salon=salon, defaults={
        "plan":solo,"status":"active","starts_at":now-timedelta(days=31),"ends_at":now-timedelta(days=1),
    })[0]
    customer = Customer.objects.create(salon=salon,full_name="مشتری محفوظ",phone="+989121115547")
    assert entitlements_for(salon).is_solo
    assert entitlements_for(salon).permanent_seats == 1
    assert not entitlements_for(salon).team_commissions
    with pytest.raises(ValueError):
        require_team_invitation(salon)
    subscription.plan = team
    subscription.ends_at = now+timedelta(days=30)
    subscription.save(update_fields=["plan","ends_at","updated_at"])
    assert not entitlements_for(salon).is_solo
    assert entitlements_for(salon).team_commissions
    require_team_invitation(salon)
    assert Customer.scoped(salon).filter(pk=customer.pk).exists()
    assert owner_membership.is_active
