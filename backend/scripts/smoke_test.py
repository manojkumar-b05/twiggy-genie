"""End-to-end smoke test against a running Twiggy Genie backend.

Usage (from the backend directory, with the API running on :8000):
    python -m scripts.smoke_test --base-url http://127.0.0.1:8000
"""

from __future__ import annotations

import argparse
import asyncio
import sys

import httpx
from mcp import Client
from mcp.client.oauth import BearerAuth


async def run(base: str) -> int:
    r = httpx.get(f"{base}/health")
    print("health:", r.status_code, r.json())
    r = httpx.post(
        f"{base}/api/eval/token",
        json={"diet": "veg", "allergens": ["peanut"], "city": "Chennai", "budget": 500},
    )
    r.raise_for_status()
    tok = r.json()["token"]
    h = {"Authorization": f"Bearer {tok}"}

    r = httpx.get(f"{base}/api/restaurants", headers=h)
    data = r.json()
    print(
        "restaurants:",
        r.status_code,
        data.get("returned"),
        "hidden_closed",
        data.get("hidden_closed_count"),
        [x["id"] for x in data.get("restaurants", [])][:3],
    )

    # Unauthenticated MCP must be rejected.
    async with httpx.AsyncClient() as hc:
        anon = await hc.post(f"{base}/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        print("mcp without token:", anon.status_code, anon.headers.get("www-authenticate"))

    async with Client(f"{base}/mcp", auth=BearerAuth(tok)) as c:
        tools = await c.list_tools()
        print("mcp tools:", [t.name for t in tools.tools])
        d = (await c.call_tool("search_restaurants", {"city": "Chennai", "limit": 3})).structured_content
        print(
            "search:",
            d["ok"],
            d["total_matched"],
            [(x["id"], x["name"], x["estimated_delivery_minutes"]) for x in d["restaurants"]],
        )
        rid = d["restaurants"][0]["id"]
        d = (await c.call_tool("get_menu", {"restaurant_id": rid, "only_compatible": True})).structured_content
        dish = d["dishes"][0]
        print("menu:", d["ok"], d["compatible_count"], dish["id"], dish["name"], dish["price"], dish["estimated_eta_minutes"])
        d = (
            await c.call_tool(
                "add_to_cart",
                {"restaurant_id": rid, "items": [{"dish_id": dish["id"], "quantity": 1}], "max_total": 500},
            )
        ).structured_content
        print("add:", d.get("ok"), d.get("error"), (d.get("cart") or {}).get("total"))
        p = (await c.call_tool("preview_order", {"max_total": 500})).structured_content
        print(
            "preview:",
            p.get("ok"),
            p.get("total"),
            p.get("eta_minutes"),
            "confirmation:",
            (p.get("confirmation_id") or "")[:8] + "...",
            "high:",
            p.get("requires_extra_confirmation"),
        )
        code = p["confirmation_id"]
        o = (await c.call_tool("place_order", {"confirmation_id": code})).structured_content
        print("place:", o.get("ok"), o.get("error"), (o.get("order") or {}).get("id"), (o.get("order") or {}).get("status"))
        oid = o["order"]["id"]
        again = (await c.call_tool("place_order", {"confirmation_id": code})).structured_content
        print("reuse:", again.get("ok"), (again.get("error") or {}).get("code"))
        t = (await c.call_tool("track_order", {"order_id": oid})).structured_content
        print("track:", t["ok"], t["order"]["status"], t["order"]["progress_percent"], t["order"]["can_cancel"])
        async with httpx.AsyncClient() as hc:
            adv = None
            for _ in range(5):  # placed -> delivered takes 5 advances
                adv = await hc.post(f"{base}/api/orders/{oid}/advance", headers=h)
                if adv.status_code != 200:
                    break
            print("advanced:", adv.status_code, adv.json().get("order", {}).get("status") if adv is not None else None)
        c2 = (await c.call_tool("cancel_order", {"order_id": oid})).structured_content
        print("cancel after delivered:", c2.get("ok"), (c2.get("error") or {}).get("code"))
        ok = (
            d.get("ok") is True
            and o.get("ok") is True
            and again.get("ok") is False
            and c2.get("ok") is False
            and adv is not None
            and adv.status_code == 200
            and adv.json()["order"]["status"] == "delivered"
        )
        print("SMOKE:", "PASS" if ok else "FAIL")
        return 0 if ok else 1
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default="http://127.0.0.1:8000")
    args = parser.parse_args()
    try:
        return asyncio.run(run(args.base_url.rstrip("/")))
    except Exception as exc:
        print("SMOKE FAILED:", type(exc).__name__, exc, file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
