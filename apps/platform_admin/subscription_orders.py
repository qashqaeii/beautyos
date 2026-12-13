"""Create pending SaaS orders without ever granting access or recording revenue."""
from uuid import UUID

from django.core.exceptions import ValidationError
from django.db import IntegrityError, transaction

from apps.platform_admin.models import PlatformSubscriptionOrder, SubscriptionPlan


@transaction.atomic
def create_pending_order(*, salon, plan_id, request_key, coupon_code=None):
    try:
        request_key = UUID(str(request_key))
    except (ValueError, AttributeError, TypeError) as exc:
        raise ValidationError("شناسه درخواست معتبر نیست.") from exc

    from apps.salons.models import Salon
    from apps.platform_admin.models import SubscriptionCoupon, CouponRedemption
    from apps.platform_admin.subscription_coupons import discount_for_order
    from apps.platform_admin.upgrade_guard import require_same_tier_purchase
    Salon.objects.select_for_update().get(pk=salon.pk)
    if coupon_code is not None and (not isinstance(coupon_code, str) or len(coupon_code) > 60):
        raise ValidationError("کد تخفیف معتبر نیست.")
    code = (coupon_code or "").strip().lower()
    existing = PlatformSubscriptionOrder.objects.select_for_update().filter(
        request_key=request_key,
    ).first()
    if existing is not None:
        if existing.salon_id != salon.pk or existing.plan_id != plan_id:
            raise ValidationError("شناسه درخواست برای سفارش دیگری استفاده شده است.")
        redemption = CouponRedemption.objects.filter(order=existing).select_related("coupon").first()
        if code != (redemption.coupon.code if redemption else ""):
            raise ValidationError("کد تخفیف سفارش قبلی متفاوت است.")
        if existing.status == PlatformSubscriptionOrder.Status.PENDING:
            require_same_tier_purchase(salon, existing.plan)
        return existing, False

    plan = SubscriptionPlan.objects.get(pk=plan_id)
    if not plan.is_active or plan.period_days < 1 or plan.price_toman <= 0:
        raise ValidationError("پلن قابل خرید نیست.")

    require_same_tier_purchase(salon, plan)
    if plan.product_tier == "solo":
        from apps.salons.entitlements import validate_solo_eligibility
        try:
            validate_solo_eligibility(salon)
        except ValueError as exc:
            raise ValidationError(str(exc)) from exc

    coupon = None
    discount = 0
    if code:
        coupon = SubscriptionCoupon.objects.select_for_update().filter(code=code).first()
        if coupon is None:
            raise ValidationError("کد تخفیف معتبر نیست.")
        discount = discount_for_order(coupon, salon, plan)
    # Snapshot pricing protects old orders from later plan edits.
    try:
        with transaction.atomic():
            order = PlatformSubscriptionOrder.objects.create(
                salon=salon, plan=plan, request_key=request_key,
                amount_toman=plan.price_toman-discount, period_days=plan.period_days,
                status=PlatformSubscriptionOrder.Status.PENDING,
            )
            if coupon:
                CouponRedemption.objects.create(coupon=coupon, order=order, original_toman=plan.price_toman, discount_toman=discount)
            return order, True
    except IntegrityError:
        # A concurrent retry can race on request_key.
        existing = PlatformSubscriptionOrder.objects.filter(request_key=request_key).first()
        if existing is None:
            raise
        if existing.salon_id != salon.pk or existing.plan_id != plan_id:
            raise ValidationError("شناسه درخواست برای سفارش دیگری استفاده شده است.")
        redemption = CouponRedemption.objects.filter(order=existing).select_related("coupon").first()
        if code != (redemption.coupon.code if redemption else ""):
            raise ValidationError("کد تخفیف سفارش قبلی متفاوت است.")
        return existing, False
