"""Commercial capabilities, independent of identity and subscription validity.

Existing and unassigned salons keep legacy capabilities. A Solo subscription's
product tier remains effective even after expiry; expiry must not unlock team
features. Access/payment enforcement is a separate concern.
"""
from dataclasses import dataclass

from django.utils import timezone


@dataclass(frozen=True)
class SalonEntitlements:
    tier: str
    permanent_seats: int | None
    team_commissions: bool
    guest_providers: bool

    @property
    def is_solo(self):
        return self.tier == "solo"


SALON = SalonEntitlements("salon", None, True, False)
# Guest provider workflow is not released yet, and its limit is not approved.
SOLO = SalonEntitlements("solo", 1, False, False)


def entitlements_for(salon):
    from apps.platform_admin.models import SalonSubscription
    if salon is None:
        return SALON
    subscription = SalonSubscription.objects.filter(salon=salon).select_related("plan").first()
    # A real subscription always wins. Before purchase, honor the immutable
    # onboarding choice without inventing a paid or trial subscription.
    tier = subscription.plan.product_tier if subscription else salon.workspace_tier
    return SOLO if tier == "solo" else SALON


def validate_solo_eligibility(salon):
    """Do not silently deactivate users or discard history on a downgrade."""
    from apps.salons.models import SalonMembership, SalonInvitation
    members = SalonMembership.objects.filter(salon=salon, is_active=True)
    if members.exclude(role=SalonMembership.Role.OWNER).exists() or members.count() > 1:
        raise ValueError("برای پلن متخصص مستقل، ابتدا اعضای فعال تیم را تعیین تکلیف کنید.")
    if SalonInvitation.objects.filter(salon=salon, status=SalonInvitation.Status.PENDING,
                                     expires_at__gte=timezone.now()).exists():
        raise ValueError("ابتدا دعوت‌نامه‌های باز سالن را لغو کنید.")


def require_team_invitation(salon):
    if entitlements_for(salon).is_solo:
        raise ValueError("افزودن عضو دائمی در پلن متخصص مستقل ممکن نیست؛ برای همکاری تیمی پلن سالن را انتخاب کنید.")
