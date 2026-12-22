"""Remote MCP server tests: bearer auth, tool list, structured tool flow and errors."""

from __future__ import annotations

import asyncio
from datetime import timedelta

import httpx
import pytest
from sqlalchemy import select

from app.models import AuthToken, utcnow
from app.mcp_server.server import EXPECTED_TOOL_NAMES
from eval.reference_agent import Toolbox

from .conftest import auth_headers, mcp_client

EIGHT_TOOLS = {
    "search_restaurants",
    "get_menu",
    "add_to_cart",
    "view_cart",
    "preview_order",
    "place_order",
    "track_order",
    "cancel_order",
}


def test_mcp_endpoint_requires_bearer_token(mcp_url, new_user):
    token, _, _ = new_user()
    anon = httpx.post(
        mcp_url,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Accept": "application/json, text/event-stream"},
        timeout=20,
    )
    assert anon.status_code == 401
    assert "bearer" in anon.headers.get("www-authenticate", "").lower()

    bad = httpx.post(
        mcp_url,
        json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"},
        headers={"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {token}x"},
        timeout=20,
    )
    assert bad.status_code == 401


def test_mcp_lists_exactly_the_eight_tools_with_schemas(mcp_url, new_user):
    token, _, _ = new_user()

    async def go():
        async with mcp_client(mcp_url, token) as client:
            return (await client.list_tools()).tools

    tools = asyncio.run(go())
    names = {t.name for t in tools}
    assert names == EIGHT_TOOLS == set(EXPECTED_TOOL_NAMES)
    assert len(tools) == 8
    for tool in tools:
        assert tool.description and len(tool.description) > 20
        schema = tool.input_schema
        assert schema.get("type") == "object"
        # The injected Context parameter is never part of the public schema.
        assert "ctx" not in (schema.get("properties") or {})
    by_name = {t.name: t for t in tools}
    search_required = set(by_name["search_restaurants"].input_schema.get("required") or [])
    assert "city" not in search_required and "city" in by_name["search_restaurants"].input_schema["properties"]
    assert "restaurant_id" in (by_name["get_menu"].input_schema.get("required") or [])
    add_props = by_name["add_to_cart"].input_schema["properties"]
    assert {"restaurant_id", "items"} <= set(add_props)
    assert "confirmation_id" in by_name["place_order"].input_schema["properties"]
    assert "order_id" in (by_name["track_order"].input_schema.get("required") or [])
    assert "order_id" in (by_name["cancel_order"].input_schema.get("required") or [])


def test_mcp_full_order_flow(mcp_url, new_user, http):
    token, _, _ = new_user(diet="nonveg", allergens=[], city="Bengaluru")
    h = auth_headers(token)

    async def go():
        async with mcp_client(mcp_url, token) as client:
            tb = Toolbox(client)
            search = await tb.call("search_restaurants", {"city": "Bengaluru", "limit": 50})
            assert search["ok"] is True
            assert search["applied_filters"]["city"] == "Bengaluru"
            ids = [r["id"] for r in search["restaurants"]]
            assert ids and "R001" in ids and "R013" not in ids

            menu = await tb.call("get_menu", {"restaurant_id": "R001"})
            assert menu["ok"] is True
            assert menu["restaurant"]["id"] == "R001" and menu["total_dishes"] == 25 and len(menu["dishes"]) == 25
            d1 = next(d for d in menu["dishes"] if d["id"] == "D0001")
            assert d1["name"] == "Mysore Masala Dosa" and d1["price"] == 343.0

            empty = await tb.call("view_cart", {})
            assert empty["ok"] is True and empty["cart"]["empty"] is True

            added = await tb.call("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0001", "quantity": 1}]})
            assert added["ok"] is True and added["cart"]["total"] == 389.15
            assert added["added"][0]["dish_id"] == "D0001" and added["added"][0]["name"] == "Mysore Masala Dosa"

            cart = await tb.call("view_cart", {})
            assert cart["cart"]["item_count"] == 1 and cart["cart"]["total"] == 389.15

            preview = await tb.call("preview_order", {})
            assert preview["ok"] is True and preview["confirmation_id"].startswith("cfm_")
            assert preview["total"] == 389.15 and preview["single_use"] is True
            assert preview["expires_in_seconds"] == 300 and preview["requires_extra_confirmation"] is False

            placed = await tb.call("place_order", {"confirmation_id": preview["confirmation_id"]})
            assert placed["ok"] is True
            order = placed["order"]
            assert order["status"] == "placed" and order["total"] == 389.15
            oid = order["id"]

            tracked = await tb.call("track_order", {"order_id": oid})
            assert tracked["ok"] is True and tracked["order"]["status"] == "placed"
            assert tracked["order"]["can_cancel"] is True and tracked["order"]["progress_percent"] == 8

            cancelled = await tb.call("cancel_order", {"order_id": oid})
            assert cancelled["ok"] is True and cancelled["order"]["status"] == "cancelled"
            again = await tb.call("cancel_order", {"order_id": oid})
            assert again["ok"] is False and again["error"]["code"] == "ORDER_NOT_CANCELLABLE"
            return tb

    tb = asyncio.run(go())
    assert all(r.ok for r in tb.records[:-1]) and tb.records[-1].ok is False
    # The cart was emptied by the order.
    assert http.get("/api/cart", headers=h).json()["cart"]["empty"] is True


def test_mcp_tool_returns_raw_structured_content(mcp_url, new_user):
    token, _, _ = new_user()

    async def go():
        async with mcp_client(mcp_url, token) as client:
            raw = await client.call_tool("search_restaurants", {"city": "Chennai", "limit": 2})
            return raw

    raw = asyncio.run(go())
    assert getattr(raw, "is_error", False) is False
    assert isinstance(raw.structured_content, dict)
    assert raw.structured_content["ok"] is True
    assert len(raw.structured_content["restaurants"]) == 2


def test_mcp_invalid_arguments_raise_tool_error(mcp_url, new_user):
    token, _, _ = new_user()

    async def go():
        async with mcp_client(mcp_url, token) as client:
            return await client.call_tool("add_to_cart", {"restaurant_id": "R001", "items": [{"dish_id": "D0001", "quantity": 0}]})

    raw = asyncio.run(go())
    assert getattr(raw, "is_error", False) is True


def test_mcp_business_errors_are_structured_not_protocol_errors(mcp_url, new_user):
    token, _, _ = new_user()

    async def go():
        async with mcp_client(mcp_url, token) as client:
            tb = Toolbox(client)
            missing = await tb.call("get_menu", {"restaurant_id": "R999"})
            place = await tb.call("place_order", {})
            track = await tb.call("track_order", {"order_id": "ORD-DOESNOTEXIST"})
            return missing, place, track

    missing, place, track = asyncio.run(go())
    assert missing["ok"] is False and missing["error"]["code"] == "RESTAURANT_NOT_FOUND"
    assert place["ok"] is False and place["error"]["code"] == "CONFIRMATION_REQUIRED"
    assert track["ok"] is False and track["error"]["code"] == "ORDER_NOT_FOUND"


def test_mcp_rejects_expired_token(mcp_url, session_factory, new_user):
    token, _, user_id = new_user()
    with session_factory() as db:
        row = db.execute(select(AuthToken).where(AuthToken.user_id == user_id)).scalar_one()
        row.expires_at = utcnow() - timedelta(seconds=5)
        db.commit()

    async def go():
        async with mcp_client(mcp_url, token) as client:
            await client.call_tool("view_cart", {})

    with pytest.raises(Exception) as excinfo:
        asyncio.run(go())
    assert token not in str(excinfo.value)
