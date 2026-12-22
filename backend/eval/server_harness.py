"""Run the Twiggy Genie API in-process on a free port with an isolated SQLite database.

Used by the evaluation runner and the pytest suite. Environment variables must be
set before `app` is imported, so call `start_in_process_server()` before importing
anything from `app`.
"""

from __future__ import annotations

import os
import socket
import threading
import time
from dataclasses import dataclass
from typing import Any

import httpx


def find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@dataclass
class InProcessServer:
    base_url: str
    mcp_url: str
    port: int
    session_factory: Any
    server: Any
    thread: threading.Thread

    def stop(self) -> None:
        try:
            self.server.should_exit = True
            self.thread.join(timeout=15)
        except Exception:  # pragma: no cover
            pass


def configure_environment(
    db_path: str, extra_env: dict[str, Any] | None = None, *, port: int | None = None
) -> int:
    """Set env vars for an isolated server. Returns the chosen port. Call before importing app."""
    port = port or find_free_port()
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path}"
    os.environ["PORT"] = str(port)
    os.environ["MCP_SERVER_URL"] = f"http://127.0.0.1:{port}/mcp"
    os.environ["AUTO_SEED"] = "true"
    for key, value in (extra_env or {}).items():
        os.environ[key] = str(value)
    return port


def start_in_process_server(
    db_path: str,
    *,
    seed: bool = True,
    extra_env: dict[str, Any] | None = None,
    wait_seconds: float = 45.0,
    port: int | None = None,
) -> InProcessServer:
    port = configure_environment(db_path, extra_env, port=port)

    import uvicorn

    from app.config import settings
    from app.database import SessionLocal, init_db
    from app.dataset_import import import_dataset
    from app.main import app

    init_db()
    if seed:
        db = SessionLocal()
        try:
            import_dataset(db, settings.dataset_path)
        finally:
            db.close()

    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning", lifespan="on")
    server = uvicorn.Server(config)
    thread = threading.Thread(target=server.run, daemon=True, name=f"twiggy-server-{port}")
    thread.start()

    base_url = f"http://127.0.0.1:{port}"
    deadline = time.time() + wait_seconds
    last_error = ""
    while time.time() < deadline:
        try:
            resp = httpx.get(f"{base_url}/health", timeout=1.5)
            if resp.status_code == 200 and resp.json().get("dataset", {}).get("restaurants", 0) > 0:
                return InProcessServer(
                    base_url=base_url,
                    mcp_url=f"{base_url}/mcp",
                    port=port,
                    session_factory=SessionLocal,
                    server=server,
                    thread=thread,
                )
        except Exception as exc:  # server still starting
            last_error = f"{type(exc).__name__}: {exc}"
        time.sleep(0.15)
    server.should_exit = True
    raise RuntimeError(f"The in-process Twiggy server did not become ready. Last error: {last_error}")
