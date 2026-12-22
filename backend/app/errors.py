"""Domain errors shared by the REST API and the MCP tools."""

from __future__ import annotations

from typing import Any


class CommerceError(Exception):
    """A business-rule rejection or not-found condition.

    `code` is a stable machine-readable string. `details` carries structured
    facts (amounts, thresholds, dish ids) that the UI and the AI agent can use.
    """

    def __init__(
        self,
        code: str,
        message: str,
        *,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}

    def to_dict(self) -> dict[str, Any]:
        return {"code": self.code, "message": self.message, "details": self.details}

    def to_tool_result(self) -> dict[str, Any]:
        return {"ok": False, "error": self.to_dict()}
