"""Read-only material usage analytics, excluding retail sales."""
from datetime import timedelta
from decimal import Decimal

from django.db.models import Count, Q, Sum
from django.utils import timezone

from apps.dashboard.role_services import day_bounds
from apps.finance.models import MaterialCost
from apps.inventory.models import StockMovement


def consumption_review(salon, *, items, today=None):
    today = today or timezone.localdate()
    first = today - timedelta(days=30)
    start, _ = day_bounds(first)
    end, _ = day_bounds(today)
    ids = [item.pk for item in items if item.salon_id == salon.pk]
    movements = StockMovement.scoped(salon).filter(
        item_id__in=ids, item__salon=salon, kind=StockMovement.Kind.OUT,
        quantity__gt=0, created_at__gte=start, created_at__lt=end,
        product_sale__isnull=True,
    )
    usage = {row["item_id"]: row for row in movements.values("item_id").annotate(
        quantity=Sum("quantity"), events=Count("pk"),
    )}
    costs = {row["movement__item_id"]: row for row in MaterialCost.scoped(salon).filter(
        movement__in=movements, appointment__salon=salon,
    ).values("movement__item_id").annotate(
        cost=Sum("cost_toman"), priced_events=Count("pk", filter=Q(unit_cost_toman__gt=0)),
        cost_events=Count("pk"),
    )}
    rows = {}
    for item_id, row in usage.items():
        cost = costs.get(item_id, {})
        rows[item_id] = {
            "quantity": row["quantity"],
            "daily_average": row["quantity"] / Decimal(30),
            "events": row["events"],
            "recorded_cost": cost.get("cost") or 0,
            "priced_events": cost.get("priced_events", 0),
            "unpriced_events": row["events"] - cost.get("priced_events", 0),
        }
    return {
        "first": first, "last": today - timedelta(days=1), "days": 30,
        "rows": rows, "used_item_count": len(rows),
        "recorded_cost": sum(row["recorded_cost"] for row in rows.values()),
        "priced_events": sum(row["priced_events"] for row in rows.values()),
        "unpriced_events": sum(row["unpriced_events"] for row in rows.values()),
    }
