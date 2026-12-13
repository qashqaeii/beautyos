"""Internal draft snapshots only; no checkout, reservation of money or settlement."""
from datetime import timedelta
from uuid import UUID
from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction
from django.utils import timezone
from apps.platform_admin.models import SubscriptionUpgradeDraft, SalonSubscription, SubscriptionPlan, PlatformSubscriptionOrder
from apps.platform_admin.upgrade_pricing import simulate_upgrade
from apps.salons.models import Salon, SalonMembership

DRAFT_LIFETIME = timedelta(minutes=15)  # technical preview TTL, not a commercial guarantee


@transaction.atomic
def create_upgrade_draft(*, salon, membership, target_plan_id, request_key):
    try:
        key = UUID(str(request_key))
    except (ValueError, TypeError, AttributeError) as exc:
        raise ValidationError("شناسه درخواست معتبر نیست.") from exc
    salon = Salon.objects.select_for_update().get(pk=salon.pk)
    if not membership or not SalonMembership.objects.filter(pk=membership.pk, salon=salon,
            is_active=True, role=SalonMembership.Role.OWNER).exists() or not salon.is_active:
        raise ValidationError("ارتقا برای این حساب در دسترس نیست.")
    membership = SalonMembership.objects.get(pk=membership.pk)
    sub = SalonSubscription.objects.select_for_update().filter(salon=salon).first()
    if not sub:
        raise ValidationError("اشتراک مبدأ موجود نیست.")
    now = timezone.now()
    existing = SubscriptionUpgradeDraft.objects.filter(request_key=key).first()
    if existing:
        if existing.subscription_id != sub.pk or existing.target_plan_id != target_plan_id:
            raise ValidationError("شناسه درخواست برای پیش‌نویس دیگری استفاده شده است.")
        if not draft_is_current(existing, now=now):
            raise ValidationError("پیش‌نویس دیگر معتبر نیست؛ برآورد جدید دریافت کنید.")
        return existing, False
    target = SubscriptionPlan.objects.select_for_update().filter(pk=target_plan_id).first()
    if not target:
        raise ValidationError("پلن مقصد موجود نیست.")
    if PlatformSubscriptionOrder.objects.filter(salon=salon, status=PlatformSubscriptionOrder.Status.PENDING).exists():
        raise ValidationError("ابتدا وضعیت سفارش پرداخت‌نشده را مشخص کنید.")
    quote = simulate_upgrade(salon=salon,membership=membership,target_plan_id=target.pk,now=now)
    if quote["credit_toman"] is None:
        raise ValidationError("اعتبار اشتراک نیازمند تطبیق سوابق است.")
    # Supersede all prior drafts, including an unused valid draft.
    SubscriptionUpgradeDraft.objects.filter(subscription=sub,canceled_at__isnull=True).update(canceled_at=now,updated_at=now)
    try:
        with transaction.atomic():
            draft = SubscriptionUpgradeDraft.objects.create(subscription=sub,source_plan_id=sub.plan_id,target_plan=target,
                request_key=key,source_updated_at=sub.updated_at,source_ends_at=sub.ends_at,
                target_period_days=target.period_days,list_price_toman=quote["list_price_toman"],
                credit_toman=quote["credit_toman"],applied_credit_toman=quote["applied_credit_toman"],
                payable_toman=quote["payable_toman"],expires_at=now+DRAFT_LIFETIME)
    except IntegrityError as exc:
        # Roll back the outer transaction, including superseded drafts.
        if SubscriptionUpgradeDraft.objects.filter(request_key=key).exists():
            raise ValidationError("شناسه درخواست قبلاً استفاده شده است.") from exc
        raise
    return draft, True


def draft_is_current(draft, *, now=None):
    now = now or timezone.now()
    if draft.canceled_at or draft.expires_at <= now:
        return False
    sub = SalonSubscription.objects.filter(pk=draft.subscription_id,plan_id=draft.source_plan_id,
        plan__product_tier="solo",updated_at=draft.source_updated_at,ends_at=draft.source_ends_at,
        salon__is_active=True).first()
    return bool(sub and SubscriptionPlan.objects.filter(pk=draft.target_plan_id,
        product_tier="salon",is_active=True,price_toman=draft.list_price_toman,
        period_days=draft.target_period_days).exists()
        and not PlatformSubscriptionOrder.objects.filter(salon_id=sub.salon_id,
            status=PlatformSubscriptionOrder.Status.PENDING).exists())
