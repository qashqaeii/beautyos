"""Read-only suggestions, not a recipe or automatic inventory deduction."""
from datetime import timedelta
from decimal import Decimal, ROUND_HALF_UP
from statistics import median

from django.utils import timezone
from django.db.models import F

from apps.appointments.models import Appointment
from apps.dashboard.role_services import day_bounds
from apps.finance.models import MaterialCost
from apps.inventory.models import InventoryItem, StockMovement


def service_material_suggestions(salon, appointment, *, today=None):
    if appointment.salon_id != salon.pk:
        return []
    today = today or timezone.localdate()
    start, _ = day_bounds(today - timedelta(days=90))
    end, _ = day_bounds(today)
    # Limit the review to the latest 30 completed visits before today.
    visits = list(Appointment.scoped(salon).filter(
        service_id=appointment.service_id, service__salon=salon,
        status=Appointment.Status.COMPLETED, completed_at__gte=start,
        completed_at__lt=end,
    ).exclude(pk=appointment.pk).order_by("-completed_at", "-pk").values_list("pk", flat=True)[:30])
    if len(visits) < 3:
        return []
    used = StockMovement.scoped(salon).filter(
        appointment=appointment, kind=StockMovement.Kind.OUT,
    ).values("item_id")
    history = MaterialCost.scoped(salon).filter(
        appointment_id__in=visits, appointment__salon=salon,
        movement__salon=salon, movement__item__salon=salon,
        movement__appointment_id=F("appointment_id"),
        movement__kind=StockMovement.Kind.OUT, movement__quantity__gt=0,
        movement__created_at__lt=end,
    ).exclude(movement__item_id__in=used).values_list(
        "movement__item_id", "appointment_id", "movement__quantity",
    )
    grouped = {}
    for item_id, visit_id, quantity in history:
        per_visit = grouped.setdefault(item_id, {})
        per_visit[visit_id] = per_visit.get(visit_id, Decimal(0)) + quantity
    # At least three distinct historical visits, and at least half of the
    # selected cohort, to avoid suggesting an occasional optional material.
    items = InventoryItem.scoped(salon).filter(pk__in=grouped.keys()).order_by("name", "pk")
    rows = []
    for item in items:
        amounts = grouped[item.pk]
        if len(amounts) < 3 or len(amounts) * 2 < len(visits):
            continue
        quantity = median(amounts.values()).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
        if quantity <= 0:
            continue
        rows.append({
            "item": item, "quantity": quantity, "visit_count": len(amounts),
            "sample_count": len(visits),
            "available": item.quantity >= quantity and item.purchase_price_toman > 0,
        })
    rows.sort(key=lambda row: (-row["visit_count"], row["item"].pk))
    return rows[:8]
