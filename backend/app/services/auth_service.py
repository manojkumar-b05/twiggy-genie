"""User, preference and bearer-token management."""

from __future__ import annotations

from datetime import timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.orm import Session, selectinload

from ..config import settings
from ..errors import CommerceError
from ..models import AuthToken, User, UserPreference, utcnow
from ..rules import normalize_allergens, normalize_diet
from ..security import generate_auth_token, hash_secret
from ..serializers import iso, profile_dict


def _validate_profile_input(
    *,
    diet: str,
    allergens: list[str] | None,
    city: str,
    budget: float | None,
    lat: float | None,
    lng: float | None,
    address: str | None,
) -> dict[str, Any]:
    try:
        norm_diet = normalize_diet(diet)
    except ValueError as exc:
        raise CommerceError("INVALID_DIET", str(exc), status_code=422) from exc
    try:
        norm_allergens = normalize_allergens(allergens or [])
    except ValueError as exc:
        raise CommerceError("INVALID_ALLERGEN", str(exc), status_code=422) from exc
    norm_city = (city or "").strip()
    if not norm_city or len(norm_city) > 64:
        raise CommerceError("INVALID_CITY", "city is required (1-64 characters).", status_code=422)
    if budget is not None:
        if budget <= 0 or budget > 1_000_000:
            raise CommerceError("INVALID_BUDGET", "budget must be greater than 0.", status_code=422)
        budget = round(float(budget), 2)
    if lat is not None and not (-90 <= lat <= 90):
        raise CommerceError("INVALID_COORDINATES", "lat must be between -90 and 90.", status_code=422)
    if lng is not None and not (-180 <= lng <= 180):
        raise CommerceError("INVALID_COORDINATES", "lng must be between -180 and 180.", status_code=422)
    if (lat is None) != (lng is None):
        raise CommerceError("INVALID_COORDINATES", "Provide both lat and lng, or neither.", status_code=422)
    if address is not None:
        address = address.strip()[:255] or None
    return {
        "diet": norm_diet,
        "allergens": norm_allergens,
        "city": norm_city,
        "budget": budget,
        "lat": lat,
        "lng": lng,
        "address": address,
    }


def create_guest_user(
    db: Session,
    *,
    diet: str,
    allergens: list[str] | None,
    city: str,
    budget: float | None = None,
    lat: float | None = None,
    lng: float | None = None,
    address: str | None = None,
) -> dict[str, Any]:
    """Create a fresh user + preferences + bearer token. Returns the raw token once."""
    clean = _validate_profile_input(
        diet=diet, allergens=allergens, city=city, budget=budget, lat=lat, lng=lng, address=address
    )
    now = utcnow()
    user = User(created_at=now)
    db.add(user)
    db.flush()
    pref = UserPreference(
        user_id=user.id,
        diet=clean["diet"],
        allergens=clean["allergens"],
        city=clean["city"],
        budget=clean["budget"],
        lat=clean["lat"],
        lng=clean["lng"],
        address=clean["address"],
        updated_at=now,
    )
    db.add(pref)
    raw_token = generate_auth_token()
    token_row = AuthToken(
        user_id=user.id,
        token_hash=hash_secret(raw_token),
        created_at=now,
        expires_at=now + timedelta(seconds=settings.auth_token_ttl_seconds),
    )
    db.add(token_row)
    db.commit()
    return {
        "token": raw_token,
        "token_type": "Bearer",
        "expires_at": iso(token_row.expires_at),
        "user_id": user.id,
        "profile": profile_dict(pref, user_id=user.id),
    }


def load_user_with_profile(db: Session, user_id: str) -> User | None:
    return db.execute(
        select(User).options(selectinload(User.preferences)).where(User.id == user_id)
    ).scalar_one_or_none()


def authenticate_token(db: Session, raw_token: str | None) -> tuple[User, AuthToken] | None:
    """Validate a bearer token: hash lookup, revocation and expiry checks."""
    if not raw_token or not raw_token.startswith("tg_"):
        return None
    token_hash = hash_secret(raw_token)
    row = db.execute(select(AuthToken).where(AuthToken.token_hash == token_hash)).scalar_one_or_none()
    if row is None:
        return None
    now = utcnow()
    if row.revoked_at is not None or row.expires_at <= now:
        return None
    user = load_user_with_profile(db, row.user_id)
    if user is None or user.preferences is None:
        return None
    row.last_used_at = now
    db.commit()
    return user, row


def revoke_token(db: Session, token_row_id: str) -> None:
    db.execute(
        update(AuthToken).where(AuthToken.id == token_row_id, AuthToken.revoked_at.is_(None)).values(revoked_at=utcnow())
    )
    db.commit()


def update_profile(
    db: Session,
    user: User,
    *,
    diet: str | None = None,
    allergens: list[str] | None = None,
    city: str | None = None,
    budget: float | None = None,
    budget_provided: bool = False,
    confirm_budget_change: bool = False,
    address: str | None = None,
    address_provided: bool = False,
    lat: float | None = None,
    lng: float | None = None,
    coordinates_provided: bool = False,
) -> UserPreference:
    """Update preferences. A budget change needs explicit confirmation flag."""
    pref = user.preferences
    if pref is None:
        raise CommerceError("PROFILE_NOT_FOUND", "User profile not found.", status_code=404)

    new_budget = pref.budget
    if budget_provided:
        if budget is not None and budget <= 0:
            raise CommerceError("INVALID_BUDGET", "budget must be greater than 0.", status_code=422)
        if budget != pref.budget and not confirm_budget_change:
            raise CommerceError(
                "BUDGET_CHANGE_NOT_CONFIRMED",
                "Budget changes need explicit confirmation. Send confirm_budget_change=true to change the budget.",
                status_code=400,
                details={"current_budget": pref.budget, "requested_budget": budget},
            )
        new_budget = round(float(budget), 2) if budget is not None else None

    new_lat = pref.lat
    new_lng = pref.lng
    if coordinates_provided:
        if lat is not None and not (-90 <= lat <= 90):
            raise CommerceError("INVALID_COORDINATES", "lat must be between -90 and 90.", status_code=422)
        if lng is not None and not (-180 <= lng <= 180):
            raise CommerceError("INVALID_COORDINATES", "lng must be between -180 and 180.", status_code=422)
        if (lat is None) != (lng is None):
            raise CommerceError("INVALID_COORDINATES", "Provide both lat and lng, or neither.", status_code=422)
        new_lat, new_lng = lat, lng

    clean = _validate_profile_input(
        diet=diet if diet is not None else pref.diet,
        allergens=allergens if allergens is not None else list(pref.allergens or []),
        city=city if city is not None else pref.city,
        budget=new_budget,
        lat=new_lat,
        lng=new_lng,
        address=(address if address_provided else pref.address),
    )
    pref.diet = clean["diet"]
    pref.allergens = clean["allergens"]
    pref.city = clean["city"]
    pref.budget = clean["budget"]
    pref.lat = clean["lat"]
    pref.lng = clean["lng"]
    pref.address = clean["address"]
    pref.updated_at = utcnow()
    db.commit()
    db.refresh(pref)
    return pref
