"""Shared API dependencies."""

from __future__ import annotations

from dataclasses import dataclass

from fastapi import Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from ..database import get_db
from ..errors import CommerceError
from ..models import AuthToken, User
from ..services import auth_service
from sqlalchemy.orm import Session

bearer_scheme = HTTPBearer(auto_error=False, description="Bearer token from POST /api/eval/token")


@dataclass
class AuthContext:
    user: User
    token_row: AuthToken
    raw_token: str


def require_auth(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> AuthContext:
    raw = None
    if credentials is not None and credentials.scheme.lower() == "bearer":
        raw = credentials.credentials
    result = auth_service.authenticate_token(db, raw) if raw else None
    if result is None:
        raise CommerceError(
            "UNAUTHORIZED",
            "Missing, invalid, expired or revoked bearer token. Send 'Authorization: Bearer <token>'.",
            status_code=401,
        )
    user, token_row = result
    return AuthContext(user=user, token_row=token_row, raw_token=raw or "")
