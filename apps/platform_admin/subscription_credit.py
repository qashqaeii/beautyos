"""Conservative, read-only paid-period valuation; no spend or transfer."""
from datetime import timedelta
from apps.platform_admin.models import SubscriptionPaidPeriod, SubscriptionChangeLog


def ledger_credit(subscription, *, now):
    from apps.platform_admin.upgrade_pricing import prorated_credit
    if subscription.status != "active" or not subscription.starts_at <= now < subscription.ends_at:
        return None
    periods = list(SubscriptionPaidPeriod.objects.filter(subscription=subscription).select_related("order","order__plan").order_by("starts_at","pk"))
    if not periods:
        return None
    from apps.platform_admin.models import PlatformSubscriptionOrder
    if PlatformSubscriptionOrder.objects.filter(salon_id=subscription.salon_id,status="verified").count()!=len(periods):
        return None
    # A manual correction, missing settlement or historical change may invalidate
    # allocations. Do not silently turn unproven time into monetary credit.
    logs = list(SubscriptionChangeLog.objects.filter(subscription=subscription).order_by("changed_at","pk"))
    if len(logs) != len(periods):
        return None
    cursor = subscription.starts_at
    for period, log in zip(periods, logs):
        order = period.order
        if (period.starts_at != cursor or order.salon_id != subscription.salon_id
                or order.plan.product_tier != subscription.plan.product_tier
                or order.status != "verified" or not order.verified_at or order.verified_at > now
                or not order.provider or not order.provider_reference
                or order.verified_at > period.starts_at
                or (period is periods[0] and order.verified_at != period.starts_at)
                or period.paid_toman != order.amount_toman
                or period.ends_at-period.starts_at != timedelta(days=order.period_days)
                or log.source != "verified_provider" or log.new_status != "active"
                or log.reason != f"تسویه سفارش اشتراک شماره {order.pk}"
                or log.new_ends_at != period.ends_at
                or log.old_ends_at != (None if period is periods[0] else cursor)):
            return None
        cursor = period.ends_at
    if cursor != subscription.ends_at:
        return None
    return sum(prorated_credit(paid_toman=p.paid_toman,start=p.starts_at,end=p.ends_at,now=now) for p in periods)
