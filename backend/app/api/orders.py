"""Order preview, placement, history, tracking and cancellation endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..config import settings
from ..database import get_db
from ..errors import CommerceError
from ..services import order_service
from .deps import AuthContext, require_auth

router = APIRouter(prefix="/orders", tags=["orders"])


class PreviewRequest(BaseModel):
    max_total: float | None = Field(default=None, gt=0)


class PlaceOrderRequest(BaseModel):
    confirmation_id: str | None = None
    acknowledge_high_value: bool = False


@router.post("/preview")
def preview_order(
    payload: PreviewRequest | None = None,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    max_total = payload.max_total if payload is not None else None
    return order_service.preview_order(db, auth.user, max_total=max_total)


@router.post("", status_code=201)
def place_order(
    payload: PlaceOrderRequest, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    return order_service.place_order(
        db, auth.user.id, payload.confirmation_id, acknowledge_high_value=payload.acknowledge_high_value
    )


@router.get("")
def list_orders(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return order_service.list_orders(db, auth.user.id)


@router.get("/{order_id}")
def get_order(order_id: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return order_service.track_order(db, auth.user.id, order_id)


@router.post("/{order_id}/cancel")
def cancel_order(order_id: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return order_service.cancel_order(db, auth.user.id, order_id)


@router.post("/{order_id}/advance")
def advance_order(order_id: str, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    """Demo/testing control: advance the simulated lifecycle by one stage."""
    if not settings.enable_dev_routes:
        raise CommerceError("NOT_FOUND", "Endpoint disabled.", status_code=404)
    return order_service.advance_order(db, auth.user.id, order_id)
