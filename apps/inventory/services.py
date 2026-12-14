from decimal import Decimal, InvalidOperation

from django.core.exceptions import ValidationError
from django.db import transaction

from apps.inventory.models import InventoryCategory, InventoryItem, StockMovement


@transaction.atomic
def create_inventory_item(
    *,
    salon,
    name: str,
    unit: str,
    minimum_quantity: Decimal,
    category: InventoryCategory | None = None,
    initial_quantity: Decimal | None = None,
    note: str = "",
    purchase_price_toman: int = 0,
    sale_price_toman: int = 0,
    actor=None,
) -> InventoryItem:
    _validate_prices(purchase_price_toman, sale_price_toman)
    item = InventoryItem.objects.create(
        salon=salon,
        name=name,
        unit=unit,
        category=category,
        minimum_quantity=minimum_quantity,
        quantity=Decimal(0),
        purchase_price_toman=purchase_price_toman,
        sale_price_toman=sale_price_toman,
    )
    qty = initial_quantity or Decimal(0)
    if qty > 0:
        apply_movement(
            salon=salon,
            item=item,
            kind=StockMovement.Kind.IN,
            quantity=qty,
            note=note or "موجودی اولیه",
        )
    if actor and (purchase_price_toman or sale_price_toman):
        _price_audit(salon, item, actor, (0, 0))
    return item


@transaction.atomic
def apply_movement(
    *,
    salon,
    item: InventoryItem,
    kind: str,
    quantity: Decimal,
    note: str = "",
    appointment=None,
) -> StockMovement:
    try:
        quantity = Decimal(str(quantity))
        if not quantity.is_finite() or not Decimal("0.01") <= quantity <= Decimal("9999999999.99") or quantity != quantity.quantize(Decimal("0.01")):
            raise ValueError
    except (ValueError, InvalidOperation, TypeError):
        raise ValidationError("مقدار معتبر نیست.") from None

    if kind not in StockMovement.Kind.values or (appointment and appointment.salon_id != salon.pk):
        raise ValidationError("نوع گردش یا نوبت معتبر نیست.")
    locked = InventoryItem.objects.select_for_update().filter(pk=item.pk, salon=salon).first()
    if locked is None:
        raise ValidationError("کالا متعلق به این سالن نیست.")

    if kind == StockMovement.Kind.OUT:
        if appointment and StockMovement.objects.filter(
            appointment=appointment, item=locked, kind=StockMovement.Kind.OUT
        ).exists():
            raise ValidationError("مصرف این کالا برای نوبت قبلاً ثبت شده.")
        if quantity > locked.quantity:
            raise ValidationError(f"موجودی کافی نیست. موجودی فعلی: {locked.quantity}")
        locked.quantity = locked.quantity - quantity
        locked.save(update_fields=["quantity", "updated_at"])
    elif kind == StockMovement.Kind.IN:
        if locked.quantity + quantity > Decimal("9999999999.99"):
            raise ValidationError("موجودی از محدوده مجاز بیشتر می‌شود.")
        locked.quantity = locked.quantity + quantity
        locked.save(update_fields=["quantity", "updated_at"])
    else:
        locked.quantity = quantity
        locked.save(update_fields=["quantity", "updated_at"])

    return StockMovement.objects.create(
        salon=salon,
        item=locked,
        kind=kind,
        quantity=quantity,
        note=note,
        appointment=appointment,
    )


def audit_inventory_consistency(*, salon=None) -> dict:
    """Read-only audit for negative stock and movement drift (informational)."""
    qs = InventoryItem.objects.all() if salon is None else InventoryItem.scoped(salon)
    negative = []
    drift = []
    # Replay in chronological order; an adjustment replaces the running balance.
    for item in qs.iterator():
        if item.quantity < 0:
            negative.append((item.pk, item.name, item.quantity))
        expected = Decimal(0)
        for kind, quantity in StockMovement.objects.filter(item=item, salon_id=item.salon_id).order_by("created_at", "pk").values_list("kind", "quantity").iterator():
            if kind == StockMovement.Kind.IN:
                expected += quantity
            elif kind == StockMovement.Kind.OUT:
                expected -= quantity
            elif kind == StockMovement.Kind.ADJUST:
                expected = quantity
        if item.quantity != expected:
            drift.append({"item_id": item.pk, "stored": item.quantity, "from_movements": expected})
    return {"negative_stock": negative, "quantity_drift": drift}

def _validate_prices(*prices):
    if any(not isinstance(p, int) or not 0 <= p <= 2**63-1 for p in prices):
        raise ValidationError("قیمت محصول معتبر نیست.")


def _price_audit(salon, item, actor, old):
    from apps.audit.models import AuditLog
    AuditLog.objects.create(salon=salon, actor=actor, action=AuditLog.Action.CREATE,
        entity_type="inventory_price", entity_id=str(item.pk), message="تغییر قیمت محصول",
        metadata={"old_purchase": old[0], "old_sale": old[1],
                  "purchase": item.purchase_price_toman, "sale": item.sale_price_toman})


@transaction.atomic
def update_inventory_prices(*, salon, item_id, actor, purchase=None, sale=None):
    item = InventoryItem.scoped(salon).select_for_update().get(pk=item_id)
    old = (item.purchase_price_toman, item.sale_price_toman)
    purchase = old[0] if purchase is None else purchase
    sale = old[1] if sale is None else sale
    _validate_prices(purchase, sale)
    if old != (purchase, sale):
        item.purchase_price_toman, item.sale_price_toman = purchase, sale
        item.save(update_fields=["purchase_price_toman", "sale_price_toman", "updated_at"])
        _price_audit(salon, item, actor, old)
    return item
