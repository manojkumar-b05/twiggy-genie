"""Authentication endpoints."""

from __future__ import annotations

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..serializers import iso, profile_dict
from ..services import auth_service
from .deps import AuthContext, require_auth

router = APIRouter(tags=["auth"])


class TokenRequest(BaseModel):
    diet: str = Field(description="veg | jain | eggetarian | nonveg", examples=["veg"])
    allergens: list[str] = Field(default_factory=list, examples=[["peanut"]])
    city: str = Field(examples=["Chennai"])
    budget: float | None = Field(default=None, gt=0, examples=[500])
    address: str | None = Field(default=None, max_length=255)
    lat: float | None = Field(default=None, ge=-90, le=90)
    lng: float | None = Field(default=None, ge=-180, le=180)


@router.post("/eval/token", status_code=201)
@router.post("/auth/session", status_code=201)
def create_token(payload: TokenRequest, db: Session = Depends(get_db)) -> dict:
    """Create a fresh user with the given preferences and return a bearer token.

    The raw token is returned exactly once. Only its SHA-256 hash is stored.
    """
    return auth_service.create_guest_user(
        db,
        diet=payload.diet,
        allergens=payload.allergens,
        city=payload.city,
        budget=payload.budget,
        address=payload.address,
        lat=payload.lat,
        lng=payload.lng,
    )


@router.get("/auth/me")
def me(auth: AuthContext = Depends(require_auth)) -> dict:
    return {
        "user_id": auth.user.id,
        "created_at": iso(auth.user.created_at),
        "profile": profile_dict(auth.user.preferences, user_id=auth.user.id),
        "token": {
            "expires_at": iso(auth.token_row.expires_at),
            "created_at": iso(auth.token_row.created_at),
        },
    }


@router.post("/auth/revoke")
def revoke(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict:
    auth_service.revoke_token(db, auth.token_row.id)
    return {"ok": True, "message": "Token revoked. It can no longer be used."}
