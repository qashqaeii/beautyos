"""Conservative purchase estimates; never create orders or stock movements."""
from decimal import Decimal, ROUND_CEILING, ROUND_HALF_UP

from apps.inventory.models import InventoryItem


def purchase_suggestion(item):
    if not (item.is_out_of_stock or item.is_low_stock):
        return None
    minimum = item.minimum_quantity
    if minimum <= 0 or item.quantity < 0:
        return {"quantity": None, "estimated_cost": None, "reason": "check_stock" if item.quantity < 0 else "set_minimum"}
    # Refill to twice the configured minimum: reaching the minimum alone
    # would immediately trigger the low-stock warning again.
    quantity = max(Decimal(0), minimum * 2 - item.quantity)
    if item.unit in (InventoryItem.Unit.PIECE, InventoryItem.Unit.PACK):
        quantity = quantity.to_integral_value(rounding=ROUND_CEILING)
    cost = None
    if item.purchase_price_toman > 0:
        cost = int((quantity * item.purchase_price_toman).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    return {"quantity": quantity, "estimated_cost": cost, "reason": "refill"}
