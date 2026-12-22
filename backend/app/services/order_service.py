"""Order preview, confirmation lifecycle, placement, tracking and cancellation."""

from __future__ import annotations

import secrets
from datetime import datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..errors import CommerceError
from ..geo import user_location
from ..models import (
    CANCELLABLE_STATUSES,
    ORDER_STATUSES,
    Cart,
    Order,
    OrderConfirmation,
    OrderEvent,
    OrderItem,
    Restaurant,
    User,
    UserPreference,
    utcnow,
)
from ..pricing import compute_totals
from ..rules import dish_allergen_conflicts, inspect_untrusted_text
from ..security import cart_state_hash, generate_confirmation_code, hash_secret
from ..serializers import iso, preference_snapshot
from . import auth_service
from .cart_service import (
    budget_info,
    cart_eta,
    cart_lines,
    effective_cap,
    find_cart,
    raise_budget_exceeded,
    serialize_cart,
)

STAGE_FLOW: tuple[str, ...] = ORDER_STATUSES  # placed ... delivered

STATUS_LABELS: dict[str, str] = {
    "placed": "Order placed",
    "confirmed": "Restaurant confirmed",
    "preparing": "Being prepared",
    "ready_for_pickup": "Ready for pickup",
    "out_for_delivery": "Out for delivery",
    "delivered": "Delivered",
    "cancelled": "Cancelled",
}

STATUS_PROGRESS: dict[str, int] = {
    "placed": 8,
    "confirmed": 20,
    "preparing": 45,
    "ready_for_pickup": 65,
    "out_for_delivery": 85,
    "delivered": 100,
    "cancelled": 0,
}

LIFECYCLE_NOTE = (
    "Order status follows a simulated, time-based lifecycle. "
    "No live GPS, rider or delivery-partner integration exists."
)


# ---------------------------------------------------------------------------
# Cart validation shared by preview_order and place_order
# ---------------------------------------------------------------------------
def _validate_cart_for_order(
    db: Session, user: User, cart: Cart | None, max_total: float | None
) -> dict[str, Any]:
    pref_row = user.preferences
    pref = preference_snapshot(pref_row)
    items = cart_lines(db, cart.id) if cart is not None else []
    if cart is None or not items:
        raise CommerceError(
            "CART_EMPTY",
            "Your cart is empty. Add dishes with add_to_cart before previewing an order.",
            status_code=400,
        )
    restaurant = db.get(Restaurant, cart.restaurant_id) if cart.restaurant_id else None
    if restaurant is None:
        raise CommerceError("RESTAURANT_NOT_FOUND", "The restaurant for this cart no longer exists.", status_code=404)
    if not restaurant.is_open:
        raise CommerceError(
            "RESTAURANT_CLOSED",
            f"{restaurant.name} ({restaurant.id}) is currently closed and cannot take orders.",
            status_code=409,
            details={"restaurant_id": restaurant.id, "is_open": False},
        )

    lines: list[dict[str, Any]] = []
    for item in items:
        dish = item.dish
        reasons = _dish_reasons(dish, pref)
        if reasons:
            conflicts = dish_allergen_conflicts(dish.allergens, pref["allergens"])
            code = "ALLERGEN_CONFLICT" if conflicts else "DIETARY_RESTRICTION"
            raise CommerceError(
                code,
                f"{dish.name} ({dish.id}) is not allowed for this profile: " + "; ".join(reasons) + ".",
                status_code=422,
                details={
                    "dish_id": dish.id,
                    "dish_name": dish.name,
                    "reasons": reasons,
                    "allergen_conflicts": conflicts,
                },
            )
        lines.append(
            {
                "item": item,
                "dish_id": dish.id,
                "name": dish.name,
                "veg_type": dish.veg_type,
                "jain_friendly": bool(dish.jain_friendly),
                "allergens": list(dish.allergens or []),
                "unit_price": float(dish.price),
                "quantity": int(item.quantity),
                "line_total": round(float(dish.price) * int(item.quantity), 2),
                "prep_minutes": int(dish.prep_minutes),
            }
        )

    subtotal = round(sum(line["line_total"] for line in lines), 2)
    totals = compute_totals(subtotal)
    eta, eta_breakdown = cart_eta(restaurant, pref, lines)
    state_hash = cart_state_hash(
        cart_id=cart.id,
        restaurant_id=restaurant.id,
        version=cart.version,
        lines=[{"dish_id": l["dish_id"], "quantity": l["quantity"], "unit_price": l["unit_price"]} for l in lines],
        subtotal=totals["subtotal"],
        delivery_fee=totals["delivery_fee"],
        tax=totals["tax"],
        total=totals["total"],
    )
    return {
        "restaurant": restaurant,
        "cart": cart,
        "lines": lines,
        "totals": totals,
        "eta_minutes": int(eta or 0),
        "eta_breakdown": eta_breakdown,
        "cart_hash": state_hash,
    }


def _dish_reasons(dish, pref: dict[str, Any]) -> list[str]:
    from ..rules import dish_incompatibilities

    return dish_incompatibilities(
        diet=pref["diet"],
        user_allergens=pref["allergens"],
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
    )


def _money_line(amount: float) -> str:
    return f"₹{amount:.2f}"


def _summary_text(
    restaurant: Restaurant,
    lines: list[dict[str, Any]],
    totals: dict[str, float],
    eta: int,
    budget: dict[str, Any],
    high_value: bool,
) -> str:
    parts = [f"Order preview — {restaurant.name} ({restaurant.id}), {restaurant.city}"]
    for line in lines:
        parts.append(
            f"- {line['quantity']} × {line['name']} ({line['dish_id']}) @ {_money_line(line['unit_price'])} "
            f"= {_money_line(line['line_total'])}"
        )
    parts.append(f"Subtotal: {_money_line(totals['subtotal'])}")
    parts.append(f"Delivery fee: {_money_line(totals['delivery_fee'])}")
    parts.append(f"Tax: {_money_line(totals['tax'])}")
    parts.append(f"Total: {_money_line(totals['total'])}")
    parts.append(f"Estimated delivery: {eta} minutes")
    if budget.get("effective_cap") is not None:
        parts.append(
            f"Budget cap: {_money_line(budget['effective_cap'])}; remaining: {_money_line(budget['remaining'])}"
        )
    if high_value:
        parts.append(
            f"Above {_money_line(settings.high_value_threshold_inr)}: an extra explicit confirmation is required."
        )
    return "\n".join(parts)


def preview_order(db: Session, user: User, *, max_total: float | None = None) -> dict[str, Any]:
    """Validate the cart and issue a single-use confirmation code bound to the cart state."""
    pref_row = user.preferences
    cart = find_cart(db, user.id)
    validated = _validate_cart_for_order(db, user, cart, max_total)
    restaurant = validated["restaurant"]
    lines = validated["lines"]
    totals = validated["totals"]
    eta = validated["eta_minutes"]

    cap = effective_cap(pref_row.budget, max_total)
    if cap is not None and totals["total"] > cap + 1e-9:
        raise_budget_exceeded(pref_row, max_total, totals["total"], action="preview this order")

    now = utcnow()
    ttl = int(settings.confirmation_ttl_seconds)
    high_value = totals["total"] > settings.high_value_threshold_inr
    code = generate_confirmation_code()

    # A new preview supersedes any earlier pending confirmation for this user.
    db.execute(
        update(OrderConfirmation)
        .where(OrderConfirmation.user_id == user.id, OrderConfirmation.status == "pending")
        .values(status="superseded")
    )
    conf = OrderConfirmation(
        code_hash=hash_secret(code),
        user_id=user.id,
        cart_id=cart.id,
        cart_version=cart.version,
        cart_hash=validated["cart_hash"],
        restaurant_id=restaurant.id,
        subtotal=totals["subtotal"],
        delivery_fee=totals["delivery_fee"],
        tax=totals["tax"],
        total=totals["total"],
        max_total=max_total,
        eta_minutes=eta,
        high_value=high_value,
        status="pending",
        created_at=now,
        expires_at=now + timedelta(seconds=ttl),
    )
    db.add(conf)
    db.commit()

    binfo = budget_info(pref_row, max_total, totals["total"])
    description, _ = inspect_untrusted_text(restaurant.description)
    items_out = [
        {
            "dish_id": line["dish_id"],
            "name": line["name"],
            "veg_type": line["veg_type"],
            "jain_friendly": line["jain_friendly"],
            "allergens": line["allergens"],
            "unit_price": line["unit_price"],
            "quantity": line["quantity"],
            "line_total": line["line_total"],
            "prep_minutes": line["prep_minutes"],
        }
        for line in lines
    ]
    summary = _summary_text(restaurant, lines, totals, eta, binfo, high_value)
    return {
        "ok": True,
        "confirmation_id": code,
        "single_use": True,
        "expires_at": iso(conf.expires_at),
        "expires_in_seconds": ttl,
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "open_hours": restaurant.open_hours,
            "description": description,
        },
        "items": items_out,
        "item_count": sum(i["quantity"] for i in items_out),
        "subtotal": totals["subtotal"],
        "delivery_fee": totals["delivery_fee"],
        "tax": totals["tax"],
        "total": totals["total"],
        "eta_minutes": eta,
        "eta_breakdown": validated["eta_breakdown"],
        "budget": binfo,
        "requires_extra_confirmation": high_value,
        "high_value_threshold": settings.high_value_threshold_inr,
        "high_value_message": (
            f"This order total is {_money_line(totals['total'])}, which is above "
            f"{_money_line(settings.high_value_threshold_inr)}. The user must confirm a second time. "
            "First call place_order without acknowledge_high_value; the server will reject it and ask for "
            "the second confirmation. After the user explicitly confirms again, call place_order with "
            "acknowledge_high_value=true."
        )
        if high_value
        else None,
        "cart_hash": validated["cart_hash"][:16],
        "cart_version": cart.version,
        "summary_text": summary,
        "next_step": (
            "Show this summary to the user and WAIT for their explicit confirmation. "
            "Only after the user clearly says yes, call place_order with this confirmation_id."
            + (
                " Because the total is above the high-value threshold, a second explicit confirmation is "
                "required (acknowledge_high_value=true)."
                if high_value
                else ""
            )
        ),
    }


# ---------------------------------------------------------------------------
# Lifecycle simulation
# ---------------------------------------------------------------------------
def stage_offsets(eta_minutes: float) -> dict[str, float]:
    """Minutes after placement at which each stage is reached."""
    eta = max(float(eta_minutes), 1.0)
    raw = {
        "confirmed": min(0.5, 0.05 * eta),
        "preparing": 0.15 * eta,
        "ready_for_pickup": 0.45 * eta,
        "out_for_delivery": 0.5 * eta,
        "delivered": eta,
    }
    offsets: dict[str, float] = {"placed": 0.0}
    last = 0.0
    for stage in STAGE_FLOW[1:]:
        value = max(raw[stage], last + 0.05)
        if stage == "delivered":
            value = max(eta, last + 0.05)
        offsets[stage] = value
        last = value
    return offsets


def _simulated_elapsed_minutes(order: Order, now: datetime) -> float:
    real_seconds = max(0.0, (now - order.placed_at).total_seconds())
    return real_seconds * max(settings.order_time_scale, 1e-9) / 60.0


def advance_lifecycle(db: Session, order: Order, now: datetime | None = None) -> bool:
    """Move the order forward according to elapsed simulated time. Returns True if changed."""
    if order.status in ("cancelled", "delivered") or not settings.order_stage_auto_advance:
        return False
    now = now or utcnow()
    offsets = stage_offsets(order.eta_minutes)
    sim_minutes = _simulated_elapsed_minutes(order, now)
    current_idx = STAGE_FLOW.index(order.status) if order.status in STAGE_FLOW else 0
    target_idx = current_idx
    for idx, stage in enumerate(STAGE_FLOW):
        if sim_minutes + 1e-9 >= offsets[stage]:
            target_idx = max(target_idx, idx)
    if target_idx <= current_idx:
        return False
    scale = max(settings.order_time_scale, 1e-9)
    changed = False
    for stage in STAGE_FLOW[current_idx + 1 : target_idx + 1]:
        at = order.placed_at + timedelta(seconds=offsets[stage] * 60.0 / scale)
        at = min(at, now)
        order.status = stage
        db.add(
            OrderEvent(
                order_id=order.id,
                status=stage,
                note="Status updated by the simulated order lifecycle.",
                created_at=at,
            )
        )
        if stage == "delivered":
            order.delivered_at = at
        changed = True
    order.updated_at = now
    return changed


def force_advance(db: Session, order: Order) -> bool:
    """Demo/testing control: move the order to the next lifecycle stage."""
    if order.status == "cancelled":
        raise CommerceError("ORDER_NOT_ADVANCEABLE", "A cancelled order cannot change status.", status_code=409)
    if order.status == "delivered":
        raise CommerceError("ORDER_ALREADY_DELIVERED", "This order is already delivered.", status_code=409)
    idx = STAGE_FLOW.index(order.status)
    if idx >= len(STAGE_FLOW) - 1:
        raise CommerceError("ORDER_ALREADY_DELIVERED", "This order is already delivered.", status_code=409)
    nxt = STAGE_FLOW[idx + 1]
    now = utcnow()
    order.status = nxt
    order.updated_at = now
    if nxt == "delivered":
        order.delivered_at = now
    db.add(
        OrderEvent(
            order_id=order.id,
            status=nxt,
            note="Status advanced with the demo/testing control (no real delivery provider).",
            created_at=now,
        )
    )
    return True


def _get_owned_order(db: Session, user_id: str, order_id: str) -> Order:
    oid = (order_id or "").strip().upper()
    order = db.execute(
        select(Order)
        .options(
            selectinload(Order.items),
            selectinload(Order.events),
            selectinload(Order.restaurant),
        )
        .where(Order.id == oid)
    ).scalar_one_or_none()
    if order is None:
        raise CommerceError("ORDER_NOT_FOUND", f"Order '{order_id}' does not exist.", status_code=404)
    if order.user_id != user_id:
        raise CommerceError(
            "ORDER_FORBIDDEN", "This order belongs to another user.", status_code=403
        )
    return order


def order_payload(db: Session, order: Order) -> dict[str, Any]:
    restaurant = order.restaurant
    events = sorted(order.events, key=lambda e: e.created_at)
    now = utcnow()
    events_by_status: dict[str, datetime] = {}
    for ev in events:
        events_by_status.setdefault(ev.status, ev.created_at)

    is_cancelled = order.status == "cancelled"
    if is_cancelled:
        current_idx = -1
    elif order.status in STAGE_FLOW:
        current_idx = STAGE_FLOW.index(order.status)
    else:
        current_idx = 0

    stages: list[dict[str, Any]] = []
    for idx, stage in enumerate(STAGE_FLOW):
        reached = (not is_cancelled and idx <= current_idx) or (is_cancelled and stage in events_by_status)
        stages.append(
            {
                "status": stage,
                "label": STATUS_LABELS[stage],
                "reached": reached,
                "current": (not is_cancelled) and stage == order.status,
                "at": iso(events_by_status.get(stage)),
            }
        )

    progress = STATUS_PROGRESS.get(order.status, 0)
    if is_cancelled:
        progress = max(0, min(95, int(round((len(events_by_status) - 1) / len(STAGE_FLOW) * 100))))
    next_status = None
    if order.status in STAGE_FLOW:
        idx = STAGE_FLOW.index(order.status)
        if idx < len(STAGE_FLOW) - 1:
            next_status = STAGE_FLOW[idx + 1]

    eta = int(order.eta_minutes)
    remaining: int | None = None
    if order.status not in ("delivered", "cancelled"):
        sim = _simulated_elapsed_minutes(order, now)
        remaining = max(0, int(round(eta - min(sim, eta))))

    description, _ = inspect_untrusted_text(restaurant.description) if restaurant else ("", False)
    return {
        "id": order.id,
        "user_id": order.user_id,
        "status": order.status,
        "status_label": STATUS_LABELS.get(order.status, order.status),
        "status_index": (STAGE_FLOW.index(order.status) + 1) if order.status in STAGE_FLOW else 0,
        "progress_percent": progress,
        "restaurant": {
            "id": restaurant.id,
            "name": restaurant.name,
            "city": restaurant.city,
            "cuisine": restaurant.cuisine,
            "rating": restaurant.rating,
            "description": description,
            "open_hours": restaurant.open_hours,
        }
        if restaurant
        else None,
        "items": [
            {
                "dish_id": it.dish_id,
                "name": it.name,
                "veg_type": it.veg_type,
                "jain_friendly": bool(it.jain_friendly),
                "allergens": list(it.allergens or []),
                "unit_price": it.unit_price,
                "quantity": it.quantity,
                "line_total": it.line_total,
            }
            for it in order.items
        ],
        "item_count": sum(it.quantity for it in order.items),
        "subtotal": order.subtotal,
        "delivery_fee": order.delivery_fee,
        "tax": order.tax,
        "total": order.total,
        "eta_minutes": eta,
        "remaining_minutes": remaining,
        "placed_at": iso(order.placed_at),
        "estimated_delivery_at": iso(order.estimated_delivery_at),
        "delivered_at": iso(order.delivered_at),
        "cancelled_at": iso(order.cancelled_at),
        "high_value": bool(order.high_value),
        "delivery_address": order.delivery_address,
        "can_cancel": order.status in CANCELLABLE_STATUSES,
        "next_status": next_status,
        "tracking": {
            "stages": stages,
            "events": [
                {"status": e.status, "label": STATUS_LABELS.get(e.status, e.status), "note": e.note, "at": iso(e.created_at)}
                for e in events
            ],
            "progress_percent": progress,
            "remaining_minutes": remaining,
            "note": LIFECYCLE_NOTE,
        },
    }


def track_order(db: Session, user_id: str, order_id: str) -> dict[str, Any]:
    order = _get_owned_order(db, user_id, order_id)
    changed = advance_lifecycle(db, order)
    if changed:
        db.commit()
        db.refresh(order)
    return {"ok": True, "order": order_payload(db, order)}


def advance_order(db: Session, user_id: str, order_id: str) -> dict[str, Any]:
    order = _get_owned_order(db, user_id, order_id)
    # Apply any time-based transitions first, then step once more.
    advance_lifecycle(db, order)
    db.flush()
    force_advance(db, order)
    db.commit()
    db.refresh(order)
    return {"ok": True, "order": order_payload(db, order), "simulated": True}


def cancel_order(db: Session, user_id: str, order_id: str) -> dict[str, Any]:
    order = _get_owned_order(db, user_id, order_id)
    now = utcnow()
    advance_lifecycle(db, order, now)
    db.flush()
    if order.status == "cancelled":
        db.commit()
        raise CommerceError(
            "ORDER_NOT_CANCELLABLE",
            "This order is already cancelled.",
            status_code=409,
            details={"status": order.status},
        )
    if order.status not in CANCELLABLE_STATUSES:
        db.commit()
        raise CommerceError(
            "ORDER_NOT_CANCELLABLE",
            f"This order cannot be cancelled because its status is '{order.status}' "
            f"({STATUS_LABELS.get(order.status, order.status)}). Cancellation is only allowed while the order is "
            "placed, confirmed or being prepared.",
            status_code=409,
            details={"status": order.status, "cancellable_statuses": list(CANCELLABLE_STATUSES)},
        )
    order.status = "cancelled"
    order.cancelled_at = now
    order.updated_at = now
    db.add(
        OrderEvent(
            order_id=order.id,
            status="cancelled",
            note="Order cancelled by the customer.",
            created_at=now,
        )
    )
    db.commit()
    db.refresh(order)
    return {"ok": True, "order": order_payload(db, order), "message": f"Order {order.id} was cancelled."}


def place_order(
    db: Session,
    user_id: str,
    confirmation_id: str | None,
    *,
    acknowledge_high_value: bool = False,
) -> dict[str, Any]:
    """Consume a confirmation code and atomically create the order.

    The whole check-and-create sequence runs in one database transaction. On
    PostgreSQL the confirmation row is locked with SELECT ... FOR UPDATE; the
    cart hash, the pending-status guard on the final UPDATE and the unique
    constraint on orders.confirmation_id together prevent double placement.
    """
    raw = (confirmation_id or "").strip()
    if not raw:
        raise CommerceError(
            "CONFIRMATION_REQUIRED",
            "place_order needs the confirmation_id returned by preview_order. No order was placed. "
            "Call preview_order first and wait for the user's explicit confirmation.",
            status_code=400,
        )
    code_hash = hash_secret(raw)
    now = utcnow()

    try:
        user = db.execute(
            select(User).options(selectinload(User.preferences)).where(User.id == user_id)
        ).scalar_one_or_none()
        if user is None or user.preferences is None:
            raise CommerceError("UNAUTHORIZED", "User not found.", status_code=401)
        pref_row: UserPreference = user.preferences

        conf = db.execute(
            select(OrderConfirmation)
            .where(OrderConfirmation.code_hash == code_hash)
            .with_for_update()
        ).scalar_one_or_none()
        if conf is None:
            raise CommerceError(
                "INVALID_CONFIRMATION",
                "This confirmation ID is not valid. Call preview_order to get a new one. No order was placed.",
                status_code=400,
            )
        if conf.user_id != user_id:
            raise CommerceError(
                "CONFIRMATION_FORBIDDEN",
                "This confirmation ID belongs to another user. No order was placed.",
                status_code=403,
            )
        if conf.status == "used":
            raise CommerceError(
                "CONFIRMATION_USED",
                "This confirmation ID was already used. Each confirmation is single-use. Call preview_order to get a new one.",
                status_code=409,
                details={"status": "used", "used_at": iso(conf.used_at)},
            )
        if conf.status == "superseded":
            raise CommerceError(
                "CONFIRMATION_SUPERSEDED",
                "A newer preview replaced this confirmation. Use the confirmation ID from the latest preview_order call.",
                status_code=409,
                details={"status": "superseded"},
            )
        if conf.status == "invalidated":
            raise CommerceError(
                "CONFIRMATION_INVALIDATED",
                "This confirmation was invalidated because the cart changed. Call preview_order again.",
                status_code=409,
                details={"status": "invalidated"},
            )
        if conf.status == "expired" or conf.expires_at <= now:
            if conf.status == "pending":
                conf.status = "expired"
                db.commit()
            raise CommerceError(
                "CONFIRMATION_EXPIRED",
                "This confirmation ID has expired. Call preview_order again and reconfirm with the user. No order was placed.",
                status_code=410,
                details={"status": "expired", "expired_at": iso(conf.expires_at)},
            )
        if conf.status != "pending":
            raise CommerceError("INVALID_CONFIRMATION", "This confirmation ID cannot be used.", status_code=400)

        cart = find_cart(db, user_id)
        try:
            validated = _validate_cart_for_order(db, user, cart, conf.max_total)
        except CommerceError as exc:
            conf.status = "invalidated"
            db.commit()
            raise CommerceError(
                "CART_CHANGED",
                "The cart is no longer valid for this confirmation (" + exc.message + "). No order was placed. "
                "Fix the cart and call preview_order again.",
                status_code=409,
                details={"reason": exc.code, "original_error": exc.to_dict()},
            ) from exc

        if (
            cart is None
            or cart.version != conf.cart_version
            or validated["cart_hash"] != conf.cart_hash
            or round(validated["totals"]["total"], 2) != round(conf.total, 2)
        ):
            conf.status = "invalidated"
            db.commit()
            raise CommerceError(
                "CART_CHANGED",
                "The cart changed after the preview, so this confirmation is no longer valid. No order was placed. "
                "Call preview_order again and reconfirm with the user.",
                status_code=409,
                details={
                    "preview_cart_version": conf.cart_version,
                    "current_cart_version": cart.version if cart is not None else None,
                },
            )

        totals = validated["totals"]
        restaurant: Restaurant = validated["restaurant"]
        lines = validated["lines"]
        eta = validated["eta_minutes"]

        cap = effective_cap(pref_row.budget, conf.max_total)
        if cap is not None and totals["total"] > cap + 1e-9:
            raise_budget_exceeded(pref_row, conf.max_total, totals["total"], action="place this order")

        if conf.high_value and not acknowledge_high_value:
            raise CommerceError(
                "HIGH_VALUE_CONFIRMATION_REQUIRED",
                (
                    f"This order total is ₹{totals['total']:.2f}, above ₹{settings.high_value_threshold_inr:.0f}. "
                    "Ask the user to confirm this total explicitly one more time, then call place_order again with "
                    "acknowledge_high_value=true. No order was placed yet."
                ),
                status_code=400,
                details={
                    "total": totals["total"],
                    "high_value_threshold": settings.high_value_threshold_inr,
                    "requires_extra_confirmation": True,
                },
            )

        # Atomically claim the confirmation.
        claimed = db.execute(
            update(OrderConfirmation)
            .where(OrderConfirmation.id == conf.id, OrderConfirmation.status == "pending")
            .values(status="used", used_at=now)
        )
        if claimed.rowcount != 1:
            raise CommerceError(
                "CONFIRMATION_USED",
                "This confirmation ID was already used. No duplicate order was placed.",
                status_code=409,
            )

        user_lat, user_lng, _ = user_location(city=pref_row.city, lat=pref_row.lat, lng=pref_row.lng)
        address = (pref_row.address or f"{pref_row.city} (city centre)")[:255]
        order = Order(
            id=_new_order_id(),
            user_id=user_id,
            restaurant_id=restaurant.id,
            confirmation_id=conf.id,
            status="placed",
            subtotal=totals["subtotal"],
            delivery_fee=totals["delivery_fee"],
            tax=totals["tax"],
            total=totals["total"],
            eta_minutes=eta,
            high_value=bool(conf.high_value),
            delivery_address=address,
            delivery_lat=user_lat,
            delivery_lng=user_lng,
            placed_at=now,
            estimated_delivery_at=now + timedelta(minutes=eta),
            updated_at=now,
        )
        db.add(order)
        db.flush()
        for line in lines:
            db.add(
                OrderItem(
                    order_id=order.id,
                    dish_id=line["dish_id"],
                    name=line["name"],
                    veg_type=line["veg_type"],
                    jain_friendly=line["jain_friendly"],
                    allergens=line["allergens"],
                    unit_price=line["unit_price"],
                    quantity=line["quantity"],
                    line_total=line["line_total"],
                    prep_minutes=line["prep_minutes"],
                )
            )
        db.add(
            OrderEvent(
                order_id=order.id,
                status="placed",
                note="Order placed after explicit user confirmation.",
                created_at=now,
            )
        )

        # Empty the cart now that its contents became an order.
        for item in cart_lines(db, cart.id):
            db.delete(item)
        cart.restaurant_id = None
        cart.version = (cart.version or 0) + 1
        cart.updated_at = now
        db.commit()
    except CommerceError:
        db.rollback()
        raise
    except IntegrityError as exc:
        db.rollback()
        raise CommerceError(
            "CONFIRMATION_USED",
            "This confirmation was already used. No duplicate order was placed.",
            status_code=409,
        ) from exc
    except Exception:
        db.rollback()
        raise

    db.expire_all()
    order = _get_owned_order(db, user_id, order.id)
    payload = order_payload(db, order)
    return {
        "ok": True,
        "order": payload,
        "message": (
            f"Order {payload['id']} placed successfully at {payload['restaurant']['name']}. "
            f"Total ₹{payload['total']:.2f}. Estimated delivery in {payload['eta_minutes']} minutes."
        ),
    }


def _new_order_id() -> str:
    return "ORD-" + secrets.token_hex(5).upper()


def list_orders(db: Session, user_id: str) -> dict[str, Any]:
    orders = (
        db.execute(
            select(Order)
            .options(
                selectinload(Order.items),
                selectinload(Order.events),
                selectinload(Order.restaurant),
            )
            .where(Order.user_id == user_id)
            .order_by(Order.placed_at.desc())
        )
        .scalars()
        .all()
    )
    changed = False
    for order in orders:
        if advance_lifecycle(db, order):
            changed = True
    if changed:
        db.commit()
        for order in orders:
            db.refresh(order)
    return {"ok": True, "orders": [order_payload(db, o) for o in orders], "count": len(orders)}
