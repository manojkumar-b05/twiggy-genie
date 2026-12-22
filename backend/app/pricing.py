"""Bill calculation. All amounts are Indian rupees (INR)."""

from __future__ import annotations

from .config import settings


def money(value: float) -> float:
    return round(float(value) + 0.0, 2)


def compute_totals(subtotal: float) -> dict[str, float]:
    """Subtotal -> (subtotal, delivery_fee, tax, total).

    * Delivery fee: flat fee from settings (zero for an empty cart).
    * Tax: tax_rate (default 5% GST) on the food subtotal.
    """
    subtotal = money(subtotal)
    if subtotal <= 0:
        return {"subtotal": 0.0, "delivery_fee": 0.0, "tax": 0.0, "total": 0.0}
    delivery_fee = money(settings.delivery_fee_inr)
    tax = money(subtotal * settings.tax_rate)
    total = money(subtotal + delivery_fee + tax)
    return {"subtotal": subtotal, "delivery_fee": delivery_fee, "tax": tax, "total": total}
