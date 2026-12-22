"""Genie chat endpoints (SSE streaming + conversation history)."""

from __future__ import annotations

import json
import logging
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..agent.genie import run_genie_turn
from ..agent.llm import resolve_llm_config
from ..database import get_db
from ..errors import CommerceError
from ..models import ChatMessage, Conversation
from ..serializers import iso
from .deps import AuthContext, require_auth

logger = logging.getLogger("twiggy.chat")

router = APIRouter(prefix="/chat", tags=["chat"])


def _sse(event: dict[str, Any]) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False, default=str)}\n\n"


@router.get("/status")
def chat_status() -> dict[str, Any]:
    """Public configuration status. Never exposes the API key."""
    return resolve_llm_config().public_dict()


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=4000)
    conversation_id: str | None = None
    stream: bool = True


@router.post("")
async def chat(
    payload: ChatRequest,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> Any:
    config = resolve_llm_config()
    if not config.configured:
        raise CommerceError(
            "AI_NOT_CONFIGURED", config.message, status_code=503, details=config.public_dict()
        )
    message = payload.message.strip()
    if not message:
        raise CommerceError("EMPTY_MESSAGE", "message must not be empty.", status_code=422)

    if not payload.stream:
        events: list[dict[str, Any]] = []
        async for event in run_genie_turn(
            db=db,
            user_id=auth.user.id,
            raw_token=auth.raw_token,
            conversation_id=payload.conversation_id,
            user_text=message,
        ):
            events.append(event)
        done = next((e for e in events if e.get("type") == "done"), {})
        return {"ok": True, "events": events, "result": done}

    async def event_stream():
        try:
            async for event in run_genie_turn(
                db=db,
                user_id=auth.user.id,
                raw_token=auth.raw_token,
                conversation_id=payload.conversation_id,
                user_text=message,
            ):
                yield _sse(event)
        except CommerceError as exc:
            yield _sse({"type": "error", "code": exc.code, "message": exc.message})
            yield _sse({"type": "done", "error": True})
        except Exception:
            logger.exception("Chat stream failed")
            yield _sse(
                {
                    "type": "error",
                    "code": "AGENT_ERROR",
                    "message": "The Genie hit an unexpected error. Please try again.",
                }
            )
            yield _sse({"type": "done", "error": True})

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache, no-transform",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


def _owned_conversation(db: Session, user_id: str, conversation_id: str) -> Conversation:
    conv = db.get(Conversation, conversation_id)
    if conv is None or conv.user_id != user_id:
        raise CommerceError("CONVERSATION_NOT_FOUND", "Conversation not found.", status_code=404)
    return conv


@router.get("/conversations")
def list_conversations(
    auth: AuthContext = Depends(require_auth), db: Session = Depends(get_db)
) -> dict[str, Any]:
    convs = (
        db.execute(
            select(Conversation)
            .where(Conversation.user_id == auth.user.id)
            .order_by(Conversation.updated_at.desc())
            .limit(50)
        )
        .scalars()
        .all()
    )
    out = []
    for conv in convs:
        last = (
            db.execute(
                select(ChatMessage)
                .where(ChatMessage.conversation_id == conv.id, ChatMessage.role.in_(["user", "assistant"]))
                .order_by(ChatMessage.id.desc())
                .limit(1)
            )
            .scalars()
            .first()
        )
        out.append(
            {
                "id": conv.id,
                "title": conv.title,
                "created_at": iso(conv.created_at),
                "updated_at": iso(conv.updated_at),
                "last_message": (last.content or "")[:120] if last else "",
            }
        )
    return {"ok": True, "conversations": out}


@router.get("/conversations/{conversation_id}")
def get_conversation(
    conversation_id: str,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = _owned_conversation(db, auth.user.id, conversation_id)
    rows = (
        db.execute(
            select(ChatMessage).where(ChatMessage.conversation_id == conv.id).order_by(ChatMessage.id)
        )
        .scalars()
        .all()
    )
    messages = []
    for row in rows:
        if row.role == "user":
            messages.append(
                {
                    "id": row.id,
                    "role": "user",
                    "content": row.content or "",
                    "trace": [],
                    "cards": [],
                    "created_at": iso(row.created_at),
                }
            )
        elif row.role == "assistant" and row.is_final:
            messages.append(
                {
                    "id": row.id,
                    "role": "assistant",
                    "content": row.content or "",
                    "trace": row.trace or [],
                    "cards": row.cards or [],
                    "usage": row.usage or {},
                    "created_at": iso(row.created_at),
                }
            )
    return {
        "ok": True,
        "conversation": {
            "id": conv.id,
            "title": conv.title,
            "created_at": iso(conv.created_at),
            "updated_at": iso(conv.updated_at),
        },
        "messages": messages,
    }


@router.delete("/conversations/{conversation_id}")
def delete_conversation(
    conversation_id: str,
    auth: AuthContext = Depends(require_auth),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conv = _owned_conversation(db, auth.user.id, conversation_id)
    db.delete(conv)
    db.commit()
    return {"ok": True, "deleted": conversation_id}
