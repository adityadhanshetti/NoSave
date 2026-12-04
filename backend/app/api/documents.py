from typing import List, Dict, Any
from pathlib import Path
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select, text
from app.storage.vectors import vector_index
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload
import structlog
from app.core.database import get_db
from app.storage.models import Document, DocumentChunk

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/documents", tags=["Documents"])


@router.get("", response_model=List[Dict[str, Any]])
async def list_documents(
    limit: int = Query(200, ge=1, le=500),
    offset: int = Query(0, ge=0),
    db: AsyncSession = Depends(get_db)
):
    """List ingested documents and their status (paginated)."""
    stmt = select(Document).order_by(Document.created_at.desc()).limit(limit).offset(offset)
    result = await db.execute(stmt)
    docs = result.scalars().all()
    
    return [
        {
            "id": d.id,
            "filename": d.filename,
            "file_type": d.file_type,
            "mime_type": d.mime_type,
            "file_size_bytes": d.file_size_bytes,
            "status": d.status,
            "chunks_count": d.metadata_json.get("chunks_count", 0) if d.metadata_json else 0,
            "created_at": d.created_at.isoformat() if d.created_at else None
        }
        for d in docs
    ]


@router.get("/{document_id}")
async def get_document(document_id: str, db: AsyncSession = Depends(get_db)):
    """Get document details along with its indexed chunks."""
    stmt = select(Document).options(selectinload(Document.chunks)).where(Document.id == document_id)
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    return {
        "id": doc.id,
        "filename": doc.filename,
        "file_type": doc.file_type,
        "mime_type": doc.mime_type,
        "status": doc.status,
        "chunks": [
            {
                "chunk_id": c.id,
                "chunk_index": c.chunk_index,
                "chunk_type": c.chunk_type,
                "content": c.content,
                "page_number": c.page_number,
                "timestamp_start": c.timestamp_start,
                "timestamp_end": c.timestamp_end,
                "metadata": c.metadata_json
            }
            for c in doc.chunks
        ]
    }


@router.delete("/{document_id}")
async def delete_document(document_id: str, db: AsyncSession = Depends(get_db)):
    """Delete a document and all associated vector chunks from PostgreSQL."""
    stmt = select(Document).where(Document.id == document_id)
    result = await db.execute(stmt)
    doc = result.scalar_one_or_none()

    if not doc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found")

    # Remove file from disk
    if doc.file_path:
        Path(doc.file_path).unlink(missing_ok=True)

    await db.execute(text("DELETE FROM chunks_fts WHERE document_id = :d"), {"d": document_id})
    await db.delete(doc)
    await db.commit()
    vector_index.invalidate()

    return {"success": True, "message": f"Document {document_id} and associated vectors deleted."}
