"""Informational stock coverage, not an automated purchase or demand forecast."""
from datetime import timedelta
from decimal import Decimal, ROUND_FLOOR

from django.db.models import Count, Sum
from django.db.models.functions import TruncDate
from django.utils import timezone

from apps.dashboard.role_services import day_bounds
from apps.inventory.models import StockMovement


def stock_coverage(item, history, *, start):
    if item.quantity < 0:
        return {"state": "check_stock", "days": None}
    if item.quantity == 0:
        return {"state": "out", "days": 0}
    if item.created_at > start or not history or history["active_days"] < 3:
        return {"state": "insufficient", "days": None}
    quantity = history["quantity"]
    if quantity <= 0:
        return {"state": "insufficient", "days": None}
    daily_rate = quantity / Decimal(30)
    days = int((item.quantity / daily_rate).to_integral_value(rounding=ROUND_FLOOR))
    return {"state": "soon" if days <= 7 else "ok", "days": days}


def stock_forecast(salon, *, items, today=None):
    today = today or timezone.localdate()
    start, _ = day_bounds(today - timedelta(days=30))
    end, _ = day_bounds(today)
    scoped_items = [item for item in items if item.salon_id == salon.pk]
    # Gross outflow includes retail sales as well as material usage. Returns
    # and purchases replenish stock, but are not negative demand.
    history = {row["item_id"]: row for row in StockMovement.scoped(salon).filter(
        item_id__in=[item.pk for item in scoped_items], item__salon=salon,
        kind=StockMovement.Kind.OUT, quantity__gt=0,
        created_at__gte=start, created_at__lt=end,
    ).values("item_id").annotate(
        quantity=Sum("quantity"),
        active_days=Count(TruncDate("created_at", tzinfo=timezone.get_current_timezone()), distinct=True),
    )}
    rows = {item.pk: stock_coverage(item, history.get(item.pk), start=start) for item in scoped_items}
    return {"rows": rows, "soon_count": sum(row["state"] == "soon" for row in rows.values()),
            "out_count": sum(row["state"] == "out" for row in rows.values()),
            "insufficient_count": sum(row["state"] == "insufficient" for row in rows.values())}
