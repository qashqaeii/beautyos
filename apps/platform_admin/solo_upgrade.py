"""Read-only upgrade readiness. No price conversion or entitlement mutation."""
from math import ceil

from django.utils import timezone

from apps.platform_admin.models import SalonSubscription, SubscriptionPlan, PlatformSubscriptionOrder
from apps.salons.models import SalonMembership


def upgrade_preview(salon, *, membership, now=None):
    now = now or timezone.now()
    if (not membership or membership.salon_id != salon.pk
            or not membership.is_active or membership.role != SalonMembership.Role.OWNER):
        return None
    subscription = SalonSubscription.objects.filter(salon=salon).select_related("plan").first()
    if not subscription or subscription.plan.product_tier != SubscriptionPlan.ProductTier.SOLO:
        return None
    remaining_days = max(0, ceil((subscription.ends_at - now).total_seconds() / 86400))
    active = (subscription.starts_at <= now < subscription.ends_at and
              (subscription.status == SalonSubscription.Status.ACTIVE or
               (subscription.status == SalonSubscription.Status.TRIAL and
                subscription.trial_ends_at is not None and subscription.trial_ends_at > now)))
    pending = PlatformSubscriptionOrder.objects.filter(salon=salon,
        status=PlatformSubscriptionOrder.Status.PENDING).exists()
    plans = list(SubscriptionPlan.objects.filter(product_tier=SubscriptionPlan.ProductTier.SALON,
        is_active=True, price_toman__gt=0, period_days__gt=0).order_by("price_toman","pk"))
    blockers = []
    if not salon.is_active:
        blockers.append("کسب‌وکار غیرفعال است.")
    if pending:
        blockers.append("ابتدا وضعیت سفارش پرداخت‌نشده را مشخص کنید.")
    if not plans:
        blockers.append("در حال حاضر پلن سالن قابل خرید وجود ندارد.")
    # A quote must not implicitly convert unused Solo time to Salon time.
    blockers.append("سیاست مبلغ ارتقا و اعتبار باقی‌مانده هنوز تأیید نشده است.")
    return {
        "subscription": subscription, "remaining_days": remaining_days,
        "currently_valid": active, "plans": plans, "pending_order": pending,
        "can_checkout": False, "blockers": blockers,
    }
