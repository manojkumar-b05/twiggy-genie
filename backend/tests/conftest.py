"""Shared pytest fixtures.

Environment variables are set at import time, before any test module imports
`app`, so the application uses an isolated SQLite database and an ephemeral port.
A single in-process server (uvicorn thread) serves all tests.
"""

from __future__ import annotations

import os
import sys
import tempfile
from pathlib import Path
from typing import Any

import httpx
import pytest

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

# Deterministic environment: no LLM keys unless a test sets one explicitly.
for _key in (
    "LLM_API_KEY",
    "OPENAI_API_KEY",
    "GROQ_API_KEY",
    "OPENROUTER_API_KEY",
    "GEMINI_API_KEY",
    "GOOGLE_API_KEY",
    "DEEPSEEK_API_KEY",
    "LLM_MODEL",
    "LLM_BASE_URL",
):
    os.environ.pop(_key, None)
os.environ["LLM_PROVIDER"] = "openai"

from eval.server_harness import configure_environment, start_in_process_server  # noqa: E402

TEST_DIR = Path(tempfile.mkdtemp(prefix="twiggy-tests-"))
DB_PATH = str(TEST_DIR / "test.db")
PORT = configure_environment(DB_PATH, {"ORDER_TIME_SCALE": "1", "LOG_LEVEL": "WARNING", "ENABLE_DOCS": "true"})

DEFAULT_PROFILE: dict[str, Any] = {"diet": "nonveg", "allergens": [], "city": "Bengaluru"}


@pytest.fixture(scope="session")
def server():
    handle = start_in_process_server(DB_PATH, port=PORT)
    yield handle
    handle.stop()


@pytest.fixture(scope="session")
def base_url(server) -> str:
    return server.base_url


@pytest.fixture(scope="session")
def mcp_url(server) -> str:
    return server.mcp_url


@pytest.fixture(scope="session")
def session_factory(server):
    return server.session_factory


@pytest.fixture
def http(base_url):
    with httpx.Client(base_url=base_url, timeout=30) as client:
        yield client


@pytest.fixture
def new_user(base_url):
    """Factory: new_user(**profile_overrides) -> (token, profile, user_id)."""

    def _make(**profile: Any):
        payload = dict(DEFAULT_PROFILE)
        payload.update(profile)
        resp = httpx.post(f"{base_url}/api/eval/token", json=payload, timeout=30)
        if resp.status_code >= 400:
            raise AssertionError(f"token creation failed: {resp.status_code} {resp.text}")
        data = resp.json()
        return data["token"], data["profile"], data["user_id"]

    return _make


def auth_headers(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def mcp_client(mcp_url: str, token: str):
    from mcp import Client
    from mcp.client.oauth import BearerAuth

    return Client(mcp_url, auth=BearerAuth(token), read_timeout_seconds=30)
