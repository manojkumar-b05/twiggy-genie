"""Restaurant discovery, menu, meta and profile endpoints."""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..geo import CITY_CENTERS
from ..rules import ALLERGEN_LABELS, ALLERGENS, DIET_LABELS, DIETS
from ..serializers import pricing_policy, profile_dict
from ..services import auth_service, cart_service, restaurant_service
from .deps import AuthContext, require_auth

router = APIRouter(tags=["commerce"])


@router.get("/meta")
def meta(db: Session = Depends(get_db)) -> dict[str, Any]:
    from ..agent.llm import resolve_llm_config

    data = restaurant_service.list_meta(db)
    llm = resolve_llm_config()
    return {
        "cities": data["cities"],
        "cuisines": data["cuisines"],
        "city_centers": CITY_CENTERS,
        "diets": [{"value": d, "label": DIET_LABELS[d]} for d in DIETS],
        "allergens": [{"value": a, "label": ALLERGEN_LABELS[a]} for a in ALLERGENS],
        "pricing": pricing_policy(),
        "features": {"ai_configured": llm.configured, "ai_provider": llm.provider, "ai_model": llm.model},
    }


@router.get("/restaurants")
def list_restaurants(
    city: str | None = Query(default=None, max_length=64),
    cuisine: str | None = Query(default=None, max_length=64),
    q: str | None = Query(default=None, max_length=120),
    sort: Literal["rating", "eta", "price"] = "rating",
    max_eta: int | None = Query(default=None, ge=1, le=600),
    limit: int = Query(default=24, ge=1, le=50),
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return restaurant_service.search_restaurants(
        db,
        auth.user,
        city=city,
        cuisine=cuisine,
        keywords=q,
        sort_by=sort,
        max_eta_minutes=max_eta,
        limit=limit,
    )


@router.get("/restaurants/{restaurant_id}")
def get_restaurant(
    restaurant_id: str,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return {"ok": True, "restaurant": restaurant_service.get_restaurant(db, auth.user, restaurant_id)}


@router.get("/restaurants/{restaurant_id}/menu")
def get_menu(
    restaurant_id: str,
    only_compatible: bool = False,
    max_eta: int | None = Query(default=None, ge=1, le=600),
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return restaurant_service.get_menu(
        db, auth.user, restaurant_id, only_compatible=only_compatible, max_eta_minutes=max_eta
    )


@router.get("/profile")
def get_profile(auth: AuthContext = Depends(require_auth)) -> dict[str, Any]:
    return {
        "user_id": auth.user.id,
        "profile": profile_dict(auth.user.preferences, user_id=auth.user.id),
        "pricing": pricing_policy(),
    }


class ProfileUpdate(BaseModel):
    diet: str | None = None
    allergens: list[str] | None = None
    city: str | None = Field(default=None, max_length=64)
    budget: float | None = Field(default=None, gt=0)
    confirm_budget_change: bool = Field(
        default=False,
        description="Must be true when the budget value changes. Budget is never changed silently.",
    )
    address: str | None = Field(default=None, max_length=255)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


@router.patch("/profile")
def update_profile(
    payload: ProfileUpdate,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    fields = payload.model_fields_set
    pref = auth_service.update_profile(
        db,
        auth.user,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        budget_provided="budget" in fields,
        confirm_budget_change=payload.confirm_budget_change,
        address=payload.address,
        address_provided="address" in fields,
        lat=payload.lat,
        lng=payload.lng,
        coordinates_provided=("lat" in fields) or ("lng" in fields),
    )
    user = auth_service.load_user_with_profile(db, auth.user.id)
    cart_state = cart_service.serialize_cart(db, user) if user is not None else None
    return {
        "ok": True,
        "profile": profile_dict(pref, user_id=auth.user.id),
        "cart": cart_state,
        "cart_warnings": (cart_state or {}).get("warnings", []),
        "pricing": pricing_policy(),
        "note": (
            f"Budget enforced at ₹{pref.budget:.2f}." if pref.budget is not None else "No profile budget limit is set."
        ),
    }


__all__ = ["router", "settings"]
