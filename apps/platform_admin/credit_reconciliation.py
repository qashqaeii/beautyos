"""Read-only historical reconciliation against verified orders and exact settlement logs."""
from datetime import timedelta
from apps.platform_admin.models import PlatformSubscriptionOrder, SubscriptionChangeLog, SubscriptionPaidPeriod

def reconcile_credit(subscription, *, now):
    from apps.platform_admin.upgrade_pricing import prorated_credit
    orders = list(PlatformSubscriptionOrder.objects.filter(salon_id=subscription.salon_id,status="verified").select_related("plan").order_by("verified_at","pk"))
    logs = list(SubscriptionChangeLog.objects.filter(subscription=subscription).order_by("changed_at","pk"))
    stored = {p.order_id:p for p in SubscriptionPaidPeriod.objects.filter(subscription=subscription)}
    def result(status, reason, periods=()):
        return {"status":status,"reason":reason,"periods":list(periods),"credit_toman":None,"missing_count":0}
    if not orders:
        return result("review","ledger_mismatch") if stored else result("unpaid","no_verified_orders")
    if len(logs)!=len(orders):
        return result("review","history_count_mismatch")
    if subscription.status!="active" or not subscription.starts_at<=now<subscription.ends_at:
        return result("review","subscription_not_current")
    cursor=subscription.starts_at
    periods=[]
    for i,(order,log) in enumerate(zip(orders,logs)):
        start=max(order.verified_at,cursor) if order.verified_at else None
        if (not start or order.verified_at>now or not order.provider or not order.provider_reference
            or order.plan.product_tier!=subscription.plan.product_tier or order.period_days<1
            or start!=cursor or (i==0 and order.verified_at!=cursor)
            or log.source!="verified_provider" or log.new_status!="active"
            or log.reason!=f"تسویه سفارش اشتراک شماره {order.pk}"
            or log.old_ends_at!=(cursor if i else None)):
            return result("review","unproven_interval")
        end=start+timedelta(days=order.period_days)
        if log.new_ends_at!=end:
            return result("review","end_mismatch")
        p=stored.get(order.pk)
        if p and (p.starts_at!=start or p.ends_at!=end or p.paid_toman!=order.amount_toman):
            return result("review","ledger_mismatch")
        periods.append({"order_id":order.pk,"starts_at":start,"ends_at":end,"paid_toman":order.amount_toman,"recorded":p is not None})
        cursor=end
    if cursor!=subscription.ends_at or set(stored)-{p["order_id"] for p in periods}:
        return result("review","coverage_mismatch")
    missing=sum(not p["recorded"] for p in periods)
    return {"status":"reconstructable" if missing else "matched","reason":"verified_contiguous_history",
        "periods":periods,"missing_count":missing,
        "credit_toman":sum(prorated_credit(paid_toman=p["paid_toman"],start=p["starts_at"],end=p["ends_at"],now=now) for p in periods)}
