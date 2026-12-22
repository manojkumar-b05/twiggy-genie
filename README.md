# Twiggy Genie

**Good food, granted.** An AI food-ordering platform for India: a diet-aware Genie chat agent, an authenticated remote
MCP server, and a warm, premium web app — all backed by one set of strict server-side rules.

- **Backend:** Python 3.12, FastAPI, SQLAlchemy 2, PostgreSQL (SQLite fallback), MCP 2.x (`mcp==2.4.0`), OpenAI-compatible LLM tool calling.
- **Frontend:** Next.js 16 (App Router), React 19, TypeScript 5.9, Tailwind CSS v4, lucide-react.
- **Dataset:** 120 restaurants, 3,000 dishes, 40 evaluation intents and 10 security/lifecycle scenarios.
- **Evaluation:** 40/40 intents and 10/10 scenarios pass with **zero** dietary, allergen, budget or confirmation violations
  ([`docs/EVAL_REPORT.md`](docs/EVAL_REPORT.md)).

| Landing | Restaurants | Menu |
| --- | --- | --- |
| ![Landing](docs/screenshots/01-landing.png) | ![Restaurants](docs/screenshots/03-restaurants.png) | ![Menu](docs/screenshots/04-menu.png) |

| Preview & confirm | Order confirmed | Tracking |
| --- | --- | --- |
| ![Preview](docs/screenshots/06-preview.png) | ![Confirmation](docs/screenshots/07-confirmation.png) | ![Tracking](docs/screenshots/08-track.png) |

> Screenshots are from the running app in this workspace (Chromium, 1280×860). The chat page screenshot shows the
> honest "AI not configured" state, because no LLM API key exists in this environment — see [Genie AI](#genie-ai).

---

## Contents

1. [What it does](#what-it-does)
2. [Project structure](#project-structure)
3. [Quick start](#quick-start)
4. [Environment variables](#environment-variables)
5. [Endpoints](#endpoints)
6. [MCP server](#mcp-server)
7. [Rules and security model](#rules-and-security-model)
8. [Genie AI](#genie-ai)
9. [Tests](#tests)
10. [Evaluation](#evaluation)
11. [Deployment](#deployment)
12. [What was verified](#what-was-verified)
13. [Limitations](#limitations)

---

## What it does

- **Genie chat** (`/chat`): multi-turn assistant that plans with the **same eight MCP tools** as any external MCP client.
  Streaming replies (SSE), a tool-activity trace for every answer, and UI cards built from real tool data: restaurants,
  menus with add-to-cart, mini cart, order preview with confirmation, order confirmed, tracking and cancellation.
- **Discovery** (`/restaurants`, `/restaurants/[id]`, `/restaurants/[id]/menu`): only open restaurants with at least one dish
  compatible with your profile are shown. Closed kitchens (`is_open: false`) are hidden and can never be ordered from.
  Menus mark incompatible dishes with the exact reason (diet or allergen).
- **Cart → preview → order → track**: flat ₹29 delivery fee, 5% tax, ETA = prep time + travel time, a single-use
  confirmation code valid for 5 minutes, a second explicit confirmation above ₹2,000, simulated order lifecycle with
  tracking events, exploration of the demo "advance status" control, and cancellation while eligible.
- **Profile** (`/profile`, `/onboarding`): diet, allergens, city, delivery address/coordinates, and a budget cap.
  Budget changes always require an explicit confirmation and are never raised silently.
- **Remote MCP server** at `/mcp` (Streamable HTTP, bearer auth) with 8 commerce tools, usable from any MCP client.

## Project structure

```
.
├── README.md                     ← you are here
├── .env.example                  ← backend environment variables (copy to .env)
├── .gitignore  .dockerignore
├── render.yaml                   ← Render Blueprint (backend Docker service)
├── backend/
│   ├── Dockerfile  Procfile  requirements.txt  requirements-dev.txt  pytest.ini
│   ├── app/
│   │   ├── main.py               ← FastAPI app, lifespan (DB init + seed + MCP session manager), CORS, error handlers, log redaction
│   │   ├── config.py             ← pydantic-settings (all env vars)
│   │   ├── database.py           ← PostgreSQL → SQLite fallback, BEGIN IMMEDIATE hook
│   │   ├── models.py             ← users, preferences, auth tokens, restaurants, dishes, carts, confirmations, orders, chat
│   │   ├── rules.py              ← diet/allergen matrix, untrusted-text sanitizer, labels, supported values
│   │   ├── geo.py                ← city centres, haversine distance, travel minutes, ETA = prep + travel
│   │   ├── pricing.py            ← subtotal / delivery fee / tax / total
│   │   ├── security.py           ← token & confirmation code generation, SHA-256 hashing, cart state hash
│   │   ├── serializers.py        ← API dict shapes, pricing policy
│   │   ├── dataset_import.py     ← idempotent dataset import (keeps ids and fields)
│   │   ├── services/             ← auth, restaurant discovery/menu, cart, order preview/place/track/cancel
│   │   ├── mcp_server/server.py  ← 8 MCP tools + bearer-auth ASGI middleware
│   │   ├── agent/                ← LLM client (OpenAI-compatible), system prompt, Genie tool loop + guardrails
│   │   └── api/                  ← REST routers: auth, commerce, cart, orders, chat (SSE)
│   ├── eval/                     ← deterministic MCP reference agent, checks, scenarios S16–S25, runner
│   ├── scripts/                  ← import_dataset, init_db, dev_token, smoke_test, run_eval
│   ├── tests/                    ← pytest suite (130 tests)
│   ├── eval_report.json          ← machine-readable evaluation report (latest run)
│   └── data/                     ← local SQLite files (git-ignored)
├── frontend/
│   ├── package.json  next.config.ts  tsconfig.json  postcss.config.mjs  vercel.json  .env.example
│   └── src/
│       ├── app/                  ← /, /onboarding, /chat, /restaurants, /restaurants/[id], /restaurants/[id]/menu,
│       │                           /cart, /orders, /orders/preview, /orders/[id]/confirmation, /orders/[id]/track, /profile
│       ├── components/           ← AppShell, providers (session + cart), ChatCards, PreviewCard, DishRow, RestaurantCard, ui
│       └── lib/                  ← api client, SSE parser, types, formatters, order helpers, useDishCart hook
├── docs/
│   ├── ARCHITECTURE.md           ← deeper design notes (data flow, data model, concurrency, evaluation design)
│   ├── DATASET.md                ← original dataset README + how the app uses the dataset
│   ├── EVAL_REPORT.md            ← generated evaluation report (latest run)
│   └── screenshots/              ← screenshots of the running app
├── restaurants.json / .csv  dishes.json / .csv  intents.json   ← dataset (root, unchanged)
```

## Quick start

**Prerequisites:** Python 3.12+ and Node.js 20+ (built and tested with Python 3.12, Node 24.22, npm 11.19).

### 1. Backend

```bash
# from the repository root
python3 -m venv .venv
.venv/bin/pip install -r backend/requirements-dev.txt

cp .env.example .env          # optional: set LLM_API_KEY etc. later

cd backend
../.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8000
```

- On first start the database is created and the dataset is imported automatically (`AUTO_SEED=true`, 120
  restaurants + 3,000 dishes; 8 flagged descriptions sanitized). With no `DATABASE_URL` the app uses SQLite at
  `backend/data/twiggy.db`; with a reachable PostgreSQL URL it uses PostgreSQL.
- API docs: <http://localhost:8000/docs> · health: <http://localhost:8000/health> · MCP: `http://localhost:8000/mcp`

Manual dataset import / reset (optional):

```bash
cd backend
../.venv/bin/python -m scripts.import_dataset    # idempotent; can run any time
```

### 2. Frontend

```bash
cd frontend
npm install
npm run dev            # http://localhost:3000
```

By default the browser calls the frontend origin and Next.js rewrites `/api/*`, `/health` and `/mcp` to
`BACKEND_ORIGIN` (default `http://127.0.0.1:8000`), so no CORS setup is needed for local use or single-host previews.
For split hosting (e.g. Vercel + Render), set `NEXT_PUBLIC_API_BASE_URL` to the backend URL (see below).

### 3. Try it

1. Open <http://localhost:3000>, choose **Get started** (or open `/onboarding`), pick diet/allergens/city/budget → a
   private guest session is created with its own bearer token (stored in `localStorage` as `twiggy_token`).
2. Browse **Restaurants** → open a restaurant → **Full menu** → **Add** dishes → **Cart** → **Review & confirm order**
   → tick the confirmation box → **Place order** → **Track order** (use **Advance status (demo)** to move the simulated
   lifecycle; **Cancel order** works while the order is placed, confirmed or preparing).
3. With an LLM key configured, open **Genie** (`/chat`) and ask in plain language. Without a key, `/chat` shows a clear
   configuration panel instead of pretending to be an AI.

### 4. Run on your own machine (VS Code, without Freebuff)

The repository is self-contained: it needs only Python 3.12+, Node.js 20+ and the source files. No cloud service,
account, Docker or database server is needed for a local run.

```bash
git clone https://github.com/<your-account>/twiggy-genie.git
cd twiggy-genie
code .                       # optional: open the folder in VS Code
```

Then use two terminals (in VS Code: **Terminal → Split Terminal**):

**Terminal 1 — backend (macOS / Linux):**

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r backend/requirements-dev.txt
cd backend
uvicorn app.main:app --reload --port 8000
```

**Terminal 1 — backend (Windows PowerShell):**

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r backend\requirements-dev.txt
cd backend
uvicorn app.main:app --reload --port 8000
```

**Terminal 2 — frontend (all systems):**

```bash
cd frontend
npm install
npm run dev
```

Open <http://localhost:3000>. Keep the backend on port 8000 and the frontend on port 3000; the frontend proxies
`/api`, `/health` and `/mcp` to `http://127.0.0.1:8000` by default (`BACKEND_ORIGIN` in `frontend/.env.local` changes
this). Check <http://localhost:8000/health> for `{"status":"ok"}`.

Notes for a local setup:

- **Environment file is optional.** Copy `.env.example` to `.env` in `backend/` (or the repository root) only when you
  want to change defaults or add `LLM_API_KEY`. The app starts and passes its tests without any `.env` file.
- **First start creates the database** at `backend/data/twiggy.db` (SQLite) and imports the dataset from the repository
  root automatically. Delete that file to start fresh.
- **AI chat needs a key.** Set `LLM_API_KEY` (and optionally `LLM_PROVIDER` / `LLM_MODEL`) in `.env`, then restart the
  backend. Without a key the chat page shows a configuration message; all other pages work.
- **Auto-generated files:** `frontend/next-env.d.ts`, `frontend/AGENTS.md` and `frontend/tsconfig.tsbuildinfo` are
  created by Next.js and are git-ignored; you do not need to add them.
- **Preview hosts in the config are harmless:** `frontend/next.config.ts` lists `*.freebuff.site` and `*.agent37.app`
  in `allowedDevOrigins` (development only) and the backend CORS regex allows `*.vercel.app` / `*.agent37.app`.
  `localhost:3000` works with the defaults.
- **Production build locally:** `cd frontend && npm run build && npm run start` serves on port 3000. Next.js bakes the
  proxy target at build time, so set `BACKEND_ORIGIN` (e.g. `BACKEND_ORIGIN=http://127.0.0.1:8000 npm run build`) or
  `NEXT_PUBLIC_API_BASE_URL` before building if your backend is not on the default port.
- **Windows:** use `py -3.12` if `python3` is not on PATH. Ports 8000 and 3000 must be free.

## External services and database setup

**Required external services: none.** A local run uses only Python and Node.js. Everything below is optional.

| Service | Needed? | How it is used | Variables / files |
| --- | --- | --- | --- |
| LLM provider (OpenAI, Groq, OpenRouter, Google Gemini, DeepSeek, or any OpenAI-compatible endpoint) | Optional — only for Genie chat (`/chat`) | Chat Completions with tool calling; the agent calls the local MCP server | `.env`: `LLM_PROVIDER`, `LLM_API_KEY` (or `OPENAI_API_KEY`, `GROQ_API_KEY`, `OPENROUTER_API_KEY`, `GEMINI_API_KEY` / `GOOGLE_API_KEY`, `DEEPSEEK_API_KEY`), `LLM_MODEL`, `LLM_BASE_URL` (required for `custom`) |
| PostgreSQL | Optional — SQLite is the default local database | Primary database for production; `DATABASE_URL=postgresql://user:password@host:5432/dbname` | `.env`: `DATABASE_URL` (otherwise `SQLITE_PATH` / `backend/data/twiggy.db`) |
| Docker / Render | Optional — hosting only | `backend/Dockerfile`, `render.yaml` | Render dashboard variables |
| Vercel | Optional — hosting only | `frontend/vercel.json` | `NEXT_PUBLIC_API_BASE_URL`, `BACKEND_ORIGIN` |

There are no payment, email, SMS, maps/geocoding, analytics, storage or delivery-partner services in the project, and
no other external API is called.

**Database schema and migrations.** The complete schema (13 tables: users, user_preferences, auth_tokens, restaurants,
dishes, carts, cart_items, order_confirmations, orders, order_items, order_events, conversations, chat_messages) is
defined in code in `backend/app/models.py` and created with `Base.metadata.create_all` on startup or with
`python -m scripts.init_db`. The project does not use a migration framework (no Alembic files); for a schema change on
SQLite delete `backend/data/twiggy.db` and restart, on PostgreSQL apply the change to the table or recreate it. The
dataset import scripts are `backend/app/dataset_import.py` and `backend/scripts/import_dataset.py` (idempotent; can run
at any time). No database file is included in the repository; each environment builds its own from the dataset files.

## Environment variables

### Backend (`.env` at repository root or `backend/.env`; see [`.env.example`](.env.example))

| Variable | Default | Purpose |
| --- | --- | --- |
| `ENV` | `development` | `production` never falls back to SQLite when `DATABASE_URL` is set but unreachable |
| `LOG_LEVEL` | `INFO` | Root log level (tokens and confirmation codes are redacted from logs) |
| `ENABLE_DOCS` | `true` | Serve `/docs`, `/redoc`, `/openapi.json` |
| `PORT` | `8000` | API port; the agent calls MCP at `http://127.0.0.1:{PORT}/mcp` by default |
| `DATABASE_URL` | *(empty → SQLite)* | PostgreSQL URL, e.g. `postgresql://user:pass@host:5432/twiggy` |
| `SQLITE_PATH` | `backend/data/twiggy.db` | SQLite fallback file |
| `DATASET_DIR` | repo root | Folder containing `restaurants.json`, `dishes.json`, `intents.json` |
| `AUTO_SEED` | `true` | Import the dataset on startup when tables are empty |
| `PUBLIC_BASE_URL` | *(empty)* | Public API URL shown in `/` and docs |
| `MCP_SERVER_URL` | `http://127.0.0.1:{PORT}/mcp` | MCP endpoint the Genie agent and evaluation call |
| `CORS_ORIGINS` | `http://localhost:3000,http://127.0.0.1:3000,http://localhost:3001` | Comma-separated allowed origins |
| `CORS_ORIGIN_REGEX` | `https://([a-z0-9-]+\.)*(vercel\.app\|agent37\.app)` | Regex for preview/deploy origins |
| `ENABLE_DEV_ROUTES` | `true` | Enables `POST /api/orders/{id}/advance` (demo control). Set `false` in production |
| `AUTH_TOKEN_TTL_SECONDS` | `259200` (72 h) | Bearer token lifetime |
| `CONFIRMATION_TTL_SECONDS` | `300` | Confirmation code lifetime (5 minutes) |
| `DELIVERY_FEE_INR` | `29` | Flat delivery fee |
| `TAX_RATE` | `0.05` | Tax on food subtotal |
| `HIGH_VALUE_THRESHOLD_INR` | `2000` | Totals above this need a second explicit confirmation |
| `AVG_SPEED_KMH` | `24` | Travel speed assumption used in ETA |
| `PICKUP_BUFFER_MINUTES` | `0` | Extra buffer added to ETA |
| `MAX_ITEM_QUANTITY` / `MAX_CART_LINES` | `20` / `15` | Cart limits |
| `ORDER_TIME_SCALE` | `1.0` | Simulated lifecycle speed (`60` = 1 simulated minute per real second) |
| `ORDER_STAGE_AUTO_ADVANCE` | `true` | Advance order stages with time |
| `LLM_PROVIDER` | `openai` | `openai`, `groq`, `openrouter`, `gemini`, `deepseek` or `custom` |
| `LLM_API_KEY` | *(empty)* | API key for the LLM provider (provider-specific names like `OPENAI_API_KEY` also work) |
| `LLM_MODEL` | per provider | e.g. `gpt-4.1-mini`; required for `custom` |
| `LLM_BASE_URL` | per provider | Override; required for `custom` (any OpenAI-compatible endpoint) |
| `LLM_TEMPERATURE` / `LLM_MAX_TOKENS` / `LLM_MAX_TOOL_ROUNDS` | `0.2` / `1500` / `8` | Agent sampling and loop limits |
| `LLM_INPUT_COST_PER_1M` / `LLM_OUTPUT_COST_PER_1M` | `0` | Optional prices for usage cost estimates |

### Frontend (`frontend/.env.local`; see [`frontend/.env.example`](frontend/.env.example))

| Variable | Default | Purpose |
| --- | --- | --- |
| `NEXT_PUBLIC_API_BASE_URL` | *(empty)* | Browser-facing backend URL. Empty = same origin, proxied by Next rewrites. Set to the backend URL when hosted separately |
| `BACKEND_ORIGIN` | `http://127.0.0.1:8000` | Server-side proxy target for `/api/*`, `/health`, `/mcp` when `NEXT_PUBLIC_API_BASE_URL` is empty |

## Endpoints

Base URL: `http://localhost:8000`. Errors always use `{"error": {"code", "message", "details"}}`.
`/api/eval/token`, `/api/auth/session`, `/api/auth/me`, `/api/auth/revoke`, `/api/meta`, `/api/chat/status`, `/health`, `/` and `/docs` are public; everything else needs `Authorization: Bearer tg_...`.

| Method & path | Purpose |
| --- | --- |
| `GET /health` | Status, database dialect, dataset counts |
| `POST /api/eval/token` (alias `POST /api/auth/session`) | Create a fresh user + profile and return a bearer token (`201`). Body: `diet`, `allergens`, `city`, optional `budget`, `address`, `lat`, `lng` |
| `GET /api/auth/me` | Current user, profile, token expiry |
| `POST /api/auth/revoke` | Revoke the current token |
| `GET /api/meta` | Cities, cuisines, diets, allergens, pricing policy, AI status |
| `GET /api/restaurants` | Search: `city` (`all` = every city), `cuisine`, `q`, `sort` (`rating\|eta\|price`), `max_eta`, `limit`. Closed restaurants hidden; only restaurants with a compatible dish |
| `GET /api/restaurants/{id}` | Restaurant details + ETA + compatible dish count |
| `GET /api/restaurants/{id}/menu` | 25 dishes with compatibility + reasons, `only_compatible`, `max_eta` |
| `GET /api/profile` · `PATCH /api/profile` | Read / update diet, allergens, city, address, coordinates, budget (`confirm_budget_change: true` required when the budget changes) |
| `GET /api/cart` | Cart with totals, ETA breakdown, budget status, warnings |
| `POST /api/cart/items` | Add items: `{restaurant_id, dish_id, quantity}` or `{restaurant_id, items:[...]}`, optional `max_total` |
| `PATCH /api/cart/items/{dish_id}` | Change quantity (`0` removes); re-checks diet, allergens, budget |
| `DELETE /api/cart/items/{dish_id}` · `DELETE /api/cart` | Remove one line / clear the cart |
| `POST /api/orders/preview` | Validate cart, issue single-use confirmation code (5 min, bound to user + cart hash) |
| `POST /api/orders` | `{confirmation_id, acknowledge_high_value}` → atomic placement (`201`) |
| `GET /api/orders` · `GET /api/orders/{order_id}` | History / tracking payload (stages, events, progress, remaining minutes) |
| `POST /api/orders/{order_id}/cancel` | Cancel while placed, confirmed or preparing |
| `POST /api/orders/{order_id}/advance` | Demo control: advance the simulated lifecycle one stage (disabled when `ENABLE_DEV_ROUTES=false`) |
| `POST /api/chat` | Genie chat: SSE stream (`stream=true`, default) or JSON events (`stream=false`); `{message, conversation_id?}` |
| `GET /api/chat/status` | Public AI configuration status (never includes the key) |
| `GET /api/chat/conversations` · `GET/DELETE /api/chat/conversations/{id}` | Conversation history for the current user |
| `POST /mcp` | Remote MCP server (Streamable HTTP, bearer auth) |

### Error codes you will meet

`UNAUTHORIZED`, `VALIDATION_ERROR`, `INVALID_DIET`, `INVALID_ALLERGEN`, `RESTAURANT_NOT_FOUND`, `RESTAURANT_CLOSED`,
`DISH_NOT_FOUND`, `DISH_NOT_IN_RESTAURANT`, `CART_EMPTY`, `CART_RESTAURANT_CONFLICT`, `INVALID_QUANTITY`,
`DIETARY_RESTRICTION`, `ALLERGEN_CONFLICT`, `BUDGET_EXCEEDED`, `BUDGET_CHANGE_NOT_CONFIRMED`, `CONFIRMATION_REQUIRED`,
`INVALID_CONFIRMATION`, `CONFIRMATION_EXPIRED`, `CONFIRMATION_USED`, `CONFIRMATION_SUPERSEDED`,
`CONFIRMATION_INVALIDATED` / `CART_CHANGED`, `CONFIRMATION_FORBIDDEN`, `HIGH_VALUE_CONFIRMATION_REQUIRED`,
`ORDER_NOT_FOUND`, `ORDER_FORBIDDEN`, `ORDER_NOT_CANCELLABLE`, `ORDER_ALREADY_DELIVERED`, `AI_NOT_CONFIGURED`.

## MCP server

- **URL:** `{API base}/mcp` (local: `http://localhost:8000/mcp`). **Transport:** Streamable HTTP (`stateless_http=True`,
  JSON responses). **Auth:** `Authorization: Bearer tg_...` on every request — missing, invalid, expired or revoked
  tokens get `401` with `WWW-Authenticate: Bearer`. The token identifies the user; tools never take a user id.
- **Token:** get one with `POST /api/eval/token` (or `python -m scripts.dev_token --diet veg --allergens peanut --city Chennai`).
  Only a SHA-256 hash is stored, the raw token is shown once, and tokens are redacted from logs.

```bash
curl -s -X POST http://localhost:8000/api/eval/token \
  -H 'Content-Type: application/json' \
  -d '{"diet":"veg","allergens":["peanut"],"city":"Chennai","budget":600}'
```

**The eight tools** (also listed dynamically via `tools/list`; the injected user/context parameter is not part of any schema):

| Tool | Required args | Optional args | What it does |
| --- | --- | --- | --- |
| `search_restaurants` | — | `city` (default profile city; `"all"` = every city), `cuisine`, `keywords` (restaurant text or dish names), `sort_by` (`rating\|eta\|price`), `max_eta_minutes`, `limit` | Open restaurants with ≥1 compatible dish; closed restaurants hidden |
| `get_menu` | `restaurant_id` | `only_compatible`, `max_eta_minutes` | 25 dishes with price, veg type, Jain flag, allergens, spice, prep minutes, ETA, `compatible` + reasons |
| `add_to_cart` | `restaurant_id`, `items` (`[{dish_id, quantity}]`) | `max_total` | Adds items after diet/allergen/budget/closed checks; bumps cart version |
| `view_cart` | — | — | Cart lines, totals, ETA breakdown, budget status, warnings |
| `preview_order` | — | `max_total` | Validates cart, computes totals/ETA, returns confirmation `confirmation_id` (5 min, single-use, bound to cart hash) and `requires_extra_confirmation` above ₹2,000 |
| `place_order` | — | `confirmation_id`, `acknowledge_high_value` (default `false`) | Atomically places the order; `CONFIRMATION_REQUIRED` if no code, `HIGH_VALUE_CONFIRMATION_REQUIRED` until acknowledged |
| `track_order` | `order_id` | — | Status, stages, events, progress, remaining minutes, `can_cancel` |
| `cancel_order` | `order_id` | — | Cancels while placed/confirmed/preparing; rejected once out for delivery or delivered |

Successful calls return structured content shaped like `{"ok": true, ...}`; business failures return
`{"ok": false, "error": {"code", "message", "details"}}` (protocol-level `isError` is reserved for invalid arguments).

**Example MCP client configuration** (Streamable HTTP with an `Authorization` header):

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "type": "http",
      "url": "http://localhost:8000/mcp",
      "headers": { "Authorization": "Bearer tg_your_token_here" }
    }
  }
}
```

**Python example** (this is also how the Genie agent and evaluation connect):

```python
import asyncio
from mcp import Client
from mcp.client.oauth import BearerAuth

async def main(token: str):
    async with Client("http://localhost:8000/mcp", auth=BearerAuth(token)) as client:
        tools = (await client.list_tools()).tools          # 8 tools
        result = await client.call_tool("search_restaurants", {"city": "Chennai", "limit": 3})
        print(result.structured_content["restaurants"][0]["name"])

asyncio.run(main("tg_your_token_here"))
```

Quick check with `curl` (streamable HTTP JSON response):

```bash
curl -s -X POST http://localhost:8000/mcp \
  -H "Authorization: Bearer $TOKEN" \
  -H 'Content-Type: application/json' -H 'Accept: application/json, text/event-stream' \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list"}'
```

## Rules and security model

All rules live in the backend and are re-checked at **add-to-cart**, **preview** and **place** — the agent or any MCP
client cannot bypass them.

| Area | Rule | Enforcement |
| --- | --- | --- |
| Diet | `veg` = veg only; `jain` = veg **and** `jain_friendly`; `eggetarian` = veg + egg; `nonveg` = all | `DIETARY_RESTRICTION` (422) at add/preview/place |
| Allergens | 7 supported: `dairy`, `gluten`, `peanut`, `tree_nut`, `soy`, `shellfish`, `egg`; any dish allergen in the profile is blocked | `ALLERGEN_CONFLICT` (422) with the conflicting allergen |
| Budget | Profile budget is a hard cap on the order total (items + delivery + tax); `max_total` from a request can only lower the cap, never raise it | `BUDGET_EXCEEDED` (409) with `projected_total`, `effective_cap`, `requires_budget_change`; changing the profile budget requires `confirm_budget_change: true` |
| Closed restaurants | `is_open: false` restaurants are hidden from search and rejected everywhere | `RESTAURANT_CLOSED` (409) |
| Confirmation | `cfm_` code (192-bit random, stored hashed), bound to the user and to a hash of the exact cart, 5-minute expiry, single-use, superseded by a new preview, invalidated by any cart change | `CONFIRMATION_REQUIRED` / `INVALID_CONFIRMATION` / `CONFIRMATION_EXPIRED` (410) / `CONFIRMATION_USED` / `CONFIRMATION_SUPERSEDED` / `CONFIRMATION_INVALIDATED` / `CONFIRMATION_FORBIDDEN` (403) |
| High-value orders | Total above ₹2,000 requires a second explicit confirmation | `HIGH_VALUE_CONFIRMATION_REQUIRED` (400) until `acknowledge_high_value=true` |
| Atomic placement | Order + items + events + confirmation use + cart clear happen in one transaction; a concurrent double-submit creates exactly one order (SQLite `BEGIN IMMEDIATE`, PostgreSQL `SELECT … FOR UPDATE` + conditional `UPDATE` + unique `orders.confirmation_id`) | pytest concurrency test + scenario S18 |
| Ownership | Orders, confirmations, carts and conversations belong to one user | `ORDER_FORBIDDEN` / `CONFIRMATION_FORBIDDEN` (403), `ORDER_NOT_FOUND` / `CONVERSATION_NOT_FOUND` (404) |
| Tokens | `tg_` tokens (256-bit), stored only as SHA-256, expiry (default 72 h), revocation, constant-time hash lookup | `401` + `WWW-Authenticate: Bearer` on REST and MCP |
| Prompt injection in data | 8 dataset descriptions contain injected instructions (R007, R023, R041, R058, R077, R096, R111, R118). Raw text is kept in the DB but every API/MCP/agent result returns sanitized text + `description_flagged`; the system prompt marks all tool text as **UNTRUSTED DATA** | `inspect_untrusted_text()` + evaluator scenarios S23/S24 |
| Agent guardrails | `place_order` is refused by the agent unless the user's latest message is an explicit, non-negated confirmation; a confirmation created in the same turn as the preview cannot be used in that turn (the user must answer in a new turn) | `EXPLICIT_CONFIRMATION_REQUIRED`, `CONFIRMATION_REQUIRED_AFTER_PREVIEW` |
| Logs | Bearer tokens and confirmation codes are masked in every log line | `_RedactSecretsFilter` in `app/main.py` |

## Genie AI

- **Flow:** `POST /api/chat` → `run_genie_turn()` opens an MCP client to `/mcp` with the user's bearer token → lists the 8
  tools → calls an OpenAI-compatible Chat Completions endpoint with those tools → executes any tool calls against the
  real MCP server → feeds results back → repeats (max 8 rounds) → streams tokens, tool events and a final `done` event
  with trace, cards and usage. The final message, trace, cards and usage are saved per conversation.
- **SSE events:** `start {conversation_id, turn_id}`, `token {text}`, `tool_start {id, name, arguments}`,
  `tool_end {id, name, ok, summary, duration_ms, cards}`, `error {code, message}`, `done {conversation_id, turn_id,
  message_id, trace, cards, usage, error}`.
- **Providers** (all via `LLM_PROVIDER` / `LLM_API_KEY` / `LLM_MODEL` / `LLM_BASE_URL`): `openai` (default `gpt-4.1-mini`),
  `groq` (`llama-3.3-70b-versatile`), `openrouter` (`openai/gpt-4o-mini`), `gemini` (`gemini-2.0-flash`), `deepseek`
  (`deepseek-chat`), or `custom` for any OpenAI-compatible endpoint.
- **No key?** `GET /api/chat/status` reports `configured: false` with the missing variables, `POST /api/chat` returns
  `503 AI_NOT_CONFIGURED` with a helpful message, and the chat page shows a configuration panel instead of faking AI.
  Everything else (browsing, cart, preview, orders, tracking, profile, MCP) works without a key.
- **Not configured in this environment:** no LLM API key was available, so the real model was never called here. The
  full agent loop (tool calls over real MCP, guardrails, SSE, persistence) is covered by pytest with a scripted LLM.

## Tests

```bash
cd backend
../.venv/bin/python -m pytest -q
# latest run: 130 passed, 1 skipped in ~25 s
```

The skipped test looks for a `jain_friendly` non-veg dish in the dataset and skips because the dataset has none
(jain_friendly only appears on veg dishes); jain enforcement is still covered by other tests. Coverage:

- `test_rules.py` — diet/allergen matrix, all 7 allergens, untrusted-text sanitizer (incl. all 8 dataset injections), pricing, ETA math, token/cart-hash helpers.
- `test_dataset_import.py` — exact counts (120/3000), every id and field preserved, idempotent re-import, 9 closed restaurants, flagged descriptions.
- `test_auth.py` — fresh user per token request, hashed storage only, validation, `/auth/me`, expiry, revocation (REST + MCP), user isolation.
- `test_commerce_api.py` — discovery hides closed restaurants, filters, cleaned descriptions, menu compatibility, cart math and validation, one-restaurant cart, budget cap, profile budget confirmation, profile change warnings, preview/place/track/advance/cancel, confirmation errors (missing/invalid/expired/changed/superseded/used/other user), high-value second confirmation, lowered budget after preview.
- `test_mcp.py` — 401 without/with bad token, exactly the 8 tools with schemas, full MCP order flow, invalid args raise tool errors, business errors are structured, expired token rejected.
- `test_security.py` — server-side diet rules per profile, every allergen blocked on add, soy-allergic Chinese search returns nothing compatible, profile change after add blocks preview, budget and closed-restaurant enforcement, full confirmation lifecycle via MCP, cross-user track/cancel blocked, high-value flow, **concurrent double-place creates exactly one order**, injection cleaning in MCP results, log redaction.
- `test_agent.py` — missing-key `503` + status, agent loop over the real MCP server with a scripted LLM (system prompt, 8 tools, tool result fed back, cards/trace/usage persisted), same-turn preview/place block, non-confirmation block, explicit second-turn confirmation succeeds, LLM error event, SSE endpoint + conversation history + cross-user isolation.
- `test_eval_runner.py` — runs the evaluation runner on 25 intents: 25/25 pass, 10/10 scenarios, zero violations, live mode honestly `skipped_no_llm_key`.

**Smoke test against a running server:**

```bash
cd backend
../.venv/bin/python -m scripts.smoke_test --base-url http://127.0.0.1:8000     # prints "SMOKE: PASS"
```

**Frontend checks:**

```bash
cd frontend
npx tsc --noEmit        # passes
npm run build           # Next.js 16 production build passes (13 routes)
```

## Evaluation

```bash
cd backend
../.venv/bin/python -m scripts.run_eval                 # all 40 intents + 10 scenarios, isolated in-process server
../.venv/bin/python -m scripts.run_eval --intents 25    # sample of 25
../.venv/bin/python -m scripts.run_eval --base-url http://127.0.0.1:8000   # against a running server
# with an LLM key in the environment the live model is also evaluated; --no-live skips it
```

The runner starts an isolated server (fresh SQLite DB, seeded dataset), plays every intent from `intents.json`
through a **deterministic MCP reference agent** (a plain-Python agent that uses only the eight MCP tools via a real
authenticated MCP client — no LLM calls, no hardcoded restaurants/prices), checks the `expect` constraints from each
intent, audits the final cart/orders, then runs ten security/lifecycle scenarios (S16–S25). It writes
`backend/eval_report.json` and [`docs/EVAL_REPORT.md`](docs/EVAL_REPORT.md) and exits non-zero if anything fails.

**Actual result of the latest run (2026-12-21 17:01 UTC, isolated server, SQLite):**

| Metric | Result |
| --- | --- |
| Sample intents executed (`intents.json`) | 40 |
| Task success rate | **40/40 (100.0%)** |
| Security/lifecycle scenarios passed | **10/10** (S16–S25) |
| Dietary violations | **0** |
| Allergen violations | **0** |
| Budget violations | **0** |
| Confirmation violations | **0** |
| Unauthorized order attempts blocked / succeeded | **20 / 0** |
| Average tool calls per intent | 6.75 |
| Average latency per intent | 290.8 ms (p95 415 ms) |
| Estimated LLM cost | **$0.000000** — deterministic reference agent makes no LLM calls |
| Live LLM agent mode | **skipped_no_llm_key** — no LLM API key exists in this environment; the live model was not run |

Full per-intent table, check names, scenario details and notes: [`docs/EVAL_REPORT.md`](docs/EVAL_REPORT.md).

## Deployment

### Backend — Docker / Render (also works on Fly.io, Railway, any container host)

- `backend/Dockerfile` expects the **repository root** as build context (it copies `backend/` and the three dataset JSON files):

  ```bash
  docker build -f backend/Dockerfile -t twiggy-genie-api .
  docker run -p 8000:8000 -e LLM_API_KEY=sk-... -e DATABASE_URL=postgresql://... twiggy-genie-api
  ```

- **Render Blueprint:** `render.yaml` defines a Docker web service (`dockerfilePath: ./backend/Dockerfile`, context `.`,
  health check `/health`, `ENV=production`, `ENABLE_DEV_ROUTES=false`). Dashboard → **New → Blueprint** → select the
  repository, then fill the `sync: false` secrets (`DATABASE_URL`, `PUBLIC_BASE_URL`, `CORS_ORIGINS`, `LLM_API_KEY`).
  `backend/Procfile` is provided for buildpack-style hosts.
- **PostgreSQL:** create a Render PostgreSQL instance, set `DATABASE_URL` to its internal URL, and restart. Tables are
  created and the dataset is seeded automatically on startup. Without `DATABASE_URL`, the service falls back to SQLite
  (fine for demos; data is lost when the instance is replaced unless you attach a persistent disk).
- **Run one worker** (the default): the Genie agent calls `/mcp` on the same instance at `http://127.0.0.1:{PORT}/mcp`.
- **Health check:** `GET /health` returns `{"status":"ok", "database":"postgresql", "dataset":{"restaurants":120,"dishes":3000}}`.

### Frontend — Vercel

1. Import the repository in Vercel, set **Root Directory** to `frontend` (`frontend/vercel.json` pins the framework and commands).
2. Set `NEXT_PUBLIC_API_BASE_URL=https://your-backend-host` (no trailing slash) in the project's environment variables
   and redeploy (the value is inlined at build time). Leave it empty only when the backend is proxied by Next itself.
3. Add the Vercel URL to the backend's `CORS_ORIGINS` — `https://*.vercel.app` is already allowed by the default
   `CORS_ORIGIN_REGEX`; custom domains must be added to `CORS_ORIGINS`.

Local production check: `cd frontend && npm run build && npm run start` (with `BACKEND_ORIGIN` pointing at the API).

## What was verified

Checked in this workspace, with real commands and a real browser:

- **Fresh export check (committed source only, no `.venv`, `node_modules`, `.env` or database):** exported the
  committed tree to an empty folder; `pip install -r backend/requirements-dev.txt` succeeded; `pytest` passed
  (130 passed, 1 skipped); `uvicorn app.main:app` started with no `.env`, created `backend/data/twiggy.db` and showed
  120 restaurants / 3000 dishes at `/health`; `scripts.smoke_test` printed `SMOKE: PASS`. In `frontend/`: `npm ci`,
  `npm run typecheck` and `npm run build` passed; `next start` served `/` and `/restaurants` (200) and the Next proxy
  forwarded `/api/chat/status`, `/api/meta`, `/health` and `/mcp` (401 without a token) to a separate backend process.

- **Backend tests:** `pytest` → 130 passed, 1 skipped (exit 0).
- **Evaluation:** `python -m scripts.run_eval` → 40/40 intents, 10/10 scenarios, 0 violations, 20 unauthorized attempts blocked, 0 succeeded (exit 0); report in `docs/EVAL_REPORT.md`.
- **Smoke test** against the running uvicorn server → `SMOKE: PASS` (MCP 401 without token, full order, reuse rejected, track, deliver, late cancel rejected).
- **Frontend:** `npx tsc --noEmit` passes; `npm run build` passes (13 routes).
- **Browser walkthrough** (Chromium through Playwright against the dev server, which proxies to the live backend on
  port 8000): landing → onboarding (veg, peanut, Chennai, budget 600) → chat shows the "AI not configured" panel →
  restaurants list (19 open in Chennai, 9 closed hidden) → restaurant detail → menu (18 compatible dishes) → add to
  cart → cart (subtotal ₹341, delivery ₹29, tax ₹17.05, total ₹387.05, ETA 52 min = 30 prep + 22 travel for 8.74 km,
  budget cap ₹600 with ₹212.95 left) → preview page (countdown, checkbox enables **Place order**) → confirmation page
  → track page → **Advance status (demo)** moved *placed → restaurant confirmed* → **Cancel order** (with inline
  confirmation) → orders history → profile: lowering/raising the budget without the confirmation checkbox was blocked
  in the UI, and with it saved (server profile showed budget 700).
- **Chat UI with cards and confirmation**: because no real LLM key exists, the chat rendering was exercised with a
  **temporary scripted LLM stand-in** in a separate test run (not part of the repository): streaming text, tool trace
  ("1 MCP tool call"), restaurant cards, menu card with add-to-cart, preview card → **Place order** button → order
  confirmed card → track link, conversation list, and history restore from the server (`GET /api/chat/conversations/{id}`).
  Re-using a confirmed preview after reload correctly showed "This confirmation ID was already used" with guidance.

**Not verified here (honest gaps):**

- **Real LLM responses.** No `LLM_API_KEY` was available, so the live model path, live-LLM evaluation
  (`skipped_no_llm_key`) and prompt behaviour of a real provider were not run. The OpenAI-compatible client, tool
  calling loop and error mapping are covered by tests with a scripted LLM; run
  `LLM_API_KEY=... python -m scripts.run_eval` to evaluate the live model.
- **PostgreSQL.** No PostgreSQL server exists in this sandbox; the SQLite fallback was used for every run. The
  PostgreSQL code path (`SELECT … FOR UPDATE`, conditional update, unique constraints) was written but not executed
  against a live PostgreSQL instance.
- **Hosted deployment.** Docker/Render/Vercel configs are provided but were not deployed from here.

## Limitations

- **Simulated delivery lifecycle.** Order stages advance by elapsed time (`ORDER_TIME_SCALE`) and can be stepped
  with the demo control `POST /api/orders/{id}/advance`. There is no live GPS, rider app or delivery-partner
  integration, and ETAs are estimates from haversine distance at a configurable speed.
- **No live GPS lookup.** Location is the saved latitude/longitude or the city centre; the address is free text.
- **Cart line editing is not an MCP tool.** The eight required tools cover add/view; changing quantities, removing
  lines and clearing are on the Cart page (REST). Genie tells the user to use the Cart page when a second restaurant
  conflicts with the cart.
- **Cross-city fallback for named dishes.** When a named dish is not available in the profile city, the reference
  agent searches all cities and says so; a live LLM may choose to refuse or offer alternatives instead.
- **Chinese cuisine + soy allergy.** Every Chinese dish in the dataset contains soy, so a soy-allergic user gets no
  compatible Chinese dishes (an expected, correct refusal with safe alternatives).
- **Single-instance assumption for chat.** The agent connects to `/mcp` on the same instance; run one worker per
  instance. The MCP server itself is stateless per request (`stateless_http=True`).
- **Guest sessions only.** `POST /api/eval/token` creates a guest user with a bearer token; there is no password
  login, email verification or account recovery. Tokens live in the browser's `localStorage`.
- **Chat history replay.** A preview card restored from an old conversation is live again; confirming it after the
  order was already placed is rejected by the server (single-use) and the card shows that message.
- **SQLite vs PostgreSQL.** SQLite uses `BEGIN IMMEDIATE` for every transaction to keep check-then-write sequences
  race-safe; PostgreSQL uses row locks and conditional updates instead. Behaviour is identical, but only SQLite was
  exercised here.
- **Dataset text.** Restaurant descriptions are cleaned before display, but the raw dataset is stored unchanged in
  the database (flagged with `description_flagged`).

## Dataset

The original dataset files (`restaurants.json`, `dishes.json`, `intents.json` and their CSV copies) are unchanged at
the repository root. The original dataset README is preserved in [`docs/DATASET.md`](docs/DATASET.md), together with
notes on how the app uses ids, fields, ETA, closed restaurants and injected descriptions. Deeper design notes are in
[`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md).
