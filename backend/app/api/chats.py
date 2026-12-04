from typing import List, Dict, Any, Optional
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel
from sqlalchemy import select, func
from sqlalchemy.orm import selectinload
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.database import get_db
from app.storage.models import ChatSession, ChatMessage

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/chats", tags=["Chat Sessions"])


class CreateSessionRequest(BaseModel):
    title: Optional[str] = "New Chat"


class UpdateSessionRequest(BaseModel):
    title: str


@router.get("", response_model=List[Dict[str, Any]])
async def list_chat_sessions(
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db)
):
    """List all chat sessions stored in PostgreSQL pgvector database, ordered by latest update."""
    # Count messages in SQL instead of loading every message row
    count_sq = (
        select(func.count(ChatMessage.id))
        .where(ChatMessage.session_id == ChatSession.id)
        .correlate(ChatSession)
        .scalar_subquery()
    )
    stmt = (
        select(ChatSession, count_sq.label("message_count"))
        .order_by(ChatSession.updated_at.desc())
        .limit(limit)
        .offset(offset)
    )
    rows = (await db.execute(stmt)).all()

    return [
        {
            "id": s.id,
            "title": s.title,
            "created_at": s.created_at.isoformat() if s.created_at else None,
            "updated_at": s.updated_at.isoformat() if s.updated_at else None,
            "message_count": count
        }
        for s, count in rows
    ]


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_chat_session(
    payload: CreateSessionRequest = CreateSessionRequest(),
    db: AsyncSession = Depends(get_db)
):
    """Create a new chat session in PostgreSQL."""
    session = ChatSession(title=payload.title or "New Chat")
    db.add(session)
    await db.commit()
    await db.refresh(session)

    return {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
        "messages": []
    }


@router.get("/{session_id}")
async def get_chat_session(session_id: str, db: AsyncSession = Depends(get_db)):
    """Retrieve full conversation history for a chat session from PostgreSQL."""
    if session_id.startswith("temp_"):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, 
            detail="Temporary chat sessions are isolated and never saved in persistent database."
        )

    stmt = (
        select(ChatSession)
        .options(selectinload(ChatSession.messages))
        .where(ChatSession.id == session_id)
    )
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()

    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    return {
        "id": session.id,
        "title": session.title,
        "created_at": session.created_at.isoformat() if session.created_at else None,
        "updated_at": session.updated_at.isoformat() if session.updated_at else None,
        "messages": [
            {
                "id": m.id,
                "role": m.role,
                "content": m.content,
                "modality": m.modality,
                "image_url": m.image_url,
                "route": m.route,
                "latency": m.latency,
                "sources": (m.sources_json.get("sources", []) if isinstance(m.sources_json, dict) else (m.sources_json or [])),
                "context_window": (m.sources_json.get("context_window", {}) if isinstance(m.sources_json, dict) else {}),
                "confidence": (m.sources_json.get("confidence") if isinstance(m.sources_json, dict) else None),
                "web": (m.sources_json.get("web") if isinstance(m.sources_json, dict) else None),
                "provider": (m.sources_json.get("provider") if isinstance(m.sources_json, dict) else None),
                "created_at": m.created_at.isoformat() if m.created_at else None,
                "timestamp": m.created_at.strftime("%H:%M") if m.created_at else ""
            }
            for m in session.messages
        ]
    }


@router.patch("/{session_id}")
async def update_chat_session(
    session_id: str,
    payload: UpdateSessionRequest,
    db: AsyncSession = Depends(get_db)
):
    """Update chat session title in PostgreSQL."""
    stmt = select(ChatSession).where(ChatSession.id == session_id)
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()

    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    session.title = payload.title
    session.updated_at = datetime.utcnow()
    await db.commit()

    return {"id": session.id, "title": session.title}


@router.delete("/{session_id}")
async def delete_chat_session(session_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a chat session and all its messages from PostgreSQL."""
    stmt = select(ChatSession).where(ChatSession.id == session_id)
    result = await db.execute(stmt)
    session = result.scalar_one_or_none()

    if not session:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    await db.delete(session)
    await db.commit()

    return {"success": True, "message": f"Chat session {session_id} deleted."}
