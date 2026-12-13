"""Fail-closed preflight for future atomic upgrade settlement.

This module cannot charge, reserve credit, accept payment proof, consume a draft
or mutate a subscription. A production settlement implementation requires an
approved pricing policy, a durable allocation ledger and a registered gateway.
"""
from django.core.exceptions import ValidationError
from django.db import transaction
from django.utils import timezone

from apps.platform_admin.models import (
    SalonSubscription, SubscriptionPlan, SubscriptionUpgradeDraft, PlatformSubscriptionOrder,
)
from apps.platform_admin.upgrade_drafts import draft_is_current
from apps.salons.models import Salon, SalonMembership


@transaction.atomic
def inspect_upgrade_settlement(*, salon, membership, draft_id):
    """Lock the relevant rows and return a non-authorizing readiness snapshot."""
    salon = Salon.objects.select_for_update().get(pk=salon.pk)
    if not salon.is_active or not membership or not SalonMembership.objects.filter(
            pk=membership.pk, salon=salon, role=SalonMembership.Role.OWNER, is_active=True).exists():
        raise ValidationError("ارتقا برای این حساب در دسترس نیست.")
    sub = SalonSubscription.objects.select_for_update().filter(salon=salon).first()
    if not sub:
        raise ValidationError("اشتراک مبدأ موجود نیست.")
    draft = SubscriptionUpgradeDraft.objects.select_for_update().filter(
        pk=draft_id, subscription=sub).first()
    if not draft:
        raise ValidationError("پیش‌نویس معتبر یافت نشد.")
    target = SubscriptionPlan.objects.select_for_update().get(pk=draft.target_plan_id)
    now = timezone.now()
    if not draft_is_current(draft, now=now):
        raise ValidationError("پیش‌نویس منقضی یا نامعتبر است.")
    if sub.plan.product_tier != "solo" or target.product_tier != "salon":
        raise ValidationError("مسیر ارتقا معتبر نیست.")
    # Arithmetic is checked in the database as well as at this boundary.
    if (draft.applied_credit_toman > draft.credit_toman
            or draft.applied_credit_toman + draft.payable_toman != draft.list_price_toman):
        raise ValidationError("مبالغ پیش‌نویس معتبر نیست.")
    blockers = ["سیاست مالی و دفتر ثبت مصرف اعتبار هنوز تأیید نشده است."]
    if draft.credit_toman > draft.applied_credit_toman:
        blockers.append("اعتبار مازاد نیازمند تعیین تکلیف است.")
    if draft.payable_toman == 0:
        blockers.append("فرایند ارتقای بدون پرداخت هنوز تعریف نشده است.")
    from apps.platform_admin.payment_gateways import SUPPORTED_PROVIDERS
    if not SUPPORTED_PROVIDERS:
        blockers.append("درگاه پرداخت فعال وجود ندارد.")
    return {"draft_id": draft.pk, "subscription_id": sub.pk,
            "payable_toman": draft.payable_toman, "expires_at": draft.expires_at,
            "can_settle": False, "blockers": blockers}


def settle_upgrade(*, salon, membership, draft_id):
    """Explicit closed boundary; callers cannot mistake preflight for settlement."""
    inspect_upgrade_settlement(salon=salon,membership=membership,draft_id=draft_id)
    raise ValidationError("تسویه ارتقای پلن هنوز فعال نشده است.")
