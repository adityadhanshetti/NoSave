import json
import tempfile
from datetime import datetime
from pathlib import Path
from typing import Optional, Dict, Any, List
from fastapi import APIRouter, Depends, UploadFile, File, Form, HTTPException, status
from fastapi.responses import StreamingResponse
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.database import get_db
from app.storage.models import ChatSession, ChatMessage
from app.rag.orchestrator import rag_orchestrator

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/query", tags=["Query"])


async def get_or_create_session(session_id: Optional[str], default_title: str, db: AsyncSession) -> ChatSession:
    """Retrieves or creates a persistent chat session in PostgreSQL."""
    if session_id:
        if session_id.startswith("temp_"):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Temporary chat sessions must use /api/temp-chat to enforce zero-permanent-storage policy."
            )
        stmt = select(ChatSession).where(ChatSession.id == session_id)
        result = await db.execute(stmt)
        session = result.scalar_one_or_none()
        if session:
            return session
        # An explicit but unknown id must not silently spawn a different session
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Chat session not found")

    # Create a new session in PostgreSQL
    title = default_title[:32] + ("..." if len(default_title) > 32 else "") if default_title else "New Chat"
    session = ChatSession(title=title)
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


async def get_session_history(session_id: str, db: AsyncSession) -> List[Dict[str, str]]:
    """Retrieves ordered conversation history for a session from PostgreSQL."""
    stmt = (
        select(ChatMessage)
        .where(ChatMessage.session_id == session_id)
        .order_by(ChatMessage.created_at.asc())
    )
    rows = (await db.execute(stmt)).scalars().all()
    return [{"role": m.role, "content": m.content} for m in rows]


@router.post("/text")
async def query_text(
    query: str = Form(...),
    session_id: Optional[str] = Form(None),
    document_id: Optional[str] = Form(None),
    use_documents: bool = Form(True),
    image: Optional[UploadFile] = File(None),
    db: AsyncSession = Depends(get_db)
) -> Dict[str, Any]:
    """Execute an adaptive text query with conversational memory loaded from PostgreSQL."""
    try:
        image_bytes = await image.read() if image else None
        modality = "image_text" if image_bytes else "text"

        # 1. Ensure persistent session in PostgreSQL
        session = await get_or_create_session(session_id, query, db)

        # 2. Retrieve past conversation history from PostgreSQL
        chat_history = await get_session_history(session.id, db)

        # 3. Run multimodal query with conversational memory
        result = await rag_orchestrator.answer_query(
            query=query,
            db=db,
            query_image_bytes=image_bytes,
            document_id=document_id,
            query_modality=modality,
            chat_history=chat_history,
            use_documents=use_documents
        )

        # 4. Persist current conversational turn to PostgreSQL
        user_msg = ChatMessage(
            session_id=session.id,
            role="user",
            content=query,
            modality=modality
        )
        asst_msg = ChatMessage(
            session_id=session.id,
            role="assistant",
            content=result.get("answer", ""),
            route=result.get("route"),
            latency=result.get("latency_seconds"),
            sources_json={
                "sources": result.get("sources", []),
                "context_window": result.get("context_window", {}),
                "confidence": result.get("confidence", 0.0)
            }
        )
        db.add_all([user_msg, asst_msg])

        session.updated_at = datetime.utcnow()
        if session.title in ("New Chat", "New Conversation"):
            session.title = query[:32] + ("..." if len(query) > 32 else "")
        await db.commit()

        result["session_id"] = session.id
        return {
            "success": True,
            "data": result
        }
    except HTTPException:
        raise
    except Exception as e:
        logger.error("Text query failed", error=str(e), query=query)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail="Query failed. See server logs for details."
        )


@router.post("/stream")
async def query_stream(
    query: str = Form(...),
    session_id: Optional[str] = Form(None),
    document_id: Optional[str] = Form(None),
    use_documents: bool = Form(True),
    image: Optional[UploadFile] = File(None),
    db: AsyncSession = Depends(get_db)
):
    """Execute a query with progressive streaming and full conversational memory from PostgreSQL."""
    image_bytes = await image.read() if image else None
    modality = "image_text" if image_bytes else "text"

    session = await get_or_create_session(session_id, query, db)
    chat_history = await get_session_history(session.id, db)

    async def event_generator():
        full_answer = ""
        meta_info = {}
        try:
            async for item in rag_orchestrator.stream_query(
                query=query,
                db=db,
                query_image_bytes=image_bytes,
                document_id=document_id,
                query_modality=modality,
                chat_history=chat_history,
                use_documents=use_documents
            ):
                if item.get("type") == "meta":
                    meta_info = item
                    item["session_id"] = session.id
                elif item.get("type") == "token":
                    full_answer += item.get("token", "")
                elif item.get("type") == "done":
                    # Persist messages in PostgreSQL
                    try:
                        user_msg = ChatMessage(
                            session_id=session.id,
                            role="user",
                            content=query,
                            modality=modality
                        )
                        asst_msg = ChatMessage(
                            session_id=session.id,
                            role="assistant",
                            content=full_answer,
                            route=meta_info.get("route"),
                            latency=item.get("latency_seconds"),
                            sources_json={
                                "sources": meta_info.get("sources", []),
                                "context_window": meta_info.get("context_window", {}),
                                "confidence": meta_info.get("confidence", 0.0)
                            }
                        )
                        db.add_all([user_msg, asst_msg])
                        session.updated_at = datetime.utcnow()
                        if session.title in ("New Chat", "New Conversation"):
                            session.title = query[:32] + ("..." if len(query) > 32 else "")
                        await db.commit()
                    except Exception as pe:
                        logger.error("Failed to persist streaming messages to PostgreSQL", error=str(pe))

                yield f"data: {json.dumps(item)}\n\n"

        except Exception as e:
            logger.error("Streaming query failed", error=str(e))
            yield f"data: {json.dumps({'type': 'error', 'error': 'Query failed. See server logs for details.'})}\n\n"

    return StreamingResponse(event_generator(), media_type="text/event-stream")
