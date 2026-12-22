"""Cart REST endpoints (the MCP tools cover add/view; these add update, remove and clear)."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from ..database import get_db
from ..errors import CommerceError
from ..services import cart_service
from .deps import AuthContext, require_auth

router = APIRouter(prefix="/cart", tags=["cart"])


class CartItemIn(BaseModel):
    dish_id: str
    quantity: int = Field(default=1, ge=1, le=100)


class AddToCartRequest(BaseModel):
    restaurant_id: str
    dish_id: str | None = Field(default=None, description="Single-item shortcut")
    quantity: int = Field(default=1, ge=1, le=100)
    items: list[CartItemIn] | None = None
    max_total: float | None = Field(default=None, gt=0)


class UpdateQuantityRequest(BaseModel):
    quantity: int = Field(ge=0, le=100, description="New quantity. 0 removes the line.")
    max_total: float | None = Field(default=None, gt=0)


@router.get("")
def view_cart(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return {"ok": True, "cart": cart_service.serialize_cart(db, auth.user)}


@router.post("/items", status_code=201)
def add_to_cart(
    payload: AddToCartRequest, auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    if payload.items:
        items: list[dict[str, Any]] = [i.model_dump() for i in payload.items]
    elif payload.dish_id:
        items = [{"dish_id": payload.dish_id, "quantity": payload.quantity}]
    else:
        raise CommerceError("EMPTY_ITEMS", "Provide dish_id (with quantity) or items.", status_code=422)
    return cart_service.add_items(
        db, auth.user, payload.restaurant_id, items, max_total=payload.max_total
    )


@router.patch("/items/{dish_id}")
def update_cart_item(
    dish_id: str,
    payload: UpdateQuantityRequest,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return cart_service.update_item(
        db, auth.user, dish_id, payload.quantity, max_total=payload.max_total
    )


@router.delete("/items/{dish_id}")
def remove_cart_item(
    dish_id: str,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    return cart_service.remove_item(db, auth.user, dish_id)


@router.delete("")
def clear_cart(auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)) -> dict[str, Any]:
    return cart_service.clear_cart(db, auth.user)
