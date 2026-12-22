"""Genie agent tests: missing-key behaviour, agent loop over real MCP, guardrails and SSE."""

from __future__ import annotations

import asyncio
import json
from typing import Any

import pytest
from sqlalchemy import select

from app.agent.genie import run_genie_turn
from app.agent.llm import StreamResult
from app.database import SessionLocal
from app.models import ChatMessage, Order

from .conftest import auth_headers

LLM_KEY = "test-key-not-real"


class FakeLLM:
    """Scripted stand-in for OpenAICompatLLM. It calls tools through the agent's real MCP client."""

    def __init__(self, script: list[dict[str, Any]]) -> None:
        self.script = list(script)
        self.calls: list[dict[str, Any]] = []

    async def astream(self, messages, tools, result: StreamResult):
        self.calls.append(
            {
                "messages": json.loads(json.dumps(messages, default=str)),
                "tools": [t["function"]["name"] for t in (tools or [])],
            }
        )
        if not self.script:
            result.content = "No further steps."
            yield {"type": "token", "text": result.content}
            return
        step = self.script.pop(0)
        if step.get("raise"):
            raise RuntimeError(step["raise"])
        if step.get("place_last_preview"):
            args: dict[str, Any] = {}
            for msg in reversed(messages):
                if msg.get("role") != "tool":
                    continue
                try:
                    data = json.loads(msg.get("content") or "{}")
                except Exception:
                    continue
                if isinstance(data, dict) and data.get("confirmation_id"):
                    args = {"confirmation_id": data["confirmation_id"]}
                    if step.get("ack"):
                        args["acknowledge_high_value"] = True
                    break
            if step.get("override_code"):
                args["confirmation_id"] = step["override_code"]
            result.tool_calls = [{"id": "call_place", "name": "place_order", "arguments": json.dumps(args)}]
        elif step.get("tool_calls"):
            result.tool_calls = [
                {"id": f"call_{i}", "name": tc["name"], "arguments": json.dumps(tc.get("arguments", {}))}
                for i, tc in enumerate(step["tool_calls"])
            ]
        text = step.get("content") or ""
        if text:
            mid = max(1, len(text) // 2)
            for part in (text[:mid], text[mid:]):
                if part:
                    result.content += part
                    yield {"type": "token", "text": part}
        result.usage = {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15}


async def _collect(gen):
    return [event async for event in gen]


def _add_via_rest(base_url: str, token: str) -> None:
    import httpx

    resp = httpx.post(
        f"{base_url}/api/cart/items",
        headers=auth_headers(token),
        json={"restaurant_id": "R001", "dish_id": "D0001", "quantity": 1},
        timeout=30,
    )
    assert resp.status_code == 201, resp.text


def _orders_for_user(user_id: str) -> int:
    with SessionLocal() as db:
        return len(db.execute(select(Order).where(Order.user_id == user_id)).scalars().all())


# ---------------------------------------------------------------------------
# Missing key behaviour
# ---------------------------------------------------------------------------
def test_chat_status_reports_missing_key_without_leaking_anything(http):
    status = http.get("/api/chat/status").json()
    assert status["configured"] is False
    assert "LLM_API_KEY" in status["missing"]
    assert "LLM_API_KEY" in status["message"] and "not configured" in status["message"].lower()
    assert "api_key" not in status  # never expose a key field


def test_chat_without_llm_key_returns_helpful_503(http, new_user):
    token, _, _ = new_user()
    for stream in (True, False):
        resp = http.post("/api/chat", headers=auth_headers(token), json={"message": "I want a dosa", "stream": stream})
        assert resp.status_code == 503
        err = resp.json()["error"]
        assert err["code"] == "AI_NOT_CONFIGURED"
        assert "LLM_API_KEY" in err["message"] and "not configured" in err["message"].lower()
        assert err["details"]["configured"] is False
        assert "api_key" not in err["details"]


def test_chat_requires_auth_before_anything_else(http):
    resp = http.post("/api/chat", json={"message": "hi"})
    assert resp.status_code in (401, 503)
    if resp.status_code == 401:
        assert resp.json()["error"]["code"] == "UNAUTHORIZED"


# ---------------------------------------------------------------------------
# Agent loop with a scripted LLM and the real MCP server
# ---------------------------------------------------------------------------
def test_agent_loop_calls_real_mcp_tool_and_streams_events(new_user, monkeypatch):
    token, _, user_id = new_user(diet="veg", allergens=["peanut"], city="Chennai")
    monkeypatch.setenv("LLM_API_KEY", LLM_KEY)
    fake = FakeLLM(
        [
            {"tool_calls": [{"name": "search_restaurants", "arguments": {"city": "Chennai", "limit": 3}}]},
            {"content": "Here are three open places in Chennai for you."},
        ]
    )
    with SessionLocal() as db:
        events = asyncio.run(
            _collect(
                run_genie_turn(
                    db=db,
                    user_id=user_id,
                    raw_token=token,
                    conversation_id=None,
                    user_text="Show me some South Indian places in Chennai",
                    llm=fake,
                )
            )
        )
    types = [e["type"] for e in events]
    assert types[0] == "start" and types[-1] == "done"
    tool_start = next(e for e in events if e["type"] == "tool_start")
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_start["name"] == "search_restaurants" and tool_start["arguments"] == {"city": "Chennai", "limit": 3}
    assert tool_end["ok"] is True and tool_end["name"] == "search_restaurants"
    assert tool_end["cards"] and tool_end["cards"][0]["type"] == "restaurants"
    returned = tool_end["cards"][0]["data"]["restaurants"]
    assert 1 <= len(returned) <= 3 and all(r["city"] == "Chennai" and r["orderable"] for r in returned)

    text = "".join(e["text"] for e in events if e["type"] == "token")
    assert text == "Here are three open places in Chennai for you."
    done = events[-1]
    assert done["error"] is False
    assert done["trace"] == [{"name": "search_restaurants", "arguments": {"city": "Chennai", "limit": 3}, "ok": True, "summary": done["trace"][0]["summary"], "duration_ms": done["trace"][0]["duration_ms"]}]
    assert done["usage"]["prompt_tokens"] == 20 and done["usage"]["completion_tokens"] == 10
    assert done["usage"]["total_tokens"] == 30 and "estimated_cost_usd" in done["usage"]
    assert done["cards"][0]["type"] == "restaurants"

    # The LLM was given the system prompt, the eight MCP tools, and the tool result.
    first_call, second_call = fake.calls
    assert set(first_call["tools"]) == {
        "search_restaurants", "get_menu", "add_to_cart", "view_cart",
        "preview_order", "place_order", "track_order", "cancel_order",
    }
    system_msg = first_call["messages"][0]
    assert system_msg["role"] == "system"
    assert "UNTRUSTED DATA" in system_msg["content"]
    assert "diet = veg" in system_msg["content"]
    assert "allergens = Peanut" in system_msg["content"]
    assert "city = Chennai" in system_msg["content"]
    tool_msgs = [m for m in second_call["messages"] if m["role"] == "tool"]
    assert len(tool_msgs) == 1
    tool_payload = json.loads(tool_msgs[0]["content"])
    assert tool_payload["ok"] is True and tool_payload["returned"] == len(returned)
    assert tool_payload["restaurants"][0]["id"] == returned[0]["id"]

    # The turn and its cards/trace were persisted.
    with SessionLocal() as db:
        rows = db.execute(select(ChatMessage).order_by(ChatMessage.id)).scalars().all()
        ours = [r for r in rows if r.turn_id == done["turn_id"]]
        assert [r.role for r in ours] == ["user", "assistant", "tool", "assistant"]
        final = ours[-1]
        assert final.is_final and final.content == text
        assert final.cards[0]["type"] == "restaurants"
        assert final.trace[0]["name"] == "search_restaurants"
        assert final.usage["total_tokens"] == 30


def test_agent_blocks_place_order_in_same_turn_as_preview(base_url, new_user, monkeypatch):
    token, _, user_id = new_user()
    _add_via_rest(base_url, token)
    monkeypatch.setenv("LLM_API_KEY", LLM_KEY)
    # Even with an affirmative user message, a confirmation created in this turn cannot be used.
    fake = FakeLLM([{"tool_calls": [{"name": "preview_order", "arguments": {}}]}, {"place_last_preview": True}, {"content": "Please confirm the preview."}])
    with SessionLocal() as db:
        events = asyncio.run(
            _collect(run_genie_turn(db=db, user_id=user_id, raw_token=token, conversation_id=None, user_text="Yes, place my order", llm=fake))
        )
    done = events[-1]
    assert done["type"] == "done"
    trace = {t["name"]: t for t in done["trace"]}
    assert trace["preview_order"]["ok"] is True
    assert trace["place_order"]["ok"] is False
    assert "CONFIRMATION_REQUIRED_AFTER_PREVIEW" in trace["place_order"]["summary"]
    assert "order_confirmed" not in [c["type"] for c in done["cards"]]
    assert _orders_for_user(user_id) == 0


def test_agent_blocks_place_order_without_explicit_user_confirmation(base_url, new_user, monkeypatch):
    token, _, user_id = new_user()
    _add_via_rest(base_url, token)
    monkeypatch.setenv("LLM_API_KEY", LLM_KEY)
    # First turn: preview only.
    first = FakeLLM([{"tool_calls": [{"name": "preview_order", "arguments": {}}]}, {"content": "Total is ₹389.15. Shall I place it?"}])
    with SessionLocal() as db:
        events = asyncio.run(
            _collect(run_genie_turn(db=db, user_id=user_id, raw_token=token, conversation_id=None, user_text="Get me a masala dosa", llm=first))
        )
    conv_id = events[-1]["conversation_id"]
    assert _orders_for_user(user_id) == 0

    # Second turn: the user says something that is not a confirmation; the LLM tries to place anyway.
    second = FakeLLM([{"place_last_preview": True}, {"content": "I need your confirmation first."}])
    with SessionLocal() as db:
        events2 = asyncio.run(
            _collect(
                run_genie_turn(
                    db=db, user_id=user_id, raw_token=token, conversation_id=conv_id,
                    user_text="hmm, what do you think?", llm=second,
                )
            )
        )
    done2 = events2[-1]
    place_trace = next(t for t in done2["trace"] if t["name"] == "place_order")
    assert place_trace["ok"] is False and "EXPLICIT_CONFIRMATION_REQUIRED" in place_trace["summary"]
    assert _orders_for_user(user_id) == 0

    # Third turn: explicit confirmation now succeeds through the real MCP server.
    third = FakeLLM([{"place_last_preview": True}, {"content": "Your order is placed."}])
    with SessionLocal() as db:
        events3 = asyncio.run(
            _collect(
                run_genie_turn(
                    db=db, user_id=user_id, raw_token=token, conversation_id=conv_id,
                    user_text="Yes, please confirm the order.", llm=third,
                )
            )
        )
    done3 = events3[-1]
    assert done3["trace"][0]["name"] == "place_order" and done3["trace"][0]["ok"] is True
    assert [c["type"] for c in done3["cards"]] == ["order_confirmed"]
    assert done3["cards"][0]["data"]["status"] == "placed"
    assert _orders_for_user(user_id) == 1


def test_agent_reports_llm_errors_as_events_and_saves_message(new_user, monkeypatch):
    token, _, user_id = new_user()
    monkeypatch.setenv("LLM_API_KEY", LLM_KEY)
    fake = FakeLLM([{"raise": "provider down"}])
    with SessionLocal() as db:
        events = asyncio.run(
            _collect(run_genie_turn(db=db, user_id=user_id, raw_token=token, conversation_id=None, user_text="Hello", llm=fake))
        )
    err = next(e for e in events if e["type"] == "error")
    assert err["code"] == "LLM_ERROR" and "RuntimeError" in err["message"]
    done = events[-1]
    assert done["error"] is True
    with SessionLocal() as db:
        final = db.execute(select(ChatMessage).where(ChatMessage.turn_id == done["turn_id"], ChatMessage.is_final.is_(True))).scalar_one()
        assert "RuntimeError" in final.content


# ---------------------------------------------------------------------------
# HTTP SSE endpoint with the LLM client patched (real MCP, real DB, real SSE)
# ---------------------------------------------------------------------------
def _parse_sse(text: str) -> list[dict[str, Any]]:
    events = []
    for line in text.splitlines():
        if line.startswith("data: "):
            events.append(json.loads(line[len("data: "):]))
    return events


def test_chat_endpoint_streams_sse_and_persists_conversation(http, base_url, new_user, monkeypatch):
    import app.agent.genie as genie_mod

    token, _, _ = new_user(diet="veg", allergens=[], city="Bengaluru")
    _add_via_rest(base_url, token)
    monkeypatch.setenv("LLM_API_KEY", LLM_KEY)
    fake = FakeLLM(
        [
            {"tool_calls": [{"name": "view_cart", "arguments": {}}]},
            {"content": "Your cart has 1 item: Mysore Masala Dosa."},
        ]
    )
    monkeypatch.setattr(genie_mod, "OpenAICompatLLM", lambda config: fake)
    h = auth_headers(token)

    status = http.get("/api/chat/status").json()
    assert status["configured"] is True

    with http.stream("POST", "/api/chat", headers=h, json={"message": "What is in my cart?", "stream": True}) as resp:
        assert resp.status_code == 200
        assert resp.headers["content-type"].startswith("text/event-stream")
        body = "".join(resp.iter_text())
    events = _parse_sse(body)
    types = [e["type"] for e in events]
    assert types[0] == "start" and "tool_start" in types and "tool_end" in types and types[-1] == "done"
    tool_end = next(e for e in events if e["type"] == "tool_end")
    assert tool_end["ok"] is True and tool_end["cards"][0]["type"] == "cart"
    assert tool_end["cards"][0]["data"]["total"] == 389.15
    done = events[-1]
    assert done["error"] is False and done["conversation_id"]
    assert "".join(e["text"] for e in events if e["type"] == "token") == "Your cart has 1 item: Mysore Masala Dosa."

    convs = http.get("/api/chat/conversations", headers=h).json()["conversations"]
    assert len(convs) == 1 and convs[0]["id"] == done["conversation_id"]
    conv = http.get(f"/api/chat/conversations/{done['conversation_id']}", headers=h).json()
    assert [m["role"] for m in conv["messages"]] == ["user", "assistant"]
    assert conv["messages"][1]["cards"][0]["type"] == "cart"
    assert conv["messages"][1]["trace"][0]["name"] == "view_cart"

    # Non-streaming mode with the same conversation.
    monkeypatch.setattr(genie_mod, "OpenAICompatLLM", lambda config: FakeLLM([{"content": "You are welcome!"}]))
    resp = http.post(
        "/api/chat", headers=h, json={"message": "Thanks", "conversation_id": done["conversation_id"], "stream": False}
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["result"]["type"] == "done"
    assert "".join(e.get("text", "") for e in body["events"] if e["type"] == "token") == "You are welcome!"

    # Another user cannot read or delete this conversation.
    other_token, _, _ = new_user()
    assert http.get(f"/api/chat/conversations/{done['conversation_id']}", headers=auth_headers(other_token)).status_code == 404
    assert http.delete(f"/api/chat/conversations/{done['conversation_id']}", headers=auth_headers(other_token)).status_code == 404
    assert http.get("/api/chat/conversations", headers=auth_headers(other_token)).json()["conversations"] == []
    deleted = http.delete(f"/api/chat/conversations/{done['conversation_id']}", headers=h)
    assert deleted.status_code == 200 and deleted.json()["deleted"] == done["conversation_id"]
    assert http.get("/api/chat/conversations", headers=h).json()["conversations"] == []
