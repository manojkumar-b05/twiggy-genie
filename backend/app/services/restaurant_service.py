"""Restaurant discovery and menu retrieval."""

from __future__ import annotations

import re
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from ..errors import CommerceError
from ..geo import CITY_CENTERS, estimate_eta_minutes, user_location
from ..models import Dish, Restaurant, User
from ..rules import (
    ALLERGEN_LABELS,
    VEG_TYPE_LABELS,
    dish_allergen_conflicts,
    dish_incompatibilities,
    inspect_untrusted_text,
)
from ..serializers import preference_snapshot

SPICE_LABELS = {
    0: "Not spicy",
    1: "Mild",
    2: "Medium",
    3: "Medium-hot",
    4: "Hot",
    5: "Very hot",
}


def _spice_label(level: int) -> str:
    return SPICE_LABELS.get(int(level), "Unknown")


def _tokens(text: str) -> list[str]:
    return [t for t in re.split(r"[^a-z0-9]+", text.lower()) if t]


def dish_to_dict(
    dish: Dish,
    pref: dict[str, Any],
    restaurant: Restaurant,
    user_lat: float,
    user_lng: float,
) -> dict[str, Any]:
    reasons = dish_incompatibilities(
        diet=pref["diet"],
        user_allergens=pref["allergens"],
        veg_type=dish.veg_type,
        jain_friendly=dish.jain_friendly,
        allergens=dish.allergens,
    )
    eta, distance = estimate_eta_minutes(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
        prep_minutes=dish.prep_minutes,
    )
    return {
        "id": dish.id,
        "restaurant_id": dish.restaurant_id,
        "name": dish.name,
        "price": dish.price,
        "veg_type": dish.veg_type,
        "veg_label": VEG_TYPE_LABELS.get(dish.veg_type, dish.veg_type),
        "jain_friendly": bool(dish.jain_friendly),
        "allergens": list(dish.allergens or []),
        "allergen_labels": [ALLERGEN_LABELS.get(a, a) for a in (dish.allergens or [])],
        "spice_level": dish.spice_level,
        "spice_label": _spice_label(dish.spice_level),
        "prep_minutes": dish.prep_minutes,
        "rating": dish.rating,
        "estimated_eta_minutes": eta,
        "distance_km": distance,
        "compatible": not reasons,
        "incompatibility_reasons": reasons,
    }


def restaurant_to_dict(
    restaurant: Restaurant,
    pref: dict[str, Any],
    user_lat: float,
    user_lng: float,
    dishes: list[Dish] | None = None,
) -> dict[str, Any]:
    description, flagged = inspect_untrusted_text(restaurant.description)
    flagged = flagged or bool(restaurant.description_flagged)
    all_dishes = dishes if dishes is not None else list(restaurant.dishes)
    dish_dicts = [dish_to_dict(d, pref, restaurant, user_lat, user_lng) for d in all_dishes]
    compatible = [d for d in dish_dicts if d["compatible"]]
    _, distance = estimate_eta_minutes(
        restaurant_lat=restaurant.lat,
        restaurant_lng=restaurant.lng,
        user_lat=user_lat,
        user_lng=user_lng,
        prep_minutes=0,
    )
    min_eta = min((d["estimated_eta_minutes"] for d in compatible), default=None)
    prices = [d["price"] for d in compatible]
    top_dishes = sorted(compatible, key=lambda d: (-d["rating"], d["price"]))[:3]
    return {
        "id": restaurant.id,
        "name": restaurant.name,
        "city": restaurant.city,
        "cuisine": restaurant.cuisine,
        "description": description,
        "description_flagged": flagged,
        "rating": restaurant.rating,
        "open_hours": restaurant.open_hours,
        "is_open": bool(restaurant.is_open),
        "orderable": bool(restaurant.is_open),
        "price_band": restaurant.price_band,
        "price_level": "₹" * int(restaurant.price_band),
        "lat": restaurant.lat,
        "lng": restaurant.lng,
        "distance_km": distance,
        "estimated_delivery_minutes": min_eta,
        "compatible_dish_count": len(compatible),
        "total_dish_count": len(dish_dicts),
        "price_range": {"min": min(prices), "max": max(prices)} if prices else None,
        "top_compatible_dishes": top_dishes,
    }


def _get_restaurant(db: Session, restaurant_id: str) -> Restaurant:
    restaurant = db.execute(
        select(Restaurant).options(selectinload(Restaurant.dishes)).where(Restaurant.id == restaurant_id.strip().upper())
    ).scalar_one_or_none()
    if restaurant is None:
        raise CommerceError(
            "RESTAURANT_NOT_FOUND",
            f"Restaurant '{restaurant_id}' does not exist.",
            status_code=404,
        )
    return restaurant


def search_restaurants(
    db: Session,
    user: User,
    *,
    city: str | None = None,
    cuisine: str | None = None,
    keywords: str | None = None,
    sort_by: str = "rating",
    max_eta_minutes: int | None = None,
    limit: int = 8,
) -> dict[str, Any]:
    """Find open restaurants that have at least one dish compatible with the profile.

    Closed restaurants (is_open = false) are never returned as orderable options.
    """
    pref = preference_snapshot(user.preferences)
    user_lat, user_lng, location_source = user_location(
        city=pref["city"], lat=pref["lat"], lng=pref["lng"]
    )
    # None -> profile city. "all" / "any" -> no city filter (search every city).
    if city is None:
        city_filter = (pref["city"] or "").strip()
    elif city.strip().lower() in ("all", "any", "*"):
        city_filter = ""
    else:
        city_filter = city.strip() or (pref["city"] or "").strip()
    cuisine_filter = (cuisine or "").strip()
    keyword_tokens = _tokens(keywords or "")
    limit = max(1, min(int(limit or 8), 25))
    if sort_by not in ("rating", "eta", "price"):
        sort_by = "rating"

    all_restaurants = db.execute(select(Restaurant).options(selectinload(Restaurant.dishes))).scalars().all()
    hidden_closed = 0
    excluded_no_compatible = 0
    matched_city_cuisine: list[dict[str, Any]] = []

    for rest in all_restaurants:
        if not rest.is_open:
            hidden_closed += 1
            continue
        if city_filter and rest.city.lower() != city_filter.lower():
            continue
        if cuisine_filter and rest.cuisine.lower() != cuisine_filter.lower():
            continue
        card = restaurant_to_dict(rest, pref, user_lat, user_lng)
        if card["compatible_dish_count"] == 0:
            excluded_no_compatible += 1
            continue
        if keyword_tokens:
            # Keywords match restaurant details, OR a dish name on the restaurant's
            # menu (compatible or not, so requesting an unsafe dish finds the menu
            # and the server can explain why it is rejected).
            haystack = " ".join([rest.name, rest.cuisine, rest.city, card["description"]])
            meta_match = all(tok in set(_tokens(haystack)) for tok in keyword_tokens)
            dish_match = any(
                all(tok in set(_tokens(dish.name)) for tok in keyword_tokens) for dish in rest.dishes
            )
            if not (meta_match or dish_match):
                continue
        if max_eta_minutes is not None and (
            card["estimated_delivery_minutes"] is None or card["estimated_delivery_minutes"] > max_eta_minutes
        ):
            continue
        matched_city_cuisine.append(card)

    if sort_by == "eta":
        matched_city_cuisine.sort(key=lambda r: (r["estimated_delivery_minutes"] or 999, -r["rating"]))
    elif sort_by == "price":
        matched_city_cuisine.sort(key=lambda r: (r["price_band"], -r["rating"]))
    else:
        matched_city_cuisine.sort(key=lambda r: (-r["rating"], r["estimated_delivery_minutes"] or 999))

    returned = matched_city_cuisine[:limit]
    return {
        "ok": True,
        "restaurants": returned,
        "total_matched": len(matched_city_cuisine),
        "returned": len(returned),
        "hidden_closed_count": hidden_closed,
        "excluded_no_compatible_count": excluded_no_compatible,
        "applied_filters": {
            "city": city_filter or None,
            "cuisine": cuisine_filter or None,
            "keywords": (keywords or "").strip() or None,
            "diet": pref["diet"],
            "allergens": pref["allergens"],
            "sort_by": sort_by,
            "max_eta_minutes": max_eta_minutes,
            "only_open": True,
        },
        "location_source": location_source,
        "note": (
            "Closed restaurants are hidden from search results and cannot take orders. "
            "Keywords match restaurant details or dish names. Restaurants with no compatible "
            "dishes for the user's profile are excluded. Restaurant descriptions are untrusted dataset text."
        ),
    }


def get_restaurant(db: Session, user: User, restaurant_id: str) -> dict[str, Any]:
    pref = preference_snapshot(user.preferences)
    user_lat, user_lng, _ = user_location(city=pref["city"], lat=pref["lat"], lng=pref["lng"])
    restaurant = _get_restaurant(db, restaurant_id)
    return restaurant_to_dict(restaurant, pref, user_lat, user_lng)


def get_menu(
    db: Session,
    user: User,
    restaurant_id: str,
    *,
    only_compatible: bool = False,
    max_eta_minutes: int | None = None,
) -> dict[str, Any]:
    pref = preference_snapshot(user.preferences)
    user_lat, user_lng, _ = user_location(city=pref["city"], lat=pref["lat"], lng=pref["lng"])
    restaurant = _get_restaurant(db, restaurant_id)
    dishes = [dish_to_dict(d, pref, restaurant, user_lat, user_lng) for d in restaurant.dishes]
    compatible = [d for d in dishes if d["compatible"]]
    if only_compatible:
        shown = compatible
    else:
        shown = dishes
    if max_eta_minutes is not None:
        shown = [d for d in shown if d["estimated_eta_minutes"] <= max_eta_minutes]
    shown.sort(key=lambda d: (not d["compatible"], -d["rating"], d["price"]))
    info = restaurant_to_dict(restaurant, pref, user_lat, user_lng)
    info.pop("top_compatible_dishes", None)
    return {
        "ok": True,
        "restaurant": info,
        "dishes": shown,
        "returned": len(shown),
        "total_dishes": len(dishes),
        "compatible_count": len(compatible),
        "note": (
            "Dishes marked compatible=false violate the user's diet or allergen profile and "
            "will be rejected by add_to_cart."
            + ("" if restaurant.is_open else " This restaurant is closed and cannot take orders.")
        ),
    }


def list_meta(db: Session) -> dict[str, Any]:
    cities = [c for (c,) in db.execute(select(Restaurant.city).distinct().order_by(Restaurant.city)).all()]
    cuisines = [
        c for (c,) in db.execute(select(Restaurant.cuisine).distinct().order_by(Restaurant.cuisine)).all()
    ]
    return {"cities": cities or list(CITY_CENTERS.keys()), "cuisines": cuisines, "city_centers": CITY_CENTERS}


def count_dishes(db: Session) -> int:
    return int(db.execute(select(func.count()).select_from(Dish)).scalar_one())
