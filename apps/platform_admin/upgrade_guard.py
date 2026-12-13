"""Fail closed on cross-tier purchases until upgrade settlement is approved.

Call under the salon row lock, before initiating payment or granting access.
Existing same-tier renewals and initial purchases retain their existing rules.
"""
from django.core.exceptions import ValidationError
from apps.platform_admin.models import SalonSubscription


def require_same_tier_purchase(salon, plan):
    current = SalonSubscription.objects.select_for_update().filter(salon=salon).select_related("plan").first()
    if current is not None and current.plan.product_tier != plan.product_tier:
        raise ValidationError("تغییر نوع پلن فقط از مسیر اختصاصی ارتقا یا تغییر پلن امکان‌پذیر است؛ این مسیر هنوز فعال نشده است.")
    return current
