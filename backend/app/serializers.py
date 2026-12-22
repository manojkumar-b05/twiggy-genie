"""Shared serialization helpers."""

from __future__ import annotations

from datetime import datetime
from typing import Any

from .config import settings
from .models import UserPreference
from .rules import ALLERGEN_LABELS, DIET_LABELS


def iso(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.replace(microsecond=0).isoformat() + "Z"


def preference_snapshot(pref: UserPreference) -> dict[str, Any]:
    """Plain dict used by the rules and pricing code."""
    return {
        "diet": pref.diet,
        "allergens": list(pref.allergens or []),
        "city": pref.city,
        "budget": pref.budget,
        "address": pref.address,
        "lat": pref.lat,
        "lng": pref.lng,
    }


def profile_dict(pref: UserPreference, *, user_id: str | None = None) -> dict[str, Any]:
    data: dict[str, Any] = {
        "diet": pref.diet,
        "diet_label": DIET_LABELS.get(pref.diet, pref.diet),
        "allergens": list(pref.allergens or []),
        "allergen_labels": [ALLERGEN_LABELS.get(a, a) for a in (pref.allergens or [])],
        "city": pref.city,
        "budget": pref.budget,
        "address": pref.address,
        "lat": pref.lat,
        "lng": pref.lng,
        "updated_at": iso(pref.updated_at),
    }
    if user_id is not None:
        data["user_id"] = user_id
    return data


def pricing_policy() -> dict[str, Any]:
    return {
        "currency": "INR",
        "delivery_fee": settings.delivery_fee_inr,
        "tax_rate": settings.tax_rate,
        "high_value_threshold": settings.high_value_threshold_inr,
        "confirmation_ttl_seconds": settings.confirmation_ttl_seconds,
        "avg_speed_kmh": settings.avg_speed_kmh,
        "max_item_quantity": settings.max_item_quantity,
        "max_cart_lines": settings.max_cart_lines,
    }
