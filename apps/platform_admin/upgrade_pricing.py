"""Non-binding upgrade simulation. Never authorizes payment or changes access.

Legacy subscriptions lack a paid-period allocation ledger. Only an unambiguous
single verified purchase with matching settlement history can support a credit
estimate. All other cases require reconciliation rather than guessing.
"""
from datetime import timedelta
from django.core.exceptions import ValidationError
from django.utils import timezone
from apps.platform_admin.models import PlatformSubscriptionOrder, SalonSubscription, SubscriptionPlan, SubscriptionChangeLog


def microseconds(delta):
    return (delta.days * 86400 + delta.seconds) * 1000000 + delta.microseconds


def prorated_credit(*, paid_toman, start, end, now):
    if type(paid_toman) is not int or paid_toman < 0 or end <= start:
        raise ValidationError("دوره یا مبلغ پرداخت معتبر نیست.")
    total = microseconds(end-start)
    remaining = min(total, max(0, microseconds(end-now)))
    return paid_toman * remaining // total


def simulate_upgrade(*, salon, membership, target_plan_id, now=None):
    from apps.platform_admin.solo_upgrade import upgrade_preview
    now = now or timezone.now()
    preview = upgrade_preview(salon, membership=membership, now=now)
    if preview is None:
        raise ValidationError("ارتقا برای این حساب در دسترس نیست.")
    target = next((p for p in preview["plans"] if p.pk == target_plan_id), None)
    if target is None:
        raise ValidationError("پلن مقصد قابل خرید نیست.")
    sub = preview["subscription"]
    orders = list(PlatformSubscriptionOrder.objects.filter(salon=salon,
        status=PlatformSubscriptionOrder.Status.VERIFIED).order_by("verified_at","pk")[:2])
    credit = None
    reason = "سوابق پرداخت و دوره‌های اعتبار نیازمند تطبیق است."
    if not preview["currently_valid"] and sub.ends_at <= now:
        credit, reason = 0, "اعتبار زمانی پایان یافته است."
    elif sub.status == SalonSubscription.Status.TRIAL and not orders:
        credit, reason = 0, "دوره آزمایشی بدون پرداخت تأییدشده."
    elif len(orders) == 1 and not sub.paid_periods.exists() and sub.status == SalonSubscription.Status.ACTIVE and preview["currently_valid"]:
        order = orders[0]
        # Only the original, uninterrupted paid interval is recoverable.
        logs = list(SubscriptionChangeLog.objects.filter(subscription=sub).order_by("changed_at","pk")[:2])
        if (order.plan_id == sub.plan_id and order.verified_at and order.verified_at <= now
                and order.provider and order.provider_reference
                and order.period_days > 0 and order.verified_at == sub.starts_at
                and sub.ends_at == sub.starts_at + timedelta(days=order.period_days)
                and len(logs) == 1 and logs[0].source == "verified_provider"
                and logs[0].new_status == "active"
                and logs[0].old_ends_at is None and logs[0].new_ends_at == sub.ends_at
                and logs[0].reason == f"تسویه سفارش اشتراک شماره {order.pk}"):
            credit = prorated_credit(paid_toman=order.amount_toman,start=sub.starts_at,end=sub.ends_at,now=now)
            reason = "برآورد براساس مبلغ پرداخت‌شده و زمان مصرف‌نشده."
    from apps.platform_admin.subscription_credit import ledger_credit
    ledger_value = ledger_credit(sub, now=now)
    if ledger_value is not None:
        credit = ledger_value
        reason = "برآورد براساس دفتر دوره‌های پرداخت تأییدشده."
    applied = min(credit, target.price_toman) if credit is not None else None
    return {
        "target": target, "list_price_toman": target.price_toman,
        "credit_toman": credit, "applied_credit_toman": applied,
        "payable_toman": target.price_toman-applied if applied is not None else None,
        "unallocated_credit_toman": credit-applied if applied is not None else None,
        "reason": reason, "binding": False, "can_checkout": False,
        "calculated_at": now,
    }
