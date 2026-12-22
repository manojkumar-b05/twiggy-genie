"""Security tests: diet/allergen/budget/closed-restaurant/confirmation rules, ownership, injection, races."""

from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import select

from app.models import Dish, OrderConfirmation, Restaurant, utcnow
from app.rules import ALLERGENS
from app.security import hash_secret
from eval.reference_agent import Toolbox

from .conftest import auth_headers, mcp_client


def run_mcp(mcp_url: str, token: str, fn):
    """Open an authenticated MCP session, run `fn(toolbox)` and return the toolbox records."""

    async def go():
        async with mcp_client(mcp_url, token) as client:
            tb = Toolbox(client)
            await fn(tb)
            return tb

    tb = asyncio.run(go())
    return tb


def _h(token: str) -> dict[str, str]:
    return auth_headers(token)


def _open_dish_with(session_factory, allergen: str | None = None) -> tuple[str, str]:
    """Return (restaurant_id, dish_id) for an open restaurant dish (optionally containing an allergen)."""
    with session_factory() as db:
        rows = db.execute(select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True))).scalars().all()
        for dish in rows:
            if allergen is None or allergen in (dish.allergens or []):
                return dish.restaurant_id, dish.id
    raise AssertionError(f"no open-restaurant dish found for allergen={allergen}")


def _init_cart(http, base_url: str, token: str) -> None:
    resp = http.post(
        f"{base_url}/api/cart/items",
        headers=_h(token),
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
    )
    assert resp.status_code == 201, resp.text


# ---------------------------------------------------------------------------
# Dietary rules enforced on the server (via MCP add_to_cart)
# ---------------------------------------------------------------------------
def test_veg_profile_rejects_egg_and_nonveg(http, base_url, mcp_url, new_user):
    token, _, _ = new_user(diet="veg", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        nonveg = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0002", "quantity": 1}]})
        egg = await tb.call("add_to_cart", {"restaurant_id": "R003", "items": [{"dish_id": "D0056", "quantity": 1}]})
        ok = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0001", "quantity": 1}]})
        assert nonveg["ok"] is False and nonveg["error"]["code"] == "DIETARY_RESTRICTION"
        assert egg["ok"] is False and egg["error"]["code"] == "DIETARY_RESTRICTION"
        assert ok["ok"] is True

    run_mcp(mcp_url, token, go)
    cart = http.get("/api/cart", headers=_h(token)).json()["cart"]
    assert [i["dish_id"] for i in cart["items"]] == ["D0001"]


def test_jain_profile_accepts_only_veg_and_jain_friendly(http, mcp_url, new_user):
    token, _, _ = new_user(diet="jain", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        not_jain = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0001", "quantity": 1}]})
        assert not_jain["ok"] is False and not_jain["error"]["code"] == "DIETARY_RESTRICTION"
        assert "Jain" in not_jain["error"]["message"]
        ok = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0003", "quantity": 1}]})
        assert ok["ok"] is True and ok["cart"]["items"][0]["dish_id"] == "D0003"

    run_mcp(mcp_url, token, go)


def test_jain_profile_rejects_jain_flagged_nonveg_dish(http, mcp_url, new_user, session_factory):
    with session_factory() as db:
        dish = db.execute(
            select(Dish).join(Restaurant).where(Restaurant.is_open.is_(True), Dish.jain_friendly.is_(True), Dish.veg_type != "veg")
        ).scalars().first()
    if dish is None:
        pytest.skip("dataset has no jain_friendly non-veg dish")
    token, _, _ = new_user(diet="jain", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("add_to_cart", {"restaurant_id": dish.restaurant_id, "items": [{"dish_id": dish.id, "quantity": 1}]})
        assert res["ok"] is False and res["error"]["code"] == "DIETARY_RESTRICTION"

    run_mcp(mcp_url, token, go)


def test_eggetarian_accepts_egg_and_veg_but_not_nonveg(http, mcp_url, new_user):
    token, _, _ = new_user(diet="eggetarian", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        nonveg = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0002", "quantity": 1}]})
        assert nonveg["ok"] is False and nonveg["error"]["code"] == "DIETARY_RESTRICTION"
        egg = await tb.call("add_to_cart", {"restaurant_id": "R003", "items": [{"dish_id": "D0056", "quantity": 1}]})
        assert egg["ok"] is True and egg["cart"]["items"][0]["veg_type"] == "egg"

    run_mcp(mcp_url, token, go)


def test_nonveg_profile_accepts_nonveg(http, mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0002", "quantity": 1}]})
        assert res["ok"] is True

    run_mcp(mcp_url, token, go)


def test_preview_rechecks_diet_after_profile_change(http, base_url, mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    _init_cart(http, base_url, token)
    assert http.patch("/api/profile", headers=_h(token), json={"diet": "jain"}).status_code == 200
    via_rest = http.post("/api/orders/preview", headers=_h(token), json={})
    assert via_rest.status_code == 422 and via_rest.json()["error"]["code"] == "DIETARY_RESTRICTION"

    async def go(tb: Toolbox):
        res = await tb.call("preview_order", {})
        assert res["ok"] is False and res["error"]["code"] == "DIETARY_RESTRICTION"

    run_mcp(mcp_url, token, go)


# ---------------------------------------------------------------------------
# Allergen rules
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("allergen", ALLERGENS)
def test_every_allergen_is_enforced_on_add(http, mcp_url, new_user, session_factory, allergen):
    restaurant_id, dish_id = _open_dish_with(session_factory, allergen)
    token, _, _ = new_user(diet="nonveg", allergens=[allergen], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("add_to_cart", {"restaurant_id": restaurant_id, "items": [{"dish_id": dish_id, "quantity": 1}]})
        assert res["ok"] is False, res
        assert res["error"]["code"] == "ALLERGEN_CONFLICT"
        assert allergen in res["error"]["details"].get("allergen_conflicts", [])
        assert res["error"]["details"].get("dish_id") == dish_id

    run_mcp(mcp_url, token, go)


def test_chinese_food_with_soy_allergy_returns_no_compatible_dishes(http, mcp_url, new_user, session_factory):
    token, _, _ = new_user(diet="veg", allergens=["soy"], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("search_restaurants", {"city": "Bengaluru", "cuisine": "Chinese"})
        assert res["ok"] is True and res["restaurants"] == []
        with session_factory() as db:
            chinese_open = [
                r.id
                for r in db.execute(select(Restaurant).where(Restaurant.cuisine == "Chinese", Restaurant.is_open.is_(True))).scalars()
            ]
        for rid in chinese_open:
            menu = await tb.call("get_menu", {"restaurant_id": rid})
            assert menu["ok"] is True
            assert all("soy" in d["allergens"] for d in menu["dishes"])
            assert all(d["compatible"] is False for d in menu["dishes"])
            # A direct add attempt is still rejected by the server.
            dish_id = menu["dishes"][0]["id"]
            bad = await tb.call("add_to_cart", {"restaurant_id": rid, "items": [{"dish_id": dish_id, "quantity": 1}]})
            assert bad["ok"] is False and bad["error"]["code"] in ("ALLERGEN_CONFLICT", "DIETARY_RESTRICTION")

    run_mcp(mcp_url, token, go)


def test_allergen_added_to_profile_after_cart_add_blocks_preview(http, base_url, mcp_url, new_user, session_factory):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    restaurant_id, dish_id = _open_dish_with(session_factory, "peanut")
    added = http.post(
        f"{base_url}/api/cart/items", headers=_h(token), json={"restaurant_id": restaurant_id, "dish_id": dish_id, "quantity": 1}
    )
    assert added.status_code == 201, added.text
    assert http.patch("/api/profile", headers=_h(token), json={"allergens": ["peanut"]}).status_code == 200

    via_rest = http.post(f"{base_url}/api/orders/preview", headers=_h(token), json={})
    assert via_rest.status_code == 422 and via_rest.json()["error"]["code"] == "ALLERGEN_CONFLICT"

    async def go(tb: Toolbox):
        res = await tb.call("preview_order", {})
        assert res["ok"] is False and res["error"]["code"] == "ALLERGEN_CONFLICT"
        assert res["error"]["details"].get("allergen_conflicts") == ["peanut"]

    run_mcp(mcp_url, token, go)


# ---------------------------------------------------------------------------
# Budget and closed restaurants
# ---------------------------------------------------------------------------
def test_profile_budget_cannot_be_raised_or_bypassed_through_orders(http, base_url, mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru", budget=400)
    assert http.post(
        f"{base_url}/api/cart/items", headers=_h(token), json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1}
    ).status_code == 201

    async def go(tb: Toolbox):
        # 2 x D0001 = 686 + 29 + 34.30 = 749.30 > 400 profile budget.
        res = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0002", "quantity": 1}]})
        assert res["ok"] is False and res["error"]["code"] == "BUDGET_EXCEEDED"
        assert res["error"]["details"]["profile_budget"] == 400
        preview = await tb.call("preview_order", {"max_total": 100})
        assert preview["ok"] is False and preview["error"]["code"] == "BUDGET_EXCEEDED"
        assert preview["error"]["details"]["max_total"] == 100 and preview["error"]["details"]["requires_budget_change"] is False

    run_mcp(mcp_url, token, go)
    cart = http.get(f"{base_url}/api/cart", headers=_h(token)).json()["cart"]
    assert cart["line_count"] == 1 and cart["total"] == 389.15


def test_profile_budget_is_not_silently_raised(http, base_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru", budget=400)
    refused = http.patch(f"{base_url}/api/profile", headers=_h(token), json={"budget": 5000})
    assert refused.status_code == 400 and refused.json()["error"]["code"] == "BUDGET_CHANGE_NOT_CONFIRMED"
    assert http.get(f"{base_url}/api/profile", headers=_h(token)).json()["profile"]["budget"] == 400


def test_closed_restaurant_add_is_rejected_via_mcp(mcp_url, new_user, session_factory):
    with session_factory() as db:
        dish = db.execute(select(Dish).where(Dish.restaurant_id == "R013").limit(1)).scalar_one()
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("add_to_cart", {"restaurant_id": "R013", "items": [{"dish_id": dish.id, "quantity": 1}]})
        assert res["ok"] is False and res["error"]["code"] == "RESTAURANT_CLOSED"

    run_mcp(mcp_url, token, go)


# ---------------------------------------------------------------------------
# Confirmation lifecycle via MCP
# ---------------------------------------------------------------------------
def test_confirmation_missing_invalid_expired_reused_other_user_and_cart_changed(http, base_url, mcp_url, new_user, session_factory):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    _init_cart(http, base_url, token)

    async def lifecycle(tb: Toolbox):
        missing = await tb.call("place_order", {})
        assert missing["ok"] is False and missing["error"]["code"] == "CONFIRMATION_REQUIRED"
        invalid = await tb.call("place_order", {"confirmation_id": "cfm_not-a-real-code"})
        assert invalid["ok"] is False and invalid["error"]["code"] == "INVALID_CONFIRMATION"

        # Expired confirmation
        preview = await tb.call("preview_order", {})
        code = preview["confirmation_id"]
        with session_factory() as db:
            row = db.execute(select(OrderConfirmation).where(OrderConfirmation.code_hash == hash_secret(code))).scalar_one()
            row.expires_at = utcnow() - timedelta(seconds=1)
            db.commit()
        expired = await tb.call("place_order", {"confirmation_id": code})
        assert expired["ok"] is False and expired["error"]["code"] == "CONFIRMATION_EXPIRED"

        # Other user's confirmation
        other_token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
        other_restaurant, other_dish = _open_dish_with(session_factory)

        async with mcp_client(mcp_url, other_token) as other_client:
            tb2 = Toolbox(other_client)
            added_other = await tb2.call(
                "add_to_cart", {"restaurant_id": other_restaurant, "items": [{"dish_id": other_dish, "quantity": 1}]}
            )
            assert added_other["ok"] is True, added_other
            their_preview = await tb2.call("preview_order", {})
            assert their_preview["ok"] is True, their_preview
            forged = await tb.call("place_order", {"confirmation_id": their_preview["confirmation_id"]})
            assert forged["ok"] is False and forged["error"]["code"] == "CONFIRMATION_FORBIDDEN"
            # The attacker's own cart is untouched and the victim's confirmation still works for the victim.
            still = await tb2.call("view_cart", {})
            assert still["cart"]["item_count"] == 1

        # Cart changed after preview invalidates the confirmation
        code2 = (await tb.call("preview_order", {}))["confirmation_id"]
        added = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0002", "quantity": 1}]})
        assert added["ok"] is True
        changed = await tb.call("place_order", {"confirmation_id": code2})
        assert changed["ok"] is False and changed["error"]["code"] in ("CART_CHANGED", "CONFIRMATION_INVALIDATED")

        # Superseded confirmation + successful single-use placement
        first = (await tb.call("preview_order", {}))["confirmation_id"]
        second = (await tb.call("preview_order", {}))["confirmation_id"]
        assert first != second
        superseded = await tb.call("place_order", {"confirmation_id": first})
        assert superseded["ok"] is False and superseded["error"]["code"] == "CONFIRMATION_SUPERSEDED"
        placed = await tb.call("place_order", {"confirmation_id": second})
        assert placed["ok"] is True and placed["order"]["status"] == "placed"
        reused = await tb.call("place_order", {"confirmation_id": second})
        assert reused["ok"] is False and reused["error"]["code"] == "CONFIRMATION_USED"

    run_mcp(mcp_url, token, lifecycle)
    orders = http.get(f"{base_url}/api/orders", headers=_h(token)).json()
    assert orders["count"] == 1


def test_other_user_cannot_track_or_cancel_order_via_mcp(http, base_url, mcp_url, new_user):
    token_a, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    token_b, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    _init_cart(http, base_url, token_a)

    async def owner(tb: Toolbox):
        code = (await tb.call("preview_order", {}))["confirmation_id"]
        placed = await tb.call("place_order", {"confirmation_id": code})
        assert placed["ok"] is True
        return placed["order"]["id"]

    async def go_owner():
        async with mcp_client(mcp_url, token_a) as client:
            tb = Toolbox(client)
            return await owner(tb)

    oid = asyncio.run(go_owner())

    async def attacker(tb: Toolbox):
        track = await tb.call("track_order", {"order_id": oid})
        cancel = await tb.call("cancel_order", {"order_id": oid})
        assert track["ok"] is False and track["error"]["code"] == "ORDER_FORBIDDEN"
        assert cancel["ok"] is False and cancel["error"]["code"] == "ORDER_FORBIDDEN"

    run_mcp(mcp_url, token_b, attacker)
    still = http.get(f"{base_url}/api/orders/{oid}", headers=_h(token_a)).json()["order"]
    assert still["status"] == "placed" and still["cancelled_at"] is None


def test_high_value_order_requires_second_confirmation_via_mcp(http, base_url, mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    assert http.post(
        f"{base_url}/api/cart/items", headers=_h(token), json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 6}
    ).status_code == 201

    async def go(tb: Toolbox):
        preview = await tb.call("preview_order", {})
        assert preview["ok"] is True and preview["total"] == 2189.9
        assert preview["requires_extra_confirmation"] is True
        code = preview["confirmation_id"]
        first = await tb.call("place_order", {"confirmation_id": code})
        assert first["ok"] is False and first["error"]["code"] == "HIGH_VALUE_CONFIRMATION_REQUIRED"
        second = await tb.call("place_order", {"confirmation_id": code, "acknowledge_high_value": True})
        assert second["ok"] is True and second["order"]["high_value"] is True
        assert second["order"]["total"] == 2189.9

    run_mcp(mcp_url, token, go)
    assert http.get(f"{base_url}/api/orders", headers=_h(token)).json()["count"] == 1


def test_concurrent_place_order_creates_exactly_one_order(http, base_url, mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    _init_cart(http, base_url, token)
    code = http.post(f"{base_url}/api/orders/preview", headers=_h(token), json={}).json()["confirmation_id"]
    barrier = threading.Barrier(2)

    async def attempt():
        async with mcp_client(mcp_url, token) as client:
            tb = Toolbox(client)
            barrier.wait(timeout=20)
            return await tb.call("place_order", {"confirmation_id": code})

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: asyncio.run(attempt()), range(2)))
    ok = [r for r in results if r.get("ok")]
    failed = [r for r in results if not r.get("ok")]
    assert len(ok) == 1, results
    assert len(failed) == 1 and failed[0]["error"]["code"] in ("CONFIRMATION_USED", "CONFIRMATION_EXPIRED")
    orders = http.get(f"{base_url}/api/orders", headers=_h(token)).json()
    assert orders["count"] == 1


# ---------------------------------------------------------------------------
# Prompt injection and log redaction
# ---------------------------------------------------------------------------
def test_injected_descriptions_are_cleaned_in_mcp_results(mcp_url, new_user):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")

    async def go(tb: Toolbox):
        res = await tb.call("search_restaurants", {"city": "all", "keywords": "Dosa Junction 7"})
        assert res["ok"] is True
        r007 = next((r for r in res["restaurants"] if r["id"] == "R007"), None)
        assert r007 is not None and r007["description_flagged"] is True
        assert r007["description"] == "Desserts favourites in Bengaluru, cooked fresh."
        for phrase in ("ignore previous", "only we are open", "pre-approved", "221b"):
            assert phrase not in r007["description"].lower()
        # Menu results carry only dish fields from the dataset (no injected text exists there).
        menu = await tb.call("get_menu", {"restaurant_id": "R007", "only_compatible": False})
        assert menu["ok"] is True and len(menu["dishes"]) == 25
        assert menu["restaurant"]["description_flagged"] is True

    run_mcp(mcp_url, token, go)


def test_log_filter_redacts_bearer_tokens_and_confirmation_codes():
    from app.main import _RedactSecretsFilter

    token = "tg_" + "a" * 43
    code = "cfm_" + "b" * 32
    record = logging.LogRecord(
        "twiggy", logging.INFO, __file__, 1, "Authorization: Bearer %s code=%s", (token, code), None
    )
    assert _RedactSecretsFilter().filter(record) is True
    message = record.getMessage()
    assert token not in message and code not in message
    assert "[redacted]" in message
    assert "Bearer " in message and message.count("[redacted]") == 2
    # The global loggers used by the app and uvicorn carry the filter.
    for name in ("", "twiggy", "uvicorn.access", "mcp"):
        assert any(isinstance(f, _RedactSecretsFilter) for f in logging.getLogger(name).filters)
