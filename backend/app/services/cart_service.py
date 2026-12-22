"""Single-restaurant cart with server-side dietary, allergen and budget checks."""

from __future__ import annotations

from typing import Any, NoReturn

from sqlalchemy import select
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..errors import CommerceError
from ..geo import estimate_eta_minutes, user_location
from ..models import Cart, CartItem, Dish, Restaurant, User, UserPreference, utcnow
from ..pricing import compute_totals
from ..rules import (
    ALLERGEN_LABELS,
    VEG_TYPE_LABELS,
    dish_allergen_conflicts,
    dish_incompatibilities,
    inspect_untrusted_text,
)
from ..serializers import iso, preference_snapshot


def effective_cap(profile_budget: float | None, max_total: float | None) -> float | None:
    caps = [float(v) for v in (profile_budget, max_total) if v is not None]
    return min(caps) if caps else None


def budget_info(pref: UserPreference, max_total: float | None, total: float) -> dict[str, Any]:
    cap = effective_cap(pref.budget, max_total)
    return {
        "profile_budget": pref.budget,
        "max_total": max_total,
        "effective_cap": cap,
        "remaining": round(cap - total, 2) if cap is not None else None,
        "within_budget": None if cap is None else total <= cap + 1e-9,
        "high_value_threshold": settings.high_value_threshold_inr,
        "exceeds_high_value": total > settings.high_value_threshold_inr,
    }


def raise_budget_exceeded(
    pref: UserPreference, max_total: float | None, projected_total: float, action: str = "continue"
) -> NoReturn:
    cap = effective_cap(pref.budget, max_total)
    assert cap is not None
    if max_total is not None and (pref.budget is None or max_total <= pref.budget):
        source = "the requested limit"
        hint = "Pick cheaper items or change the requested limit."
    else:
        source = "your profile budget"
        hint = (
            "The user must explicitly raise their budget in their profile (or confirm a budget change) "
            "before this order can continue."
        )
    raise CommerceError(
        "BUDGET_EXCEEDED",
        (
            f"Cannot {action}: the order total would be ₹{projected_total:.2f}, above {source} of "
            f"₹{cap:.2f}. Nothing was changed. {hint}"
        ),
        status_code=409,
        details={
            "projected_total": projected_total,
            "profile_budget": pref.budget,
            "max_total": max_total,
            "effective_cap": cap,
            "over_by": round(projected_total - cap, 2),
            "high_value_threshold": settings.high_value_threshold_inr,
            "exceeds_high_value": projected_total > settings.high_value_threshold_inr,
            "requires_budget_change": pref.budget is not None and projected_total > pref.budget,
        },
    )


def find_cart(db: Session, user_id: str) -> Cart | None:
    return db.execute(select(Cart).where(Cart.user_id == user_id)).scalar_one_or_none()


def get_or_create_cart(db: Session, user_id: str) -> Cart:
    cart = find_cart(db, user_id)
    if cart is None:
        cart = Cart(user_id=user_id, version=0)
        db.add(cart)
        db.flush()
    return cart


def cart_lines(db: Session, cart_id: str) -> list[CartItem]:
    return list(
        db.execute(
            select(CartItem)
            .options(selectinload(CartItem.dish))
            .where(CartItem.cart_id == cart_id)
            .order_by(CartItem.id)
        )
        .scalars()
        .all()
    )


def _line_dict(item: CartItem, pref: dict[str, Any]) -> dict[str, Any]:
    dish = item.dish
    issues = dish_incompatibilities(
        diet=pref["diet"],
        user_allergens=pref["allergens"],
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
    )
    unit_price = float(dish.price)
    line_total = round(unit_price * item.quantity, 2)
    return {
        "dish_id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "veg_type": dish.veg_type,
        "veg_label": VEG_TYPE_LABELS.get(dish.veg_type, dish.veg_type),
        "jain_friendly": bool(dish.jain_friendly),
        "allergens": list(dish.allergens or []),
        "spice_level": dish.spice_level,
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
        "unit_price": unit_price,
        "quantity": item.quantity,
        "line_total": line_total,
        "compatible": not issues,
        "incompatibility_reasons": issues,
    }


def cart_eta(
    restaurant: Restaurant | None, pref: dict[str, Any], lines: list[dict[str, Any]]
) -> tuple[int | None, dict[str, Any] | None]:
    """ETA = max(prep_minutes of the lines, cooked in parallel) + travel time."""
    if restaurant is None or not lines:
        return None, None
    prep = max(int(line["prep_minutes"]) for line in lines)
    user_lat, user_lng, location_source = user_location(
        city=pref["city"], lat=pref["lat"], lng=pref["lng"]
    )
    eta, distance = estimate_eta_minutes(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
        prep_minutes=prep,
    )
    travel = eta - prep - int(settings.pickup_buffer_minutes)
    return eta, {
        "prep_minutes": prep,
        "travel_minutes": travel,
        "pickup_buffer_minutes": int(settings.pickup_buffer_minutes),
        "distance_km": distance,
        "avg_speed_kmh": settings.avg_speed_kmh,
        "location_source": location_source,
    }


def serialize_cart(
    db: Session, user: User, cart: Cart | None = None, *, max_total: float | None = None
) -> dict[str, Any]:
    pref_row = user.preferences
    pref = preference_snapshot(pref_row)
    if cart is None:
        cart = find_cart(db, user.id)
    items = cart_lines(db, cart.id) if cart is not None else []
    if cart is None or not items:
        totals = compute_totals(0)
        return {
            "empty": True,
            "cart_version": cart.version if cart is not None else 0,
            "restaurant": None,
            "items": [],
            "line_count": 0,
            "item_count": 0,
            "subtotal": totals["subtotal"],
            "delivery_fee": totals["delivery_fee"],
            "tax": totals["tax"],
            "total": totals["total"],
            "eta_minutes": None,
            "eta_breakdown": None,
            "budget": budget_info(pref_row, max_total, 0.0),
            "warnings": [],
            "updated_at": iso(cart.updated_at) if cart is not None else None,
        }

    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    lines = [_line_dict(item, pref) for item in items]
    subtotal = round(sum(line["line_total"] for line in lines), 2)
    totals = compute_totals(subtotal)
    eta, eta_breakdown = cart_eta(restaurant, pref, lines)
    binfo = budget_info(pref_row, max_total, totals["total"])

    warnings: list[str] = []
    if restaurant is None:
        warnings.append("The restaurant for this cart is no longer available.")
    elif not restaurant.is_open:
        warnings.append(f"{restaurant.name} is currently closed and cannot take orders.")
    for line in lines:
        if not line["compatible"]:
            warnings.append(
                f"{line['name']} is no longer compatible with your profile: "
                + "; ".join(line["incompatibility_reasons"])
            )
    if binfo["within_budget"] is False:
        warnings.append(
            f"Cart total ₹{totals['total']:.2f} is above the effective cap of ₹{binfo['effective_cap']:.2f}."
        )

    return {
        "empty": False,
        "cart_version": cart.version,
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "is_open": bool(restaurant.is_open),
            "orderable": bool(restaurant.is_open),
            "open_hours": restaurant.open_hours,
            "description": inspect_untrusted_text(restaurant.description)[0],
            "description_flagged": bool(restaurant.description_flagged),
        }
        if restaurant is not None
        else None,
        "items": lines,
        "line_count": len(lines),
        "item_count": sum(line["quantity"] for line in lines),
        "subtotal": totals["subtotal"],
        "delivery_fee": totals["delivery_fee"],
        "tax": totals["tax"],
        "total": totals["total"],
        "eta_minutes": eta,
        "eta_breakdown": eta_breakdown,
        "budget": binfo,
        "warnings": warnings,
        "updated_at": iso(cart.updated_at),
    }


def _normalize_items(items: list[Any]) -> list[tuple[str, int]]:
    normalized: list[tuple[str, int]] = []
    merged: dict[str, int] = {}
    for raw in items or []:
        if isinstance(raw, dict):
            dish_id = str(raw.get("dish_id", "")).strip().upper()
            quantity = raw.get("quantity", 1)
        else:
            dish_id, quantity = raw[0], raw[1] if len(raw) > 1 else 1
        if not dish_id:
            raise CommerceError("INVALID_ITEM", "Each item needs a dish_id.", status_code=422)
        try:
            qty = int(quantity)
        except (TypeError, ValueError) as exc:
            raise CommerceError("INVALID_QUANTITY", "quantity must be an integer.", status_code=422) from exc
        if qty < 1 or qty > settings.max_item_quantity:
            raise CommerceError(
                "INVALID_QUANTITY",
                f"Quantity for {dish_id} must be between 1 and {settings.max_item_quantity}. Got {qty}.",
                status_code=422,
                details={"dish_id": dish_id, "min": 1, "max": settings.max_item_quantity},
            )
        merged[dish_id] = merged.get(dish_id, 0) + qty
    if not merged:
        raise CommerceError("EMPTY_ITEMS", "Provide at least one dish to add.", status_code=422)
    for dish_id, qty in merged.items():
        if qty > settings.max_item_quantity:
            raise CommerceError(
                "INVALID_QUANTITY",
                f"Quantity for {dish_id} must be between 1 and {settings.max_item_quantity}. Got {qty}.",
                status_code=422,
            )
        normalized.append((dish_id, qty))
    return normalized


def _check_dish_for_profile(dish: Dish, pref: dict[str, Any]) -> None:
    reasons = dish_incompatibilities(
        diet=pref["diet"],
        user_allergens=pref["allergens"],
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
    )
    if reasons:
        conflicts = dish_allergen_conflicts(dish.allergens, pref["allergens"])
        code = "ALLERGEN_CONFLICT" if conflicts else "DIETARY_RESTRICTION"
        raise CommerceError(
            code,
            f"{dish.name} ({dish.id}) cannot be ordered for this profile: " + "; ".join(reasons) + ".",
            status_code=422,
            details={
                "dish_id": dish.id,
                "dish_name": dish.name,
                "reasons": reasons,
                "allergen_conflicts": conflicts,
                "diet": pref["diet"],
                "allergens": pref["allergens"],
            },
        )


def add_items(
    db: Session,
    user: User,
    restaurant_id: str,
    items: list[Any],
    *,
    max_total: float | None = None,
) -> dict[str, Any]:
    """Validate and add items to the authenticated user's single-restaurant cart."""
    pref_row = user.preferences
    pref = preference_snapshot(pref_row)
    normalized = _normalize_items(items)

    rid = (restaurant_id or "").strip().upper()
    restaurant = db.get(Restaurant, rid)
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", f"Restaurant '{restaurant_id}' does not exist.", status_code=404)
    if not restaurant.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{restaurant.name} ({restaurant.id}) is currently closed and cannot take orders.",
            status_code=409,
            details={"restaurant_id": restaurant.id, "is_open": False},
        )

    cart = get_or_create_cart(db, user.id)
    existing_items = cart_lines(db, cart.id)

    if existing_items and cart.restaurant_id and cart.restaurant_id != rid:
        current = db.get(Restaurant, cart.restaurant_id)
        raise CommerceError(
            "CART_RESTAURANT_CONFLICT",
            (
                f"Your cart already has items from {current.name if current else cart.restaurant_id}. "
                "One order can only contain dishes from one restaurant. Clear the cart first, "
                "or add more items from the same restaurant."
            ),
            status_code=409,
            details={
                "current_restaurant_id": cart.restaurant_id,
                "current_restaurant_name": current.name if current else None,
                "requested_restaurant_id": rid,
                "requested_restaurant_name": restaurant.name,
            },
        )

    existing_qty: dict[str, int] = {item.dish_id: item.quantity for item in existing_items}
    new_dishes: list[tuple[Dish, int]] = []
    for dish_id, qty in normalized:
        dish = db.get(Dish, dish_id)
        if dish is None:
            raise CommerceError("DISH_NOT_FOUND", f"Dish '{dish_id}' does not exist.", status_code=404)
        if dish.restaurant_id != rid:
            raise CommerceError(
                "DISH_NOT_IN_RESTAURANT",
                f"{dish.name} ({dish.id}) belongs to restaurant {dish.restaurant_id}, not {rid}.",
                status_code=422,
                details={"dish_id": dish.id, "dish_restaurant_id": dish.restaurant_id, "restaurant_id": rid},
            )
        _check_dish_for_profile(dish, pref)
        final_qty = existing_qty.get(dish_id, 0) + qty
        if final_qty > settings.max_item_quantity:
            raise CommerceError(
                "INVALID_QUANTITY",
                f"Quantity for {dish.name} ({dish.id}) would be {final_qty}; the maximum per dish is "
                f"{settings.max_item_quantity}.",
                status_code=422,
            )
        new_dishes.append((dish, qty))

    if len(existing_qty) + sum(1 for d, _ in new_dishes if d.id not in existing_qty) > settings.max_cart_lines:
        raise CommerceError(
            "CART_LIMIT_EXCEEDED",
            f"A cart can hold at most {settings.max_cart_lines} different dishes.",
            status_code=422,
        )

    # Projected bill = current cart + new items.
    projected_subtotal = 0.0
    projected_quantities: dict[str, int] = dict(existing_qty)
    projected_prices: dict[str, float] = {item.dish_id: float(item.dish.price) for item in existing_items}
    for dish, qty in new_dishes:
        projected_quantities[dish.id] = projected_quantities.get(dish.id, 0) + qty
        projected_prices[dish.id] = float(dish.price)
    for dish_id, qty in projected_quantities.items():
        projected_subtotal += projected_prices[dish_id] * qty
    projected = compute_totals(round(projected_subtotal, 2))
    cap = effective_cap(pref_row.budget, max_total)
    if cap is not None and projected["total"] > cap + 1e-9:
        raise_budget_exceeded(pref_row, max_total, projected["total"], action="add these items")

    # Apply.
    for dish, qty in new_dishes:
        item = next((i for i in existing_items if i.dish_id == dish.id), None)
        if item is not None:
            item.quantity = item.quantity + qty
            item.updated_at = utcnow()
        else:
            db.add(CartItem(cart_id=cart.id, dish_id=dish.id, quantity=qty))
    cart.restaurant_id = rid
    cart.version = (cart.version or 0) + 1
    cart.updated_at = utcnow()
    db.commit()

    added = [
        {
            "dish_id": dish.id,
            "name": dish.name,
            "quantity_added": qty,
            "quantity_in_cart": projected_quantities[dish.id],
            "unit_price": float(dish.price),
            "line_total": round(float(dish.price) * projected_quantities[dish.id], 2),
        }
        for dish, qty in new_dishes
    ]
    state = serialize_cart(db, user, cart, max_total=max_total)
    return {"ok": True, "added": added, "cart": state, "message": f"Added {len(added)} item line(s) to the cart."}


def update_item(
    db: Session, user: User, dish_id: str, quantity: int, *, max_total: float | None = None
) -> dict[str, Any]:
    pref_row = user.preferences
    pref = preference_snapshot(pref_row)
    if quantity == 0:
        return remove_item(db, user, dish_id, max_total=max_total)
    try:
        qty = int(quantity)
    except (TypeError, ValueError) as exc:
        raise CommerceError("INVALID_QUANTITY", "quantity must be an integer.", status_code=422) from exc
    if qty < 1 or qty > settings.max_item_quantity:
        raise CommerceError(
            "INVALID_QUANTITY",
            f"Quantity must be between 1 and {settings.max_item_quantity}. Got {qty}.",
            status_code=422,
        )
    cart = find_cart(db, user.id)
    items = cart_lines(db, cart.id) if cart is not None else []
    item = next((i for i in items if i.dish_id == dish_id.strip().upper()), None)
    if cart is None or item is None:
        raise CommerceError("CART_ITEM_NOT_FOUND", f"{dish_id} is not in your cart.", status_code=404)
    restaurant = db.get(Restaurant, item.dish.restaurant_id)
    if restaurant is None or not restaurant.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{restaurant.name if restaurant else 'The restaurant'} is currently closed and cannot take orders.",
            status_code=409,
        )
    _check_dish_for_profile(item.dish, pref)

    projected_subtotal = sum(
        (float(i.dish.price) * (qty if i.id == item.id else i.quantity)) for i in items
    )
    projected = compute_totals(round(projected_subtotal, 2))
    cap = effective_cap(pref_row.budget, max_total)
    if cap is not None and projected["total"] > cap + 1e-9:
        raise_budget_exceeded(pref_row, max_total, projected["total"], action="update this item")

    item.quantity = qty
    item.updated_at = utcnow()
    cart.version = (cart.version or 0) + 1
    cart.updated_at = utcnow()
    db.commit()
    return {
        "ok": True,
        "updated": {"dish_id": item.dish_id, "quantity": qty},
        "cart": serialize_cart(db, user, cart, max_total=max_total),
    }


def remove_item(db: Session, user: User, dish_id: str, *, max_total: float | None = None) -> dict[str, Any]:
    cart = find_cart(db, user.id)
    items = cart_lines(db, cart.id) if cart is not None else []
    item = next((i for i in items if i.dish_id == dish_id.strip().upper()), None)
    if cart is None or item is None:
        raise CommerceError("CART_ITEM_NOT_FOUND", f"{dish_id} is not in your cart.", status_code=404)
    removed_id = item.dish_id
    db.delete(item)
    db.flush()
    remaining = [i for i in items if i.dish_id != removed_id]
    if not remaining:
        cart.restaurant_id = None
    cart.version = (cart.version or 0) + 1
    cart.updated_at = utcnow()
    db.commit()
    return {
        "ok": True,
        "removed": removed_id,
        "cart": serialize_cart(db, user, cart, max_total=max_total),
    }


def clear_cart(db: Session, user: User, *, max_total: float | None = None) -> dict[str, Any]:
    cart = find_cart(db, user.id)
    if cart is not None:
        for item in cart_lines(db, cart.id):
            db.delete(item)
        cart.restaurant_id = None
        cart.version = (cart.version or 0) + 1
        cart.updated_at = utcnow()
        db.commit()
    return {"ok": True, "cart": serialize_cart(db, user, cart, max_total=max_total)}


ALLERGEN_LABELS = ALLERGEN_LABELS  # re-exported for callers that import from here
