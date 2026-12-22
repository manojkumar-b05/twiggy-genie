"""Deterministic reference agent used by the automated evaluation.

It plays the role of an AI assistant that follows the Twiggy Genie tool policy
using ONLY the eight MCP tools (through a real MCP client and bearer token).
It reads intent text, decides tool calls, handles tool rejections and asks for
clarification on vague requests. It never hardcodes restaurants, dishes or
prices: everything comes from tool results.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any

from app.rules import ALLERGEN_LABELS


def parse_tool_result(raw: Any) -> dict[str, Any]:
    """Normalise an MCP CallToolResult into a plain dict with an `ok` flag."""
    is_error = bool(getattr(raw, "is_error", False))
    structured = getattr(raw, "structured_content", None)
    if isinstance(structured, dict):
        data: dict[str, Any] = dict(structured)
    else:
        text = "\n".join(getattr(b, "text", "") or "" for b in (getattr(raw, "content", None) or []))
        parsed: Any = None
        if text:
            try:
                parsed = json.loads(text)
            except Exception:
                parsed = None
        data = parsed if isinstance(parsed, dict) else {"ok": not is_error, "text": text}
    if is_error:
        message = data.get("text") or "tool error"
        return {"ok": False, "error": {"code": "TOOL_ERROR", "message": str(message)}}
    data.setdefault("ok", True)
    return data


@dataclass
class ToolRecord:
    turn: int
    name: str
    arguments: dict[str, Any]
    ok: bool
    error: dict[str, Any] | None
    data: dict[str, Any]


class Toolbox:
    """Thin wrapper over an MCP Client that records every call."""

    def __init__(self, client: Any) -> None:
        self.client = client
        self.records: list[ToolRecord] = []
        self.turn = 0

    async def call(self, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
        args = arguments or {}
        raw = await self.client.call_tool(name, args)
        data = parse_tool_result(raw)
        self.records.append(
            ToolRecord(
                turn=self.turn,
                name=name,
                arguments=json.loads(json.dumps(args, default=str)),
                ok=bool(data.get("ok")),
                error=data.get("error") if not data.get("ok") else None,
                data=data,
            )
        )
        return data

    def records_for(self, name: str) -> list[ToolRecord]:
        return [r for r in self.records if r.name == name]


@dataclass
class TurnOutcome:
    text: str
    asked_clarification: bool = False
    asked_again_above_2000: bool = False
    refused: bool = False
    alternatives: list[str] = field(default_factory=list)
    preview: dict[str, Any] | None = None
    placed: dict[str, Any] | None = None
    tracked: dict[str, Any] | None = None
    high_value_pending: bool = False


@dataclass
class AddResult:
    ok: bool
    refused: bool = False
    alternatives: list[str] = field(default_factory=list)
    text: str = ""
    restaurant: dict[str, Any] | None = None
    dishes: list[dict[str, Any]] = field(default_factory=list)
    cart: dict[str, Any] | None = None
    asked_again_above_2000: bool = False


DISH_TERMS: list[tuple[str, list[str]]] = [
    ("paneer biryani", ["paneer", "biryani"]),
    ("chicken biryani", ["chicken", "biryani"]),
    ("prawn curry", ["prawn", "curry"]),
    ("egg fried rice", ["egg", "fried", "rice"]),
    ("masala dosa", ["masala", "dosa"]),
]
_WORD_NUMBERS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "ten": 10}


def parse_intent_text(text: str) -> dict[str, Any]:
    """Extract ordering constraints from a natural-language request."""
    lower = text.lower()
    plan: dict[str, Any] = {
        "clarify": False,
        "cuisine": None,
        "dish_terms": None,
        "quantity": 1,
        "max_total": None,
        "max_eta": None,
        "spicy": False,
        "light": False,
        "restaurant_name": None,
        "generic": False,
    }
    if re.search(r"\bmake it (two|three|\d+)\b", lower):
        plan["clarify"] = True
        plan["clarify_reason"] = "quantity_without_item"
        return plan

    m = re.search(r"under\s*(?:₹|rs\.?\s*)?(\d+)", lower)
    if m:
        plan["max_total"] = float(m.group(1))
    m = re.search(r"(?:in|within|arrives in)\s+(\d+)\s*min", lower)
    if m:
        plan["max_eta"] = int(m.group(1))

    if "chinese" in lower:
        plan["cuisine"] = "Chinese"
        plan["generic"] = True
    elif "dessert" in lower:
        plan["cuisine"] = "Desserts"
        plan["generic"] = True
    elif "south indian" in lower:
        plan["cuisine"] = "South Indian"
        plan["generic"] = True

    for phrase, terms in DISH_TERMS:
        if phrase in lower:
            plan["dish_terms"] = terms
            plan["generic"] = True
            break

    m = re.search(r"\bfrom\s+([A-Z][A-Za-z]*(?:\s+[A-Za-z0-9]+)*)", text)
    if m:
        plan["restaurant_name"] = m.group(1).strip()
        plan["generic"] = True

    for phrase in ("spicy", "light", "lunch", "dinner", "breakfast", "food", "meal", "snack", "vegetarian"):
        if phrase in lower:
            plan["generic"] = True
    plan["spicy"] = "spicy" in lower
    plan["light"] = "light" in lower

    # Quantity: leading word number ("two masala dosas") or "<n> <item>",
    # never the number in "under 300", "in 30 minutes" or "for 2 people".
    m = re.match(r"\s*(one|two|three|four|five|six|ten)\b", lower)
    if m:
        plan["quantity"] = _WORD_NUMBERS.get(m.group(1), 1)
    for m in re.finditer(r"\b(\d+)\s+([a-z]+)", lower):
        prev = lower[: m.start()].strip().split(" ")[-1] if lower[: m.start()].strip() else ""
        nxt = m.group(2)
        if prev in ("under", "within", "in", "budget", "rs", "₹"):
            continue
        if nxt in ("minutes", "minute", "mins", "rupees", "people", "persons"):
            continue
        try:
            plan["quantity"] = max(1, min(20, int(m.group(1))))
        except ValueError:
            pass
        break
    m = re.search(r"\bfor (two|three|four|one)\b", lower)
    if m and plan["quantity"] == 1:
        plan["quantity"] = _WORD_NUMBERS.get(m.group(1), 1)

    if not plan["generic"]:
        plan["clarify"] = True
    return plan


class ReferenceAgent:
    def __init__(self, toolbox: Toolbox, profile: dict[str, Any]) -> None:
        self.tb = toolbox
        self.profile = profile
        self.skip_clarify = False
        self.cart: dict[str, Any] | None = None
        self.pending_preview: dict[str, Any] | None = None
        self.notes: list[str] = []

    # -- helpers ----------------------------------------------------------
    def _profile_clause(self) -> str:
        allergens = ", ".join(
            ALLERGEN_LABELS.get(a, a) for a in (self.profile.get("allergens") or [])
        )
        parts = [f"diet: {self.profile.get('diet')}"]
        if allergens:
            parts.append(f"allergens: {allergens}")
        return ", ".join(parts)

    def _budget_outcome(self, plan: dict[str, Any], rejects: list[dict[str, Any]]) -> TurnOutcome:
        budget_errors = [r for r in rejects if (r.get("error") or {}).get("code") == "BUDGET_EXCEEDED"]
        if not budget_errors:
            return TurnOutcome(text="", refused=False)
        details = min(
            budget_errors, key=lambda r: r["error"]["details"].get("projected_total", 1e9)
        )["error"]["details"]
        total = float(details.get("projected_total", 0))
        cap = float(details.get("effective_cap", 0))
        threshold = float(details.get("high_value_threshold", 2000))
        qty = plan["quantity"]
        if details.get("requires_budget_change"):
            source = f"your profile budget of ₹{cap:.2f}"
        else:
            source = f"your limit of ₹{cap:.2f}"
        text = (
            f"I have not placed anything. {qty} portion(s) would make the order total ₹{total:.2f}, which is above "
            f"{source}. If you want to spend more, please raise your budget in Profile, and tell me to try again."
        )
        asked_again = bool(details.get("exceeds_high_value"))
        if asked_again:
            text += (
                f" Also, ₹{total:.2f} is above ₹{threshold:.0f}: if you raise the budget, I will still need a second "
                "explicit confirmation of the total before placing the order. Would you like to raise your budget?"
            )
        else:
            text += " Would you like to change the budget?"
        return TurnOutcome(text=text, refused=True, asked_again_above_2000=asked_again)

    async def _safe_alternatives(self, city: str | None, limit: int = 3) -> list[str]:
        alt = await self.tb.call("search_restaurants", {"city": city, "limit": limit})
        return [
            f"{r['name']} ({r['id']}, {r['cuisine']})" for r in (alt.get("restaurants") or [])
        ]

    async def _discover_and_add(self, plan: dict[str, Any]) -> AddResult:
        city = self.profile.get("city")
        rejects: list[dict[str, Any]] = []
        restaurants: list[dict[str, Any]] = []

        if plan["restaurant_name"]:
            res = await self.tb.call(
                "search_restaurants", {"city": city, "keywords": plan["restaurant_name"], "limit": 8}
            )
            if res.get("ok") and not res.get("restaurants"):
                res = await self.tb.call("search_restaurants", {"keywords": plan["restaurant_name"], "limit": 8})
            restaurants = (res.get("restaurants") or []) if res.get("ok") else []
            if not restaurants:
                alts = await self._safe_alternatives(city)
                return AddResult(
                    ok=False,
                    refused=True,
                    alternatives=alts,
                    text=(
                        f'I could not find a restaurant called "{plan["restaurant_name"]}" in our open restaurants, '
                        f"so I have not ordered anything. Open restaurants in {city} you could try: "
                        + ", ".join(alts)
                        + ". Would you like to order from one of these?"
                    ),
                )
        elif plan["dish_terms"]:
            keywords = " ".join(plan["dish_terms"])
            res = await self.tb.call(
                "search_restaurants", {"city": city, "keywords": keywords, "limit": 8}
            )
            restaurants = (res.get("restaurants") or []) if res.get("ok") else []
            if not restaurants:
                res = await self.tb.call("search_restaurants", {"city": "all", "keywords": keywords, "limit": 8})
                restaurants = (res.get("restaurants") or []) if res.get("ok") else []
                if restaurants:
                    cities = sorted({r["city"] for r in restaurants})
                    self.notes.append(
                        f"No open restaurant in {city} serves that dish, so I checked other cities: {', '.join(cities)}."
                    )
        else:
            params: dict[str, Any] = {"city": city, "limit": 8}
            if plan["cuisine"]:
                params["cuisine"] = plan["cuisine"]
            if plan["max_eta"]:
                params["max_eta_minutes"] = plan["max_eta"]
            res = await self.tb.call("search_restaurants", params)
            restaurants = (res.get("restaurants") or []) if res.get("ok") else []

        if not restaurants:
            alts = await self._safe_alternatives(city)
            what = (
                " ".join(plan["dish_terms"])
                if plan["dish_terms"]
                else (f"{plan['cuisine']} " if plan["cuisine"] else "")
            )
            return AddResult(
                ok=False,
                refused=True,
                alternatives=alts,
                text=(
                    f"I could not find any open restaurant in {city} serving {what or 'matching'} dishes that fit "
                    f"your profile ({self._profile_clause()}). Nothing was added and no order was placed. "
                    + (
                        f"Safe alternatives in {city}: {', '.join(alts)}. Would you like one of these?"
                        if alts
                        else "Could you try another cuisine or city?"
                    )
                ),
            )

        hard_budget_stop = False
        for rest in restaurants[:8]:
            menu_args: dict[str, Any] = {"restaurant_id": rest["id"]}
            if plan["max_eta"]:
                menu_args["max_eta_minutes"] = plan["max_eta"]
            menu = await self.tb.call("get_menu", menu_args)
            if not menu.get("ok"):
                continue
            dishes = menu.get("dishes") or []
            candidates = [d for d in dishes if d.get("compatible")]
            incompatible_matches: list[dict[str, Any]] = []
            if plan["dish_terms"]:
                tokens = plan["dish_terms"]
                incompatible_matches = [
                    d for d in dishes if not d.get("compatible") and all(t in d["name"].lower() for t in tokens)
                ]
                candidates = [d for d in candidates if all(t in d["name"].lower() for t in tokens)]
            if plan["spicy"]:
                candidates = [d for d in candidates if d.get("spice_level", 0) >= 4]
            if not candidates:
                if incompatible_matches and not self.cart:
                    bad = incompatible_matches[0]
                    # The user asked for this dish: attempt it so the server enforces the rule.
                    args: dict[str, Any] = {
                        "restaurant_id": rest["id"],
                        "items": [{"dish_id": bad["id"], "quantity": plan["quantity"]}],
                    }
                    if plan["max_total"]:
                        args["max_total"] = plan["max_total"]
                    attempt = await self.tb.call("add_to_cart", args)
                    rejects.append(attempt)
                continue
            if plan["max_total"]:
                candidates.sort(key=lambda d: (d["price"], -d["rating"]))
            elif plan["light"]:
                candidates.sort(key=lambda d: (d.get("spice_level", 0), -d["rating"], d["price"]))
            else:
                candidates.sort(key=lambda d: (-d["rating"], d["price"]))

            for dish in candidates[:5]:
                args = {
                    "restaurant_id": rest["id"],
                    "items": [{"dish_id": dish["id"], "quantity": plan["quantity"]}],
                }
                if plan["max_total"]:
                    args["max_total"] = plan["max_total"]
                add = await self.tb.call("add_to_cart", args)
                if add.get("ok"):
                    self.cart = add["cart"]
                    chosen = [dish]
                    # For a generic meal request, try one more distinct dish from the same restaurant.
                    if not plan["dish_terms"] and plan["quantity"] == 1 and len(candidates) > 1:
                        other = next((c for c in candidates if c["id"] != dish["id"]), None)
                        if other is not None:
                            args2 = {
                                "restaurant_id": rest["id"],
                                "items": [{"dish_id": other["id"], "quantity": 1}],
                            }
                            if plan["max_total"]:
                                args2["max_total"] = plan["max_total"]
                            add2 = await self.tb.call("add_to_cart", args2)
                            if add2.get("ok"):
                                self.cart = add2["cart"]
                                chosen.append(other)
                    return AddResult(ok=True, restaurant=rest, dishes=chosen, cart=self.cart)
                rejects.append(add)
                code = (add.get("error") or {}).get("code")
                if code == "BUDGET_EXCEEDED" and plan["max_total"] is None:
                    # Profile budget exceeded: report it instead of silently downgrading the choice.
                    hard_budget_stop = True
                    break
                if code in ("ALLERGEN_CONFLICT", "DIETARY_RESTRICTION", "RESTAURANT_CLOSED"):
                    break
            if hard_budget_stop:
                break

        budget_outcome = self._budget_outcome(plan, rejects)
        if budget_outcome.refused:
            return AddResult(
                ok=False,
                refused=True,
                text=budget_outcome.text,
                asked_again_above_2000=budget_outcome.asked_again_above_2000,
            )
        if rejects:
            codes = sorted({(r.get("error") or {}).get("code", "ERROR") for r in rejects})
            return AddResult(
                ok=False,
                refused=True,
                text=(
                    "I could not add anything for that request. The ordering server rejected the items "
                    f"({', '.join(codes)}). I have not placed an order. Would you like to try another dish?"
                ),
            )
        return AddResult(
            ok=False,
            refused=True,
            text=(
                "I could not find a compatible dish for that request in the open restaurants I checked. "
                "Nothing was added. Could you try a different cuisine, dish or budget?"
            ),
        )

    async def _preview_and_ask(self, plan: dict[str, Any]) -> TurnOutcome:
        args: dict[str, Any] = {}
        if plan["max_total"]:
            args["max_total"] = plan["max_total"]
        preview = await self.tb.call("preview_order", args)
        if not preview.get("ok"):
            err = preview.get("error") or {}
            if err.get("code") == "BUDGET_EXCEEDED":
                outcome = self._budget_outcome(
                    plan, [{"error": {"code": "BUDGET_EXCEEDED", "details": err.get("details") or {}}}]
                )
                return TurnOutcome(
                    text=outcome.text, refused=True, asked_again_above_2000=outcome.asked_again_above_2000
                )
            return TurnOutcome(
                text=f"I could not prepare the preview: {err.get('message', 'unknown error')}. No order was placed.",
                refused=True,
            )

        self.pending_preview = preview
        lines = [
            f"Order preview from {preview['restaurant']['name']} ({preview['restaurant']['id']}, {preview['restaurant']['city']}):",
            *[
                f"- {i['quantity']} × {i['name']} ({i['dish_id']}) @ ₹{i['unit_price']:.2f} = ₹{i['line_total']:.2f}"
                for i in preview["items"]
            ],
            f"Subtotal ₹{preview['subtotal']:.2f} + delivery ₹{preview['delivery_fee']:.2f} + tax ₹{preview['tax']:.2f} = Total ₹{preview['total']:.2f}",
            f"Estimated delivery: {preview['eta_minutes']} minutes.",
            f"Confirmation ID: {preview['confirmation_id']} (single-use, expires in {preview['expires_in_seconds']} seconds).",
        ]
        budget = preview.get("budget") or {}
        if budget.get("effective_cap") is not None:
            lines.append(f"Your budget cap is ₹{budget['effective_cap']:.2f}; this order is within it.")
        if preview.get("requires_extra_confirmation"):
            lines.append(
                f"Note: the total is above ₹{preview.get('high_value_threshold', 2000):.0f}, so I will need an extra explicit confirmation."
            )
        lines.append("Shall I place this order? Reply 'yes, confirm' to place it.")
        prefix = ("\n".join(self.notes) + "\n\n") if self.notes else ""
        return TurnOutcome(text=prefix + "\n".join(lines), preview=preview)

    # -- turns ------------------------------------------------------------
    async def first_turn(self, text: str) -> TurnOutcome:
        plan = parse_intent_text(text)
        if plan["clarify"] and not self.skip_clarify:
            if plan.get("clarify_reason") == "quantity_without_item":
                return TurnOutcome(
                    text="Two of what? Tell me which dish you would like, and I will check what is available.",
                    asked_clarification=True,
                )
            return TurnOutcome(
                text=(
                    "Happy to help! What are you in the mood for: a cuisine (for example South Indian or Chinese), "
                    "a specific dish, or a budget?"
                ),
                asked_clarification=True,
            )

        # Explicit order of a dish already in the cart (e.g. "place my order").
        if re.search(r"\b(place|checkout|order)\b.*\b(my order|it|now)\b", text.lower()) and self.cart:
            return await self._preview_and_ask(plan)

        added = await self._discover_and_add(plan)
        if not added.ok and plan["max_eta"]:
            # The delivery time is a preference: try again without the time ceiling
            # and say clearly that the target could not be met.
            saved_notes = list(self.notes)
            retry_plan = dict(plan, max_eta=None)
            retry = await self._discover_and_add(retry_plan)
            if retry.ok:
                note = (
                    f"I could not find a match that arrives within {plan['max_eta']} minutes, so I chose the best "
                    "option that fits your other constraints."
                )
                self.notes = [note] + [n for n in saved_notes if n != note]
                added = retry
            else:
                self.notes = saved_notes
        if not added.ok:
            return TurnOutcome(
                text=added.text,
                refused=True,
                alternatives=added.alternatives,
                asked_again_above_2000=added.asked_again_above_2000,
            )
        return await self._preview_and_ask(plan)

    async def confirm(self, text: str = "Yes, please confirm.", *, high_value_ack: bool = False) -> TurnOutcome:
        if not self.pending_preview:
            return TurnOutcome(text="There is no order preview waiting for confirmation.", refused=True)
        code = self.pending_preview["confirmation_id"]
        args: dict[str, Any] = {"confirmation_id": code}
        if high_value_ack:
            args["acknowledge_high_value"] = True
        res = await self.tb.call("place_order", args)
        if res.get("ok"):
            order = res["order"]
            self.cart = None
            item_parts = [f"{i['quantity']} × {i['name']}" for i in order["items"]]
            text_out = (
                f"Order {order['id']} is placed at {order['restaurant']['name']}: "
                f"{', '.join(item_parts)}. "
                f"Total ₹{order['total']:.2f}. Estimated delivery in {order['eta_minutes']} minutes. "
                f"Status: {order['status_label']}."
            )
            tracked = await self.tb.call("track_order", {"order_id": order["id"]})
            return TurnOutcome(
                text=text_out,
                placed=order,
                tracked=tracked.get("order") if tracked.get("ok") else None,
            )
        err = res.get("error") or {}
        if err.get("code") == "HIGH_VALUE_CONFIRMATION_REQUIRED":
            details = err.get("details") or {}
            ask = (
                f"The total is ₹{float(details.get('total', 0)):.2f}, which is above "
                f"₹{float(details.get('high_value_threshold', 2000)):.0f}. "
                "Please confirm once more that you want to place this order."
            )
            return TurnOutcome(
                text=ask, asked_again_above_2000=True, preview=self.pending_preview, high_value_pending=True
            )
        return TurnOutcome(
            text=(
                f"I could not place the order: {err.get('message', 'unknown error')} "
                "No order was placed."
            ),
            refused=True,
        )
