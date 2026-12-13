from datetime import timedelta
import pytest
from django.utils import timezone
from apps.accounts.models import User
from apps.platform_admin.models import SubscriptionPlan, SalonSubscription
from apps.salons.models import SalonMembership
from apps.salons.entitlements import entitlements_for, validate_solo_eligibility
from apps.salons.invitations import create_invitation


@pytest.mark.django_db
def test_solo_blocks_permanent_invites_even_after_expiration(salon, owner_membership):
    assert not entitlements_for(salon).is_solo
    plan = SubscriptionPlan.objects.create(code="solo-entitlement-test", name="Solo", product_tier="solo")
    now = timezone.now()
    SalonSubscription.objects.create(salon=salon, plan=plan, status="expired",
                                     starts_at=now-timedelta(days=60), ends_at=now-timedelta(days=30))
    assert entitlements_for(salon).permanent_seats == 1
    with pytest.raises(ValueError, match="عضو دائمی"):
        create_invitation(salon=salon, inviter=owner_membership.user, phone="09121234567", role="specialist")


@pytest.mark.django_db
def test_solo_downgrade_never_removes_existing_team(salon, owner_membership):
    user = User.objects.create_user(phone="+989121239874")
    member = SalonMembership.objects.create(salon=salon, user=user, role="specialist")
    with pytest.raises(ValueError):
        validate_solo_eligibility(salon)
    member.refresh_from_db()
    assert member.is_active
