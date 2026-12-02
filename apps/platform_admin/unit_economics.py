"""Observed unit economics; no inferred attribution or future lifetime value."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Sum, Min, Count
from django.utils import timezone
from apps.platform_admin.models import PlatformSubscriptionOrder, PlatformExpense, PlatformRefund


def unit_economics(*, days=30, now=None):
    now = now or timezone.now()
    today = timezone.localdate(now)
    start = today - timedelta(days=days-1)
    orders = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED, verified_at__lte=now,
    )
    first = orders.order_by().values("salon_id").annotate(first_at=Min("verified_at"))
    new_buyers = first.filter(first_at__date__gte=start).count()
    lifetime_buyers = first.count()
    spend = PlatformExpense.objects.filter(category="marketing", voided_at__isnull=True,
                                            paid_on__gte=start, paid_on__lte=today)
    costs = spend.aggregate(total=Sum("amount_toman"), records=Count("pk"))
    marketing_cost = costs["total"] or 0
    gross = orders.aggregate(total=Sum("amount_toman"))["total"] or 0
    refunds = PlatformRefund.objects.filter(order__in=orders, refunded_on__lte=today).aggregate(total=Sum("amount_toman"))["total"] or 0
    def ratio(n, d):
        return int((Decimal(n)/Decimal(d)).quantize(Decimal("1"), rounding=ROUND_HALF_UP)) if d else None
    return {
        "new_buyers": new_buyers, "lifetime_buyers": lifetime_buyers,
        "marketing_cost": marketing_cost, "cost_records": costs["records"],
        "cac": ratio(marketing_cost, new_buyers) if costs["records"] else None,
        "observed_value": ratio(gross-refunds, lifetime_buyers),
        "predictive_ltv": None, "marketing_roi": None,
    }
