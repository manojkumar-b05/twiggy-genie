"""Authentication tests: token creation, hashing, expiry, revocation and isolation."""

from __future__ import annotations

from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import AuthToken, utcnow
from app.security import hash_secret

from .conftest import auth_headers, mcp_client


def test_eval_token_creates_fresh_user_with_secure_token(base_url):
    import httpx

    payload = {"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500}
    first = httpx.post(f"{base_url}/api/eval/token", json=payload, timeout=30)
    second = httpx.post(f"{base_url}/api/eval/token", json=payload, timeout=30)
    assert first.status_code == 201 and second.status_code == 201
    a, b = first.json(), second.json()
    assert a["token"].startswith("tg_") and len(a["token"]) > 40
    assert a["token"] != b["token"]
    assert a["user_id"] != b["user_id"]
    assert a["token_type"] == "Bearer"
    assert a["profile"]["diet"] == "veg"
    assert a["profile"]["allergens"] == ["peanut"]
    assert a["profile"]["city"] == "Chennai"
    assert a["profile"]["budget"] == 500
    assert a["expires_at"]


def test_session_alias_also_creates_user(base_url):
    import httpx

    resp = httpx.post(f"{base_url}/api/auth/session", json={"diet": "jain", "allergens": [], "city": "Mumbai"}, timeout=30)
    assert resp.status_code == 201 and resp.json()["token"].startswith("tg_")


@pytest.mark.parametrize(
    "payload,code",
    [
        ({"diet": "keto", "allergens": [], "city": "Chennai"}, "INVALID_DIET"),
        ({"diet": "veg", "allergens": ["unicorn"], "city": "Chennai"}, "INVALID_ALLERGEN"),
        ({"diet": "veg", "allergens": [], "city": "   "}, "INVALID_CITY"),
        ({"diet": "veg", "allergens": [], "city": "Chennai", "budget": -10}, "VALIDATION_ERROR"),
        ({"diet": "veg", "allergens": []}, "VALIDATION_ERROR"),
    ],
)
def test_invalid_token_requests_are_rejected(http, payload, code):
    resp = http.post("/api/eval/token", json=payload)
    assert resp.status_code == 422
    assert resp.json()["error"]["code"] == code


def test_diet_and_allergens_are_normalized(base_url):
    import httpx

    resp = httpx.post(
        f"{base_url}/api/eval/token",
        json={"diet": "Vegetarian", "allergens": ["Peanuts", "milk"], "city": "Pune", "budget": 0},
        timeout=30,
    )
    assert resp.status_code == 422  # budget 0 is invalid
    resp = httpx.post(
        f"{base_url}/api/eval/token",
        json={"diet": "Vegetarian", "allergens": ["Peanuts", "milk"], "city": "Pune"},
        timeout=30,
    )
    assert resp.status_code == 201
    profile = resp.json()["profile"]
    assert profile["diet"] == "veg"
    assert profile["allergens"] == ["peanut", "dairy"]


def test_raw_token_is_only_stored_as_sha256_hash(http, session_factory):
    resp = http.post("/api/eval/token", json={"diet": "veg", "allergens": [], "city": "Chennai"})
    token = resp.json()["token"]
    user_id = resp.json()["user_id"]
    with session_factory() as db:
        rows = db.execute(select(AuthToken).where(AuthToken.user_id == user_id)).scalars().all()
        assert len(rows) == 1
        assert rows[0].token_hash == hash_secret(token)
        assert token not in rows[0].token_hash


def test_me_requires_valid_bearer_token(http, new_user):
    token, profile, user_id = new_user(diet="veg", city="Delhi", budget=300)
    ok = http.get("/api/auth/me", headers=auth_headers(token))
    assert ok.status_code == 200
    body = ok.json()
    assert body["user_id"] == user_id
    assert body["profile"]["city"] == "Delhi" and body["profile"]["budget"] == 300

    missing = http.get("/api/auth/me")
    assert missing.status_code == 401
    assert missing.headers.get("www-authenticate") == "Bearer"
    assert missing.json()["error"]["code"] == "UNAUTHORIZED"

    wrong = http.get("/api/auth/me", headers=auth_headers("tg_" + "x" * 43))
    assert wrong.status_code == 401
    basic = http.get("/api/auth/me", headers={"Authorization": f"Basic {token}"})
    assert basic.status_code == 401
    # The token is never echoed back in an error response.
    assert token not in wrong.text and token not in missing.text


def test_revoked_token_is_rejected_everywhere(http, mcp_url, new_user):
    import asyncio

    token, _, _ = new_user()
    assert http.post("/api/auth/revoke", headers=auth_headers(token)).status_code == 200
    me = http.get("/api/auth/me", headers=auth_headers(token))
    assert me.status_code == 401
    assert http.get("/api/cart", headers=auth_headers(token)).status_code == 401

    async def use_mcp():
        async with mcp_client(mcp_url, token) as client:
            await client.list_tools()

    with pytest.raises(Exception):
        asyncio.run(use_mcp())


def test_expired_token_is_rejected(http, session_factory, new_user):
    token, _, user_id = new_user()
    with session_factory() as db:
        row = db.execute(select(AuthToken).where(AuthToken.user_id == user_id)).scalar_one()
        row.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert http.get("/api/auth/me", headers=auth_headers(token)).status_code == 401
    assert http.get("/api/cart", headers=auth_headers(token)).status_code == 401


def test_carts_and_orders_are_isolated_between_users(http, new_user):
    token_a, _, _ = new_user()
    token_b, _, _ = new_user()
    add = http.post(
        "/api/cart/items",
        headers=auth_headers(token_a),
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    assert add.status_code == 201
    cart_b = http.get("/api/cart", headers=auth_headers(token_b)).json()["cart"]
    assert cart_b["empty"] is True and cart_b["items"] == []
    cart_a = http.get("/api/cart", headers=auth_headers(token_a)).json()["cart"]
    assert cart_a["item_count"] == 1
