"""FastAPI application: REST API + Genie chat + authenticated MCP endpoint at /mcp."""

from __future__ import annotations

import logging
import re
from contextlib import asynccontextmanager
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import func, select

from . import __version__
from .config import settings
from .database import FALLBACK_ACTIVE, SessionLocal, database_dialect, init_db
from .dataset_import import ensure_seeded
from .errors import CommerceError
from .mcp_server.server import build_mcp_http_app, mcp
from .models import Dish, Restaurant

logging.basicConfig(
    level=getattr(logging, settings.log_level.upper(), logging.INFO),
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)
logger = logging.getLogger("twiggy")

# Keep bearer tokens and confirmation codes out of logs.
_SECRET_PATTERN = re.compile(r"\b(tg_[A-Za-z0-9_\-]{12,}|cfm_[A-Za-z0-9_\-]{12,})\b")


class _RedactSecretsFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            message = record.getMessage()
            if _SECRET_PATTERN.search(message):
                record.msg = _SECRET_PATTERN.sub(lambda m: m.group(1)[:6] + "...[redacted]", message)
                record.args = ()
        except Exception:  # pragma: no cover - defensive
            pass
        return True


for _name in ("", "twiggy", "uvicorn", "uvicorn.access", "uvicorn.error", "httpx", "httpx2", "mcp", "openai"):
    logging.getLogger(_name).addFilter(_RedactSecretsFilter())
for _noisy in ("httpx", "httpx2", "openai", "mcp.client", "mcp.server", "twiggy.database"):
    logging.getLogger(_noisy).setLevel(logging.WARNING)


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    db = SessionLocal()
    try:
        summary = ensure_seeded(db)
        if summary:
            logger.info(
                "Dataset seeded: %s restaurants, %s dishes (%s flagged descriptions).",
                summary["restaurants_total"],
                summary["dishes_total"],
                len(summary["flagged_descriptions"]),
            )
        else:
            count = db.execute(select(func.count()).select_from(Restaurant)).scalar_one()
            logger.info("Database ready (%s). Restaurants loaded: %s", database_dialect(), count)
    finally:
        db.close()
    # The Streamable HTTP session manager must run for the lifetime of the app.
    async with mcp.session_manager.run():
        yield


def create_app() -> FastAPI:
    app = FastAPI(
        title="Twiggy Genie API",
        description=(
            "Food ordering platform with an authenticated remote MCP server at /mcp. "
            "Get a bearer token from POST /api/eval/token, then call the MCP endpoint or the REST API."
        ),
        version=__version__,
        lifespan=lifespan,
        docs_url="/docs" if settings.enable_docs else None,
        redoc_url="/redoc" if settings.enable_docs else None,
        openapi_url="/openapi.json" if settings.enable_docs else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_origin_regex=settings.cors_origin_regex,
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @app.exception_handler(CommerceError)
    async def _commerce_error(_request: Request, exc: CommerceError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse({"error": exc.to_dict()}, status_code=exc.status_code, headers=headers)

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        errors = []
        for err in exc.errors()[:10]:
            errors.append(
                {
                    "loc": [str(p) for p in err.get("loc", [])],
                    "msg": err.get("msg", "invalid"),
                    "type": err.get("type", "invalid"),
                }
            )
        return JSONResponse(
            {
                "error": {
                    "code": "VALIDATION_ERROR",
                    "message": "The request is not valid. Check the fields and try again.",
                    "details": {"errors": errors},
                }
            },
            status_code=422,
        )

    @app.exception_handler(Exception)
    async def _unhandled_error(request: Request, exc: Exception) -> JSONResponse:  # pragma: no cover
        logger.exception("Unhandled error on %s %s", request.method, request.url.path)
        return JSONResponse(
            {"error": {"code": "INTERNAL_ERROR", "message": "An unexpected error occurred."}},
            status_code=500,
        )

    @app.get("/", include_in_schema=False)
    def root() -> dict[str, Any]:
        return {
            "name": settings.app_name,
            "tagline": "Order food from any AI assistant using MCP.",
            "version": __version__,
            "mcp_endpoint": f"{settings.public_base_url or ''}/mcp",
            "docs": "/docs" if settings.enable_docs else None,
            "health": "/health",
        }

    @app.get("/health", tags=["health"])
    @app.get("/api/health", tags=["health"])
    def health() -> dict[str, Any]:
        db = SessionLocal()
        try:
            restaurants = int(db.execute(select(func.count()).select_from(Restaurant)).scalar_one())
            dishes = int(db.execute(select(func.count()).select_from(Dish)).scalar_one())
        except Exception:
            restaurants = dishes = -1
        finally:
            db.close()
        return {
            "status": "ok",
            "app": settings.app_name,
            "version": __version__,
            "database": database_dialect(),
            "database_fallback_to_sqlite": FALLBACK_ACTIVE,
            "dataset": {"restaurants": restaurants, "dishes": dishes},
        }

    from .api import auth, cart, chat, commerce, orders

    api_prefix = "/api"
    app.include_router(auth.router, prefix=api_prefix)
    app.include_router(commerce.router, prefix=api_prefix)
    app.include_router(cart.router, prefix=api_prefix)
    app.include_router(orders.router, prefix=api_prefix)
    app.include_router(chat.router, prefix=api_prefix)

    # Authenticated remote MCP server (Streamable HTTP) at /mcp. Mounted last so
    # the REST routes and docs keep priority.
    app.mount("/", build_mcp_http_app())
    return app


app = create_app()
