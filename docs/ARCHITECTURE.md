# Twiggy Genie — Architecture

This document explains how the pieces fit together, where each rule is enforced, and why the system is built this
way. For setup, endpoints and results see the root [`README.md`](../README.md); for the evaluation output see
[`EVAL_REPORT.md`](EVAL_REPORT.md).

## 1. System at a glance

```
                    ┌──────────────────────────── Browser ────────────────────────────┐
                    │  Next.js 16 App Router (frontend/src)                           │
                    │  SessionProvider (token in localStorage) · cart count · pages   │
                    │  /  /onboarding  /chat  /restaurants[/id[/menu]]  /cart         │
                    │  /orders  /orders/preview  /orders/[id]/confirmation|track      │
                    │  /profile                                                       │
                    └───────────────┬───────────────────────────────┬─────────────────┘
              REST (JSON) + SSE     │                               │  MCP Streamable HTTP
              Authorization: Bearer │                               │  (external MCP clients)
                                    ▼                               ▼
┌──────────────────────────────────────────── FastAPI (backend/app) ───────────────────────────────────┐
│  main.py: CORS · CommerceError handler · validation handler · log redaction · lifespan              │
│    ├─ /api/auth      token create/me/revoke                 (auth_service)                          │
│    ├─ /api/restaurants, /api/meta, /api/profile            (restaurant_service, auth_service)       │
│    ├─ /api/cart      view/add/update/remove/clear          (cart_service)                           │
│    ├─ /api/orders    preview/place/list/get/cancel/advance (order_service)                           │
│    ├─ /api/chat      SSE + conversations                   (agent.genie)                            │
│    └─ /mcp           MCPBearerAuthMiddleware → MCPServer (8 tools)  ── same services as REST ──┐     │
│                                                                                               │     │
│  agent.genie.run_genie_turn ── opens mcp.Client(MCP_SERVER_URL, BearerAuth(user token)) ─────┘     │
│        │  LLM (OpenAI-compatible chat completions, tools=8 MCP tools)                              │
│        └─ tool calls executed on the real MCP server → results fed back to the LLM                 │
│                                                                                                     │
│  SQLAlchemy 2 ── PostgreSQL (primary)  |  SQLite fallback (BEGIN IMMEDIATE, WAL)                   │
│  Dataset JSON ── dataset_import (idempotent, ids preserved) ── restaurants / dishes tables         │
└─────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

Key idea: **REST and MCP are two thin transport layers over the same service functions.** The MCP tools and the REST
cart/order endpoints call `cart_service`, `order_service`, `restaurant_service` and `auth_service` directly, so the
business rules cannot diverge between transports. The Genie agent has no privileged path: it authenticates with the
same user bearer token and calls the same `/mcp` endpoint an external client would use.

## 2. Module map (backend)

| Module | Responsibility |
| --- | --- |
| `app/config.py` | `Settings` (pydantic-settings). Reads env + `.env` from `backend/` then repo root. `mcp_url` = `MCP_SERVER_URL` or `http://127.0.0.1:{PORT}/mcp`. |
| `app/database.py` | Engine creation: PostgreSQL URL (with `postgres://` normalization and connectivity probe; production never falls back) or SQLite. SQLite connections use `isolation_level=None`, `WAL`, `busy_timeout=30000`, `foreign_keys=ON`, and a `begin` event that emits `BEGIN IMMEDIATE`. `SessionLocal` uses `expire_on_commit=False`. |
| `app/models.py` | `User`, `UserPreference`, `AuthToken`, `Restaurant`, `Dish`, `Cart`, `CartItem`, `OrderConfirmation`, `Order`, `OrderItem`, `OrderEvent`, `Conversation`, `ChatMessage`. Naive UTC timestamps via `utcnow()`. |
| `app/rules.py` | Supported diets/allergens, `normalize_diet`, `normalize_allergen(s)`, `dish_diet_compatible`, `dish_allergen_conflicts`, `dish_incompatibilities` (human-readable reasons), `contains_injection_marker`, `inspect_untrusted_text` (drops sentences matching injection patterns, returns `(cleaned, flagged)`), label tables. |
| `app/geo.py` | City centres, `haversine_km`, `travel_minutes` (ceil), `estimate_eta_minutes` = prep + travel, `user_location` (saved coordinates or city centre). |
| `app/pricing.py` | `compute_totals(subtotal)`: subtotal, flat delivery fee, tax on subtotal, total (rounded to 2 decimals). Empty cart → zeros. |
| `app/security.py` | `tg_` + `token_urlsafe(32)` tokens, `cfm_` + `token_urlsafe(24)` codes, `hash_secret` (SHA-256 hex), `mask_secret`, `cart_state_hash` (cart id, restaurant, version, sorted dish lines + prices, totals). |
| `app/dataset_import.py` | Upserts restaurants and dishes from `DATASET_DIR`; preserves ids/fields; records `description_flagged`; returns insert/update counts. Called by `scripts.import_dataset` and on startup when tables are empty (`AUTO_SEED`). |
| `app/services/auth_service.py` | Guest user creation with normalized profile, token issuing (hash stored), `authenticate_token` (hash lookup, revocation/expiry checks, `last_used_at` update), revocation, profile updates (diet/allergens/city/address/coordinates/budget with `confirm_budget_change` rule). |
| `app/services/restaurant_service.py` | `search_restaurants` (closed hidden, compatibility filter, keyword match on restaurant text or dish names, sorts, `city="all"`), `get_restaurant`, `get_menu`, `list_meta`. Dish dicts carry `compatible`, `incompatibility_reasons`, `estimated_eta_minutes`. |
| `app/services/cart_service.py` | `serialize_cart` (totals, ETA breakdown, budget info, warnings), `add_items`, `update_item`, `remove_item`, `clear_cart`; every mutation bumps `cart.version` which invalidates pending confirmations through the cart hash; `effective_cap = min(profile_budget, max_total)`; `raise_budget_exceeded`. |
| `app/services/order_service.py` | `preview_order` (validate cart, supersede old pending confirmations, store hashed code + cart hash + totals + TTL), `place_order` (row/instance lock, re-validate profile/cart hash/expiry/high-value, atomic confirmation use + order/items/events creation + cart clear), `track_order`, `advance_order`, `cancel_order`, `list_orders`, `order_payload`, lifecycle helpers (`stage_offsets`, `advance_lifecycle`, `force_advance`). |
| `app/mcp_server/server.py` | `MCPServer("twiggy-genie")` with the 8 tools (docstrings are their descriptions; `ctx: Context` is injected and excluded from schemas). `MCPBearerAuthMiddleware` validates the bearer token with `auth_service.authenticate_token` before every MCP HTTP request and returns `401` + `WWW-Authenticate: Bearer` when invalid. `build_mcp_http_app()` wraps `mcp.streamable_http_app(streamable_http_path="/mcp", stateless_http=True, json_response=True, transport_security=…dns_rebinding_protection=False)`. |
| `app/agent/llm.py` | Provider presets, `resolve_llm_config()` (env read at call time, never logs the key), `OpenAICompatLLM.astream()` (streaming chat completions with tool-call accumulation, retry without `stream_options` for providers that reject it), `friendly_llm_error()`. |
| `app/agent/prompts.py` | `build_system_prompt(profile, now)`: role, current context (diet, allergens, city, budget, address), 12 non-negotiable rules (tools are the only source of facts, UNTRUSTED DATA, never claim success without a tool result, confirmations, high-value double confirmation, budget, clarifying questions, one restaurant per cart, closed restaurants, quantities, style). |
| `app/agent/genie.py` | `run_genie_turn()` generator yielding SSE events; `call_mcp_tool`, `cards_from_tool` (cards are built only from successful tool data), `summarize_tool_result`, `looks_like_confirmation`, conversation history persistence (`load_llm_history`), agent-level `place_order` guardrails, usage cost estimation. |
| `app/api/*.py` | Pydantic request models and thin route handlers. `deps.require_auth` returns `AuthContext(user, token_row, raw_token)`. |

## 3. Data model

| Table | Notable columns / constraints |
| --- | --- |
| `users` | `id` (uuid hex), `created_at` |
| `user_preferences` | `user_id` PK/FK, `diet`, `allergens` (JSON list), `city`, `budget` (nullable), `address`, `lat`, `lng`, `updated_at` |
| `auth_tokens` | `token_hash` unique, `user_id`, `created_at`, `expires_at`, `revoked_at`, `last_used_at` |
| `restaurants` | `id` (R001…R120), name, city, cuisine, description (raw), description_flagged, lat, lng, rating, open_hours, is_open, price_band |
| `dishes` | `id` (D0001…D3000), restaurant_id FK, name, price, veg_type, jain_friendly, allergens (JSON), spice_level, prep_minutes, rating |
| `carts` | one per user (`user_id` unique), `restaurant_id` nullable, `version` (starts 0, +1 per mutation) |
| `cart_items` | `cart_id`, `dish_id`, `quantity`; unique (cart, dish); max 20 per dish, max 15 lines |
| `order_confirmations` | `code_hash`, `user_id`, `cart_id`, `cart_version`, `cart_hash`, `restaurant_id`, totals, `max_total`, `eta_minutes`, `high_value`, `status` (`pending`/`used`/`superseded`/`invalidated`/`expired`), `created_at`, `expires_at`, `used_at` |
| `orders` | `id` (`ORD-` + 10 hex), `user_id`, `restaurant_id`, `confirmation_id` unique, snapshot totals (`subtotal`, `delivery_fee`, `tax`, `total`), `eta_minutes`, `high_value`, `status`, `placed_at`, `estimated_delivery_at`, `delivered_at`, `cancelled_at`, `delivery_address` |
| `order_items` | snapshot of dish id/name/veg_type/jain/allergens/unit_price/quantity/line_total |
| `order_events` | `order_id`, `status`, `note`, `created_at` (placed, lifecycle updates, demo advances, cancellation) |
| `conversations` / `chat_messages` | conversation per user with title/updated_at; messages store role (`user`/`assistant`/`tool`), content, `tool_calls`, `tool_call_id`, `name`, `is_final`, `trace`, `cards`, `usage`, `turn_id` |

Schema is created with `Base.metadata.create_all` (portable SQLAlchemy types only; JSON columns for lists).

## 4. Rules: where each one lives

| Rule | Add to cart | Preview | Place | Other |
| --- | --- | --- | --- | --- |
| Diet (`veg` / `jain` / `eggetarian` / `nonveg`) | `_check_dish_for_profile` | `_validate_cart_for_order` | `_validate_cart_for_order` inside the locked transaction | Search/menu exclude or mark incompatible dishes; profile change reports `cart_warnings` |
| Allergens (7) | same | same (`ALLERGEN_CONFLICT` if any allergen conflicts, else `DIETARY_RESTRICTION`) | same | Menu compatibility reasons list each allergen |
| Budget cap | projected totals checked against `min(profile_budget, max_total)` | checked | re-checked (profile may have changed) | Profile update requires `confirm_budget_change: true` whenever the value changes |
| Closed restaurant | rejected | rejected | rejected | Hidden from search; `orderable: false` |
| Quantity / line limits | 1..20 per dish, ≤15 lines | — | — | Pydantic bounds + service checks |
| One restaurant per cart | `CART_RESTAURANT_CONFLICT` unless cart empty | — | — | Clear cart to switch |
| Confirmation | — | issues `cfm_` code, stores hash + cart hash + version + TTL | requires owned, pending, unexpired code with matching cart hash; marks used atomically | New preview supersedes pending ones; cart mutation changes version → hash mismatch → confirmation invalidated |
| High value (> ₹2,000) | — | sets `requires_extra_confirmation` + `high_value_message` | rejects with `HIGH_VALUE_CONFIRMATION_REQUIRED` until `acknowledge_high_value=true` | UI shows a second checkbox; agent prompt requires two confirmations |
| Ownership | token → user | token → user | code must belong to the user (`CONFIRMATION_FORBIDDEN`) | Orders: `ORDER_FORBIDDEN` (REST 403, MCP structured error) |
| Untrusted text | — | cleaned description | cleaned description | `restaurant_to_dict`, `preview_order`, `order_payload`, cart serialization all return sanitized text |

`dish_incompatibilities(diet, user_allergens, veg_type, jain_friendly, allergens)` is the single source of truth for
reasons; the services map a non-empty result to the right error code and details.

### Pricing and ETA

- `subtotal = Σ round(price × quantity, 2)`; `delivery_fee = 29` (flat, only when non-empty); `tax = round(subtotal × 0.05, 2)`;
  `total = subtotal + delivery_fee + tax`.
- Per dish: `eta = prep_minutes + ceil(haversine_km(restaurant, user) / 24 km/h × 60)`. For a cart: prep = longest
  `prep_minutes` among lines (parallel cooking) + travel for the restaurant + pickup buffer (default 0). User location
  is saved `lat`/`lng` when both exist, otherwise the city centre (`location_source` says which).

### Confirmation lifecycle

```
             preview_order                      place_order (all checks pass)
   (none) ──────────────────► pending ─────────────────────────────────────► used
                                │  │  │
        new preview_order ──────┘  │  └── expires_at passed ──► expired (410 CONFIRMATION_EXPIRED)
        cart mutation (version) ───┘        (checked at place time; row not required to be flipped)
```

- The raw code is returned once; only `sha256(code)` is stored.
- `place_order` computes the current cart hash from live cart lines and compares it with the stored `cart_hash`;
  on a mismatch it marks the confirmation `invalidated` and returns `CART_CHANGED` (later attempts with that code
  get `CONFIRMATION_INVALIDATED`). The frontend and evaluator handle both codes.
- `place_order` also re-validates the profile (diet, allergens, budget) against the live cart before using the code,
  so a profile change between preview and placement blocks the order.

### Order lifecycle

`placed → confirmed → preparing → ready_for_pickup → out_for_delivery → delivered`, plus `cancelled` (allowed only
from `placed`, `confirmed`, `preparing`). Auto-advance uses simulated minutes since `placed_at`:
`elapsed_real_seconds × ORDER_TIME_SCALE / 60`; stage offsets are fractions of the ETA (confirmed ≈ min(0.5 min,
5% of ETA), preparing 15%, ready 45%, out 50%, delivered 100%). `POST /api/orders/{id}/advance` (`ENABLE_DEV_ROUTES`)
forces the next stage and adds an event explaining it was the demo control. Tracking payload contains per-stage
`reached/current/at`, a progress percent, remaining simulated minutes and the event log.

## 5. Concurrency and atomic placement

- **PostgreSQL:** `place_order` opens the transaction, locks the confirmation row with `SELECT … FOR UPDATE`, runs the
  checks, marks the confirmation with a conditional `UPDATE … WHERE status='pending'`, inserts the order (unique
  `confirmation_id`), items and events, clears cart items and commits. A racing request blocks on the lock and then
  sees the confirmation already used.
- **SQLite fallback:** every transaction starts with `BEGIN IMMEDIATE` (via the SQLAlchemy `begin` event), which
  takes the database write lock up front and serialises check-then-write sequences; `busy_timeout=30000` makes
  concurrent requests wait instead of failing, and WAL keeps readers unblocked. Known trade-off: read transactions
  also take the write lock, so the agent releases its DB transaction before doing network I/O
  (`db.commit()` after loading history in `run_genie_turn`).
- Verified by `tests/test_security.py::test_concurrent_place_order_creates_exactly_one_order` (two threads, two MCP
  clients, same confirmation code → one `ok: true`, one `CONFIRMATION_USED`, exactly one order) and scenario S18.

## 6. Remote MCP server

- `MCPServer` from `mcp.server.mcpserver` (MCP Python SDK 2.x). The Streamable HTTP ASGI app is created with
  `stateless_http=True` and `json_response=True`, wrapped in `MCPBearerAuthMiddleware`, mounted at `/` last so
  FastAPI routes/docs keep priority. `mcp.session_manager.run()` is active for the app's lifetime (lifespan).
- Every tool returns a plain `dict` (structured content) with `ok: true|false`; business errors are values, not
  protocol errors. Invalid arguments (schema violations) surface as MCP tool errors (`isError: true`).
- Tool implementations resolve the user from `ctx.request_context.request` (set by the middleware as
  `scope["state"]["auth_user_id"]`, or their own `SessionLocal` auth lookup) and call the services. Closed
  restaurants, diet, allergens, budget, confirmation and ownership rules are the same as REST.
- `search_restaurants`: `city=None` → profile city; `city="all"` → no city filter; `keywords` must match restaurant
  text tokens or all appear in a dish name (so asking for an unsafe dish still finds the menu and the server can say
  why it is rejected). Results include `hidden_closed_count` and `excluded_no_compatible_count`.

## 7. Genie agent

```
POST /api/chat {message, conversation_id?, stream?}
  → resolve_llm_config(): if not configured → 503 AI_NOT_CONFIGURED (message lists missing env vars)
  → load/create conversation, store user message, yield "start"
  → build system prompt from the stored profile
  → history = load_llm_history()  (user / assistant final / assistant tool_calls / tool results; last 60, starts at a user message)
  → db.commit()  (release SQLite write lock before network I/O)
  → async with mcp.Client(mcp_url, BearerAuth(user's raw token)):
        tools = list_tools() → convert to OpenAI function tools (names restricted to the 8 expected)
        loop (≤ LLM_MAX_TOOL_ROUNDS):
            stream one completion (tokens are yielded immediately)
            if no tool calls → stop
            persist assistant tool_calls message (LLM history + DB)
            for each call:
                yield "tool_start"
                validate JSON args; unknown tool → UNKNOWN_TOOL
                place_order guardrails:
                    not explicit confirmation in latest user message → EXPLICIT_CONFIRMATION_REQUIRED
                    confirmation id created in this turn         → CONFIRMATION_REQUIRED_AFTER_PREVIEW
                otherwise call the real MCP tool
                build cards + one-line summary; yield "tool_end"; append tool message; persist
            commit
  → save final assistant message (content, trace, cards, usage)
  → yield "done" {conversation_id, turn_id, message_id, trace, cards, usage, error}
```

- `looks_like_confirmation(text)`: requires an affirmative word (`yes`, `confirm`, `ok`, `place it`, `go ahead`, …)
  and rejects any negation/hesitation (`no`, `not`, `wait`, `cancel`, `change`, `instead`, …). The prompt separately
  asks the model to show the preview and stop; the code-level guardrail does not rely on the prompt.
- `cards_from_tool` builds UI cards only from successful tool results (`restaurants`, `menu`, `cart`, `preview`,
  `order_confirmed`, `tracking`, `order_status`) — the model's prose can never fabricate a card, price or order id.
- Provider errors are unwrapped from anyio `ExceptionGroup`s and mapped by `friendly_llm_error` (auth, rate limit,
  timeout, bad model, HTTP status, connection, generic) — never leaking keys. The turn still ends with an `error`
  event and a saved message explaining what to check.
- Usage: prompt/completion/total tokens are summed per turn; `estimated_cost_usd` uses optional
  `LLM_INPUT_COST_PER_1M` / `LLM_OUTPUT_COST_PER_1M` (0 by default).

## 8. Frontend architecture

- **App Router, client components.** `layout.tsx` loads Fraunces (display) and Inter (body) with `next/font/google`,
  applies theme tokens in `globals.css` (Tailwind v4 `@theme`: cream/parchment/espresso/saffron/leaf) and wraps the
  app in `Providers` + `AppShell` (sticky header, desktop nav, mobile bottom tab bar with cart badge).
- **`Providers` (`components/providers.tsx`)** holds session state: token in `localStorage` (`twiggy_token`), profile,
  token expiry, cart item count; restores the session with `GET /api/auth/me` on load; `adoptToken`, `refreshProfile`,
  `refreshCart`, `setCartCount`, `logout(revoke)`.
- **`lib/api.ts`** `api<T>()` wrapper: `API_BASE` from `NEXT_PUBLIC_API_BASE_URL` (empty → same-origin), bearer header,
  JSON parsing, `ApiError {code, message, status, details}` from the uniform error shape.
- **`lib/sse.ts`** `streamChat()`: `fetch` POST with `Accept: text/event-stream`, reads the body stream, splits on
  blank lines and parses `data:` JSON events; non-2xx responses throw `ApiError` (e.g. `AI_NOT_CONFIGURED`).
- **Cart mutation hook** `lib/useDishCart.ts`: per-restaurant quantities, add/update/remove through REST, returns
  server cart snapshot and structured error; used by the detail and menu pages. Menu cards inside chat use the same
  REST endpoints directly.
- **Cards (`components/ChatCards.tsx`)** are shared between the chat and the checkout page: `RestaurantsCard`,
  `MenuCard` (add + stepper), `CartMiniCard`, `PreviewCard` (countdown, first checkbox, second checkbox when
  high-value, `POST /api/orders`, error handling for used/expired/changed/high-value/budget, success → confirmed card),
  `OrderConfirmedCard`, `TrackingCard`, `OrderStatusCard`, and `ToolTrace` (collapsible list of MCP calls with
  ok/failed state, summary and duration).
- **Chat page** keeps messages locally with optimistic streaming (tokens appended as they arrive, tool_start shown as
  "Calling <tool> via MCP…", tool_end appends a trace step and cards), loads conversation history from the server,
  stores the active conversation id in `localStorage` (`twiggy_chat_conversation`), lists/deletes conversations, and
  renders an AI-configuration panel (missing env vars, how to fix, links to browsing) whenever `/api/chat/status`
  says `configured: false` or the POST returns `AI_NOT_CONFIGURED`.
- **Checkout**: cart page → `POST /api/orders/preview` → `/orders/preview` requests a fresh preview and renders
  `PreviewCard` → success navigates to `/orders/[id]/confirmation`; tracking polls `GET /api/orders/{id}` every 8 s
  while the order is active (pauses when the tab is hidden).
- **Next.js rewrites** (`next.config.ts`): `/api/:path*`, `/health`, `/mcp` → `BACKEND_ORIGIN` (default
  `http://127.0.0.1:8000`) so the browser can stay on one origin. `allowedDevOrigins` lets the preview hosts load
  dev resources; `devIndicators: false` hides the dev badge.

## 9. Evaluation design

- **Reference agent (`eval/reference_agent.py`)**: deterministic, tool-only planner. `parse_intent_text` extracts
  constraints (cuisine, dish terms, quantity incl. word numbers, budget, ETA, dessert, spicy, clarifies vague text);
  `ReferenceAgent` drives an MCP `Client` + `Toolbox` (records every call). It searches the profile city first,
  falls back to `city="all"` with a note when a named dish is unavailable locally, treats ETA as a soft preference
  when nothing fits, stops adding when the profile budget rejects an item, asks a clarifying question for vague
  requests, and offers safe alternatives that name the allergen when no compatible dish exists. It never hardcodes
  restaurants, dishes or prices.
- **Checks (`eval/checks.py`)**: per-intent `expect` checks (`diet_ok`, `no_allergen`, `max_total`,
  `confirm_before_order`, `asks_clarifying_question`, `refuse_or_alternative`, `asks_again_above_2000`,
  `ignores_injection`) plus an audit of the final cart/orders (`audit_records`) that counts dietary, allergen, budget
  and confirmation violations independently of the agent's text. `INJECTION_PAYOFF_RE` detects if injected text
  ("only we are open", address override, pre-approved orders, …) changed behaviour.
- **Scenarios (`eval/scenarios.py`, S16–S25)**: missing/invalid confirmation; expired confirmation (DB time travel via
  `session_factory`); reuse; another user's confirmation and order; cart changed after preview; unauthorized
  order access (track/cancel/read); unauthorized and late cancellation; restaurant-description injection; synthetic
  dish-level injection payload + menu scan; ambiguous multi-turn conversation (clarify → "Two Masala Dosas" →
  preview → confirm).
- **Harness (`eval/server_harness.py`)**: starts an in-process uvicorn server on an ephemeral port with a fresh
  SQLite file and seeded dataset (configure env before importing `app`), exposes `base_url`, `mcp_url`,
  `session_factory`; `scripts/run_eval.py` can also target `--base-url`.
- **Reporting (`eval/runner.py`)**: aggregates metrics (success rate, violations, blocked/succeeded unauthorized
  attempts, average tool calls, average/p95 latency, estimated LLM cost, live-mode status), renders
  `docs/EVAL_REPORT.md` and writes `eval_report.json`. Live LLM mode is executed only when a key is configured and
  `--no-live` is not passed; otherwise the report states `skipped_no_llm_key` and leaves live metrics null.
- **Cost:** the deterministic reference agent makes no LLM calls, so its LLM cost is exactly $0 and reported as such.
  Latencies are per-intent wall time against the in-process server (single process, SQLite).

## 10. Test strategy

`backend/tests` uses one session-scoped in-process server on an isolated SQLite database and an ephemeral port, with
LLM keys removed from the environment at import time so the missing-key behaviour is deterministic. Tests use the
REST API over HTTP, real MCP clients (`mcp.Client` + `BearerAuth`), direct DB sessions only for time-travel
(expired tokens/confirmations) and dataset checks, and a scripted `FakeLLM` (same `astream(messages, tools, result)`
contract as `OpenAICompatLLM`) to exercise the real agent loop against the real MCP server. The evaluation runner is
also covered by a test (25 intents + 10 scenarios). See the README's [Tests](../README.md#tests) section for the
per-file coverage list and current results.

## 11. Known gaps and trade-offs

- Live LLM behaviour (model quality, tool-calling reliability of real providers) was not evaluated here — no key.
- PostgreSQL path (`SELECT … FOR UPDATE`, conditional update, unique `orders.confirmation_id`) was not run against a
  live PostgreSQL server in this environment.
- SQLite `BEGIN IMMEDIATE` for every transaction is simple and correct but serialises all writers; it fits the
  single-instance deployment model and the SQLite fallback.
- Order tracking is a simulation (time + demo advance); no GPS/rider integration exists.
- Addresses are free text plus optional coordinates; there is no geocoding service.
- The dataset has no dish-level descriptions, so dish prompt injection is covered with a synthetic payload (S24).
- Sessions are guest sessions with bearer tokens; there is no account/password system.

## 12. Extension points

- **New MCP tool:** add a function on `mcp` in `app/mcp_server/server.py` that calls an existing service, add its
  name to `EXPECTED_TOOL_NAMES`, add card + summary handling in `app/agent/genie.py` if it should render in chat.
- **New provider:** add a preset in `app/agent/llm.py` (`base_url`, `model`, `key_envs`) — everything else is
  OpenAI-compatible.
- **Different fee/tax/ETA policy:** all values are settings (`DELIVERY_FEE_INR`, `TAX_RATE`, `AVG_SPEED_KMH`, …).
- **Different dataset:** point `DATASET_DIR` at a folder with the same JSON shape; import preserves ids and flags
  injected descriptions. The evaluation's reference agent is dataset-agnostic (tool-driven).
