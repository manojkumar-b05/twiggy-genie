"""Twiggy Genie agent: an LLM tool-calling loop over the authenticated remote MCP server.

Flow for one user turn:
  user message -> (MCP client connects to /mcp with the user's bearer token)
  -> LLM streams a response; when it asks for tools, the agent calls the MCP tool
  -> tool result is shown to the LLM and the loop continues (bounded rounds)
  -> final assistant text, tool trace and UI cards are saved and streamed to the browser.

Agent-level guardrails (in addition to the server-side rules):
  * place_order is refused if the user's latest message is not an explicit confirmation.
  * place_order is refused for a confirmation created in the same turn, so the agent must
    always show the preview and wait for the user.
"""

from __future__ import annotations

import json
import logging
import re
import time
import uuid
from datetime import datetime, timezone
from typing import Any, AsyncIterator

from mcp import Client
from mcp.client.oauth import BearerAuth
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import settings
from ..errors import CommerceError
from ..mcp_server.server import EXPECTED_TOOL_NAMES
from ..models import ChatMessage, Conversation, utcnow
from ..services import auth_service
from ..serializers import profile_dict
from .llm import OpenAICompatLLM, StreamResult, friendly_llm_error, resolve_llm_config
from .prompts import build_system_prompt

logger = logging.getLogger("twiggy.genie")

ALLOWED_TOOLS = set(EXPECTED_TOOL_NAMES)
MAX_HISTORY_MESSAGES = 60
PREVIEW_ID_KEYS = ("confirmation_id",)


# ---------------------------------------------------------------------------
# Explicit-confirmation detection (agent-level guardrail)
# ---------------------------------------------------------------------------
_CONFIRM_RE = re.compile(
    r"\b(yes|yep|yeah|yup|confirm|confirmed|confirming|sure|okay|ok|proceed|go ahead|do it|"
    r"place it|place the order|book it|haan|haan ji|theek hai)\b",
    re.IGNORECASE,
)
_NEGATIVE_RE = re.compile(
    r"\b(no|nope|not|never|don'?t|do not|wait|stop|cancel|change|remove|instead|but|hold on)\b",
    re.IGNORECASE,
)


def looks_like_confirmation(text: str) -> bool:
    """True only for a short, clearly affirmative message without negation."""
    clean = (text or "").strip()
    if not clean:
        return False
    if _NEGATIVE_RE.search(clean):
        return False
    return bool(_CONFIRM_RE.search(clean))


# ---------------------------------------------------------------------------
# Tool result helpers
# ---------------------------------------------------------------------------
def _extract_text(content: Any) -> str:
    parts: list[str] = []
    for block in content or []:
        text = getattr(block, "text", None)
        if text:
            parts.append(text)
    return "\n".join(parts)


async def call_mcp_tool(client: Any, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    """Call an MCP tool and normalise the reply into a plain dict with an `ok` flag."""
    raw = await client.call_tool(name, arguments)
    is_error = bool(getattr(raw, "is_error", False))
    structured = getattr(raw, "structured_content", None)
    if isinstance(structured, dict):
        data: dict[str, Any] = dict(structured)
    else:
        text = _extract_text(getattr(raw, "content", None))
        parsed: Any = None
        if text:
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
        if isinstance(parsed, dict):
            data = parsed
        else:
            data = {"ok": not is_error, "text": text}
    if is_error:
        message = data.get("text") or "The tool call failed."
        code = "TOOL_ERROR"
        if isinstance(message, str) and message.startswith("UNAUTHORIZED"):
            code = "UNAUTHORIZED"
        return {"ok": False, "error": {"code": code, "message": str(message)[:800]}}
    if "ok" not in data:
        data["ok"] = True
    return data


def _error_payload(code: str, message: str, **details: Any) -> dict[str, Any]:
    return {"ok": False, "error": {"code": code, "message": message, "details": details}}


def cards_from_tool(name: str, data: dict[str, Any]) -> list[dict[str, Any]]:
    """Build UI cards from real tool data (never from LLM prose)."""
    if not data.get("ok"):
        return []
    if name == "search_restaurants":
        restaurants = data.get("restaurants") or []
        if not restaurants:
            return []
        return [
            {
                "type": "restaurants",
                "data": {
                    "restaurants": restaurants,
                    "total_matched": data.get("total_matched"),
                    "hidden_closed_count": data.get("hidden_closed_count"),
                    "applied_filters": data.get("applied_filters"),
                },
            }
        ]
    if name == "get_menu":
        dishes = data.get("dishes") or []
        compatible = [d for d in dishes if d.get("compatible")]
        restaurant = data.get("restaurant") or {}
        return [
            {
                "type": "menu",
                "data": {
                    "restaurant": restaurant,
                    "dishes": compatible[:6],
                    "shown_compatible": min(6, len(compatible)),
                    "compatible_count": data.get("compatible_count", len(compatible)),
                    "total_dishes": data.get("total_dishes", len(dishes)),
                },
            }
        ]
    if name in ("add_to_cart", "view_cart"):
        cart = data.get("cart")
        if isinstance(cart, dict):
            return [{"type": "cart", "data": cart}]
        return []
    if name == "preview_order":
        return [{"type": "preview", "data": data}]
    if name == "place_order":
        order = data.get("order")
        return [{"type": "order_confirmed", "data": order}] if isinstance(order, dict) else []
    if name == "track_order":
        order = data.get("order")
        return [{"type": "tracking", "data": order}] if isinstance(order, dict) else []
    if name == "cancel_order":
        order = data.get("order")
        return [{"type": "order_status", "data": order}] if isinstance(order, dict) else []
    return []


def _rupee(value: Any) -> str:
    try:
        return f"₹{float(value):.2f}"
    except (TypeError, ValueError):
        return "₹?"


def summarize_tool_result(name: str, data: dict[str, Any]) -> str:
    """One-line summary for the tool activity trace."""
    if not data.get("ok"):
        err = data.get("error") or {}
        code = err.get("code", "ERROR")
        message = str(err.get("message", "failed"))
        if len(message) > 180:
            message = message[:180] + "..."
        return f"{code}: {message}"
    if name == "search_restaurants":
        n = data.get("returned", len(data.get("restaurants") or []))
        total = data.get("total_matched", n)
        return f"Found {n} of {total} matching open restaurants."
    if name == "get_menu":
        rest = data.get("restaurant") or {}
        return (
            f"{rest.get('name', 'Restaurant')} ({rest.get('id', '?')}): "
            f"{data.get('compatible_count', 0)} of {data.get('total_dishes', 0)} dishes compatible."
        )
    if name == "add_to_cart":
        cart = data.get("cart") or {}
        added = data.get("added") or []
        names = ", ".join(f"{a.get('quantity_added', 1)} × {a.get('name', a.get('dish_id'))}" for a in added)
        return f"Added {names or 'items'}. Cart total {_rupee(cart.get('total', 0))}."
    if name == "view_cart":
        cart = data.get("cart") or {}
        if cart.get("empty"):
            return "Cart is empty."
        return (
            f"Cart: {cart.get('item_count', 0)} item(s) from {(cart.get('restaurant') or {}).get('name', '?')}, "
            f"total {_rupee(cart.get('total', 0))}."
        )
    if name == "preview_order":
        return (
            f"Preview ready: total {_rupee(data.get('total', 0))}, ETA {data.get('eta_minutes', '?')} min, "
            f"confirmation valid {data.get('expires_in_seconds', '?')}s"
            + (", extra confirmation required." if data.get("requires_extra_confirmation") else ".")
        )
    if name == "place_order":
        order = data.get("order") or {}
        return (
            f"Order {order.get('id', '?')} placed. Total {_rupee(order.get('total', 0))}, "
            f"ETA {order.get('eta_minutes', '?')} min."
        )
    if name == "track_order":
        order = data.get("order") or {}
        return (
            f"Order {order.get('id', '?')} status: {order.get('status_label', order.get('status', '?'))} "
            f"({order.get('progress_percent', 0)}%)."
        )
    if name == "cancel_order":
        order = data.get("order") or {}
        return f"Order {order.get('id', '?')} cancelled."
    return "Done."


# ---------------------------------------------------------------------------
# Conversation storage helpers
# ---------------------------------------------------------------------------
def _row_to_llm_message(row: ChatMessage) -> dict[str, Any] | None:
    if row.role == "user":
        return {"role": "user", "content": row.content or ""}
    if row.role == "assistant":
        if row.tool_calls:
            return {
                "role": "assistant",
                "content": row.content or None,
                "tool_calls": [
                    {
                        "id": c.get("id", ""),
                        "type": "function",
                        "function": {"name": c.get("name", ""), "arguments": c.get("arguments", "{}")},
                    }
                    for c in row.tool_calls
                ],
            }
        if row.is_final and row.content:
            return {"role": "assistant", "content": row.content}
        return None
    if row.role == "tool":
        return {"role": "tool", "tool_call_id": row.tool_call_id or "", "content": row.content or ""}
    return None


def load_llm_history(db: Session, conversation_id: str) -> list[dict[str, Any]]:
    rows = (
        db.execute(
            select(ChatMessage).where(ChatMessage.conversation_id == conversation_id).order_by(ChatMessage.id)
        )
        .scalars()
        .all()
    )
    messages: list[dict[str, Any]] = []
    for row in rows:
        msg = _row_to_llm_message(row)
        if msg is not None:
            messages.append(msg)
    if len(messages) > MAX_HISTORY_MESSAGES:
        messages = messages[-MAX_HISTORY_MESSAGES:]
        while messages and messages[0]["role"] != "user":
            messages.pop(0)
    return messages


def _usage_cost(usage: dict[str, int]) -> float:
    prompt = int(usage.get("prompt_tokens", 0))
    completion = int(usage.get("completion_tokens", 0))
    cost = prompt * settings.llm_input_cost_per_1m / 1_000_000 + completion * settings.llm_output_cost_per_1m / 1_000_000
    return round(cost, 6)


def _convert_mcp_tools(tools: list[Any]) -> list[dict[str, Any]]:
    converted: list[dict[str, Any]] = []
    for tool in tools:
        schema = getattr(tool, "input_schema", None) or getattr(tool, "inputSchema", None) or {
            "type": "object",
            "properties": {},
        }
        converted.append(
            {
                "type": "function",
                "function": {
                    "name": tool.name,
                    "description": tool.description or "",
                    "parameters": schema,
                },
            }
        )
    return converted


# ---------------------------------------------------------------------------
# Genie turn
# ---------------------------------------------------------------------------
async def run_genie_turn(
    *,
    db: Session,
    user_id: str,
    raw_token: str,
    conversation_id: str | None,
    user_text: str,
    llm: Any | None = None,
) -> AsyncIterator[dict[str, Any]]:
    """Run one user turn and yield stream events (start/token/tool_start/tool_end/done/error)."""
    config = resolve_llm_config()
    if not config.configured:
        raise CommerceError(
            "AI_NOT_CONFIGURED", config.message, status_code=503, details=config.public_dict()
        )
    if llm is None:
        llm = OpenAICompatLLM(config)

    user = auth_service.load_user_with_profile(db, user_id)
    if user is None or user.preferences is None:
        raise CommerceError("UNAUTHORIZED", "User not found.", status_code=401)

    if conversation_id:
        conv = db.get(Conversation, conversation_id)
        if conv is None or conv.user_id != user_id:
            raise CommerceError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    else:
        conv = Conversation(user_id=user_id, title=(user_text.strip()[:70] or "New chat"))
        db.add(conv)
        db.flush()

    turn_id = str(uuid.uuid4())
    now = utcnow()
    db.add(
        ChatMessage(
            conversation_id=conv.id,
            role="user",
            content=user_text,
            turn_id=turn_id,
            created_at=now,
        )
    )
    conv.updated_at = now
    db.commit()

    yield {"type": "start", "conversation_id": conv.id, "turn_id": turn_id}

    profile = profile_dict(user.preferences, user_id=user.id)
    system_prompt = build_system_prompt(profile, datetime.now(timezone.utc))
    history = load_llm_history(db, conv.id)
    # End the read transaction before doing network I/O. On SQLite every transaction takes
    # the write lock (BEGIN IMMEDIATE), so holding one open across MCP calls would block the
    # MCP server's own database access for the same user.
    db.commit()
    messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}] + history

    explicit_confirmation = looks_like_confirmation(user_text)
    previewed_this_turn: set[str] = set()
    trace: list[dict[str, Any]] = []
    cards: list[dict[str, Any]] = []
    usage_totals = {"prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
    final_text = ""
    error_occurred = False

    try:
        async with Client(settings.mcp_url, auth=BearerAuth(raw_token), read_timeout_seconds=30) as mcp_client:
            mcp_tools = (await mcp_client.list_tools()).tools
            openai_tools = _convert_mcp_tools(mcp_tools)
            available = {t["function"]["name"] for t in openai_tools}

            for _round in range(max(1, settings.llm_max_tool_rounds)):
                result = StreamResult()
                async for event in llm.astream(messages, openai_tools, result):
                    if event.get("type") == "token" and event.get("text"):
                        yield {"type": "token", "text": event["text"]}
                for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                    usage_totals[key] += int(result.usage.get(key, 0))

                if result.content:
                    final_text += result.content
                if not result.tool_calls:
                    break

                # Record the assistant's tool-call message for the LLM and the database.
                messages.append(
                    {
                        "role": "assistant",
                        "content": None,
                        "tool_calls": [
                            {
                                "id": c["id"],
                                "type": "function",
                                "function": {"name": c["name"], "arguments": c["arguments"]},
                            }
                            for c in result.tool_calls
                        ],
                    }
                )
                db.add(
                    ChatMessage(
                        conversation_id=conv.id,
                        role="assistant",
                        content=None,
                        tool_calls=[dict(c) for c in result.tool_calls],
                        turn_id=turn_id,
                        is_final=False,
                        created_at=utcnow(),
                    )
                )

                for call in result.tool_calls:
                    call_id = call["id"]
                    name = call["name"]
                    raw_args = call.get("arguments") or "{}"
                    args: dict[str, Any] = {}
                    args_ok = True
                    try:
                        parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else raw_args
                        if isinstance(parsed_args, dict):
                            args = parsed_args
                        else:
                            args_ok = False
                    except Exception:
                        args_ok = False

                    yield {"type": "tool_start", "id": call_id, "name": name, "arguments": args}
                    started = time.perf_counter()

                    if name not in ALLOWED_TOOLS or name not in available:
                        data = _error_payload("UNKNOWN_TOOL", f"Tool '{name}' is not available on this server.")
                    elif not args_ok:
                        data = _error_payload("INVALID_ARGUMENTS", "The tool arguments were not valid JSON.")
                    elif name == "place_order":
                        cid = args.get("confirmation_id")
                        if not explicit_confirmation:
                            data = _error_payload(
                                "EXPLICIT_CONFIRMATION_REQUIRED",
                                "The user has not explicitly confirmed an order in their latest message. Show the "
                                "preview summary and ask the user to confirm. Do not call place_order yet.",
                            )
                        elif isinstance(cid, str) and cid in previewed_this_turn:
                            data = _error_payload(
                                "CONFIRMATION_REQUIRED_AFTER_PREVIEW",
                                "This confirmation was created in the current turn. Show the preview summary and "
                                "wait for the user's explicit confirmation in their next message.",
                            )
                        else:
                            try:
                                data = await call_mcp_tool(mcp_client, name, args)
                            except Exception as exc:
                                data = _error_payload("MCP_ERROR", f"Tool call failed: {type(exc).__name__}")
                    else:
                        try:
                            data = await call_mcp_tool(mcp_client, name, args)
                        except Exception as exc:
                            data = _error_payload("MCP_ERROR", f"Tool call failed: {type(exc).__name__}")

                    # Remember confirmation ids created in this turn so they cannot be used immediately.
                    if name == "preview_order" and data.get("ok"):
                        for key in PREVIEW_ID_KEYS:
                            if isinstance(data.get(key), str):
                                previewed_this_turn.add(data[key])

                    ok = bool(data.get("ok"))
                    duration_ms = int(round((time.perf_counter() - started) * 1000))
                    tool_cards = cards_from_tool(name, data)
                    summary = summarize_tool_result(name, data)
                    trace.append(
                        {
                            "name": name,
                            "arguments": args,
                            "ok": ok,
                            "summary": summary,
                            "duration_ms": duration_ms,
                        }
                    )
                    if ok:
                        cards.extend(tool_cards)
                    yield {
                        "type": "tool_end",
                        "id": call_id,
                        "name": name,
                        "ok": ok,
                        "summary": summary,
                        "duration_ms": duration_ms,
                        "cards": tool_cards,
                    }

                    tool_content = json.dumps(data, ensure_ascii=False, default=str)
                    if len(tool_content) > settings.max_tool_result_chars:
                        tool_content = tool_content[: settings.max_tool_result_chars] + " ...[truncated]"
                    messages.append({"role": "tool", "tool_call_id": call_id, "content": tool_content})
                    db.add(
                        ChatMessage(
                            conversation_id=conv.id,
                            role="tool",
                            content=tool_content,
                            tool_call_id=call_id,
                            name=name,
                            turn_id=turn_id,
                            created_at=utcnow(),
                        )
                    )
                db.commit()
            else:
                fallback = (
                    "I could not finish that request within the allowed number of steps. "
                    "Please ask again with a more specific request."
                )
                yield {"type": "token", "text": ("\n\n" if final_text else "") + fallback}
                final_text = (final_text + "\n\n" + fallback) if final_text.strip() else fallback
    except CommerceError:
        raise
    except Exception as exc:
        # The MCP client runs in an anyio task group, so errors raised inside the loop
        # arrive wrapped in an ExceptionGroup. Unwrap to report the real cause.
        root: BaseException = exc
        while isinstance(root, BaseExceptionGroup) and root.exceptions:
            root = root.exceptions[0]
        logger.exception("Genie agent turn failed")
        error_occurred = True
        error_text = friendly_llm_error(root, config)  # type: ignore[arg-type]
        yield {"type": "error", "code": "LLM_ERROR", "message": error_text}
        final_text = (final_text.strip() + "\n\n" + error_text) if final_text.strip() else error_text

    if not final_text.strip():
        final_text = "I could not produce a reply. Please try again."
        yield {"type": "token", "text": final_text}

    usage_totals["estimated_cost_usd"] = _usage_cost(usage_totals)
    final_row = ChatMessage(
        conversation_id=conv.id,
        role="assistant",
        content=final_text.strip(),
        turn_id=turn_id,
        is_final=True,
        trace=trace,
        cards=cards,
        usage=usage_totals,
        created_at=utcnow(),
    )
    conv.updated_at = utcnow()
    db.add(final_row)
    db.commit()
    yield {
        "type": "done",
        "conversation_id": conv.id,
        "turn_id": turn_id,
        "message_id": final_row.id,
        "trace": trace,
        "cards": cards,
        "usage": usage_totals,
        "error": error_occurred,
    }
