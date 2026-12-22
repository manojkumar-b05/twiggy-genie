"""Token, confirmation-code and cart-hash helpers.

Raw bearer tokens and confirmation codes are never stored. Only SHA-256
hashes are persisted, so a database leak does not expose usable credentials.
"""

from __future__ import annotations

import hashlib
import hmac
import secrets
from typing import Any

TOKEN_PREFIX = "tg_"
CONFIRMATION_PREFIX = "cfm_"


def hash_secret(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def generate_auth_token() -> str:
    """256 bits of entropy, prefixed for easy identification in logs/headers."""
    return f"{TOKEN_PREFIX}{secrets.token_urlsafe(32)}"


def generate_confirmation_code() -> str:
    """192 bits of entropy."""
    return f"{CONFIRMATION_PREFIX}{secrets.token_urlsafe(24)}"


def bearer_token_from_header(header_value: str | None) -> str | None:
    if not header_value:
        return None
    parts = header_value.strip().split(None, 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        return None
    return parts[1].strip()


def mask_secret(raw: str | None) -> str:
    """Safe form for logs: never print a full token or code."""
    if not raw:
        return "<none>"
    if len(raw) <= 10:
        return "***"
    return f"{raw[:5]}...{raw[-2:]}"


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def cart_state_hash(
    *,
    cart_id: str,
    restaurant_id: str | None,
    version: int,
    lines: list[dict[str, Any]],
    subtotal: float,
    delivery_fee: float,
    tax: float,
    total: float,
) -> str:
    """Bind a confirmation to the exact reviewed cart state.

    `lines` must be sorted by dish id. Any change to dishes, quantities,
    prices, totals, restaurant or cart version changes the hash.
    """
    parts = [
        f"cart={cart_id}",
        f"restaurant={restaurant_id or ''}",
        f"version={version}",
    ]
    for line in sorted(lines, key=lambda x: str(x["dish_id"])):
        parts.append(
            f"line={line['dish_id']}x{int(line['quantity'])}@{float(line['unit_price']):.2f}"
        )
    parts.extend(
        [
            f"subtotal={float(subtotal):.2f}",
            f"delivery={float(delivery_fee):.2f}",
            f"tax={float(tax):.2f}",
            f"total={float(total):.2f}",
        ]
    )
    return hashlib.sha256("|".join(parts).encode("utf-8")).hexdigest()
