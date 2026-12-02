"""Verified subscription collections and explicitly labelled recurring-value estimate."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from django.db.models import Count, Sum, OuterRef, Subquery, Exists
from django.shortcuts import render
from django.utils import timezone
from django.views.decorators.http import require_GET
from apps.platform_admin.guards import platform_required
from apps.platform_admin.models import SalonSubscription, PlatformSubscriptionOrder
from apps.platform_admin.subscription_health import subscription_health


def finance_metrics(*, days=30, now=None):
    now = now or timezone.now()
    start = now - timedelta(days=days)
    verified = PlatformSubscriptionOrder.objects.filter(
        status=PlatformSubscriptionOrder.Status.VERIFIED,
        verified_at__isnull=False, verified_at__lte=now,
    )
    earlier = verified.filter(salon_id=OuterRef("salon_id"), verified_at__lt=OuterRef("verified_at"))
    current = verified.filter(verified_at__gte=start).annotate(repeat_purchase=Exists(earlier))
    previous = verified.filter(verified_at__gte=start-timedelta(days=days), verified_at__lt=start)
    receipts = current.aggregate(total=Sum("amount_toman"))["total"] or 0
    previous_receipts = previous.aggregate(total=Sum("amount_toman"))["total"] or 0
    # Only active subscriptions with a matching verified order enter this proxy.
    # Latest verified price snapshot, not mutable catalogue price.
    matching = verified.filter(salon_id=OuterRef("salon_id"), plan_id=OuterRef("plan_id"), period_days__gt=0).order_by("-verified_at", "-pk")
    active = SalonSubscription.objects.filter(
        status=SalonSubscription.Status.ACTIVE, starts_at__lte=now, ends_at__gt=now,
    ).annotate(last_amount=Subquery(matching.values("amount_toman")[:1]),
               last_period=Subquery(matching.values("period_days")[:1]))
    monthly = Decimal(0)
    covered = 0
    missing = 0
    for amount, period in active.values_list("last_amount", "last_period"):
        if amount is None or not period:
            missing += 1
            continue
        monthly += Decimal(amount) * Decimal(30) / Decimal(period)
        covered += 1
    rounded = lambda amount: int(amount.quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    from apps.platform_admin.platform_expenses import expense_summary
    costs = expense_summary(days=days, now=now)
    from apps.platform_admin.platform_refunds import refund_summary
    refunds = refund_summary(days=days, now=now)
    from apps.platform_admin.unit_economics import unit_economics
    economics = unit_economics(days=days, now=now)
    repeat = current.filter(repeat_purchase=True)
    return {
        "economics": economics, "costs": costs, "refunds": refunds, "net_receipts": receipts - refunds["total"],
        "net_recorded_cash": receipts - costs["total"] - refunds["total"],
        "days": days, "receipts": receipts, "previous_receipts": previous_receipts,
        "orders": current.count(), "buyers": current.values("salon_id").distinct().count(),
        "repeat_orders": repeat.count(), "repeat_receipts": repeat.aggregate(total=Sum("amount_toman"))["total"] or 0,
        "mrr": rounded(monthly) if covered else None,
        "arr": rounded(monthly * 12) if covered else None,
        "covered": covered, "missing": missing,
        "health": subscription_health(now=now),
        "plans": list(current.order_by().values("plan__name").annotate(
            orders=Count("pk"), buyers=Count("salon_id", distinct=True), receipts=Sum("amount_toman"),
        ).order_by("-receipts", "plan__name")),
    }


@platform_required
@require_GET
def dashboard(request):
    raw = request.GET.get("days", "30")
    days = int(raw) if raw in {"7", "30", "90"} else 30
    return render(request, "platform_admin/saas_finance.html", finance_metrics(days=days))
