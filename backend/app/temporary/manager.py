"""Isolated in-memory and ephemeral directory manager for Temporary Chat sessions.
Guarantees 100% isolation from PostgreSQL, long-term memory, and permanent storage.
"""

import os
import shutil
import uuid
import secrets
import asyncio
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, List, Any, Optional
import numpy as np
import structlog
from app.core.config import settings

logger = structlog.get_logger(__name__)


def compute_cosine_similarity(vec1: List[float], vec2: List[float]) -> float:
    """Calculates cosine similarity between two float vectors."""
    if not vec1 or not vec2 or len(vec1) != len(vec2):
        return 0.0
    v1 = np.array(vec1, dtype=np.float32)
    v2 = np.array(vec2, dtype=np.float32)
    dot = np.dot(v1, v2)
    norm1 = np.linalg.norm(v1)
    norm2 = np.linalg.norm(v2)
    if norm1 == 0.0 or norm2 == 0.0:
        return 0.0
    return float(dot / (norm1 * norm2))


class TemporaryDocument:
    """Ephemeral document stored only in temporary session scope."""

    def __init__(
        self,
        doc_id: str,
        filename: str,
        file_type: str,
        file_path: Path,
        file_size_bytes: int,
        chunks: List[Dict[str, Any]]
    ):
        self.id = doc_id
        self.filename = filename
        self.file_type = file_type
        self.file_path = file_path
        self.file_size_bytes = file_size_bytes
        self.chunks = chunks
        self.created_at = datetime.now(timezone.utc)

    def to_dict(self) -> Dict[str, Any]:
        return {
            "id": self.id,
            "filename": self.filename,
            "file_type": self.file_type,
            "file_size_bytes": self.file_size_bytes,
            "chunks_count": len(self.chunks),
            "created_at": self.created_at.isoformat(),
            "temporary": True
        }


class TemporarySession:
    """Isolated temporary conversation session with in-memory state and ephemeral directory."""

    def __init__(
        self,
        session_id: str,
        session_token: str,
        ttl_minutes: int,
        temp_dir: Path
    ):
        self.session_id = session_id
        self.session_token = session_token
        self.ttl_minutes = ttl_minutes
        self.temp_dir = temp_dir
        self.created_at = datetime.now(timezone.utc)
        self.last_accessed_at = datetime.now(timezone.utc)
        self.messages: List[Dict[str, Any]] = []
        self.documents: Dict[str, TemporaryDocument] = {}
        self.is_active = True

        # Ensure isolated temporary directory exists
        self.temp_dir.mkdir(parents=True, exist_ok=True)

    def touch(self):
        """Updates last accessed timestamp to renew TTL."""
        self.last_accessed_at = datetime.now(timezone.utc)

    def is_expired(self) -> bool:
        """Checks if session exceeded inactivity TTL."""
        if not self.is_active:
            return True
        cutoff = datetime.now(timezone.utc) - timedelta(minutes=self.ttl_minutes)
        return self.last_accessed_at < cutoff

    def expires_at(self) -> datetime:
        return self.last_accessed_at + timedelta(minutes=self.ttl_minutes)

    def add_message(
        self,
        role: str,
        content: str,
        route: Optional[str] = None,
        latency: Optional[float] = None,
        sources: Optional[List[Dict[str, Any]]] = None,
        context_window: Optional[Dict[str, Any]] = None,
        confidence: Optional[float] = None,
        image_url: Optional[str] = None,
        modality: str = "text"
    ) -> Dict[str, Any]:
        """Appends a conversational turn strictly in-memory."""
        self.touch()
        msg_id = f"tmsg_{uuid.uuid4().hex[:12]}"
        now = datetime.now(timezone.utc)
        msg = {
            "id": msg_id,
            "role": role,
            "content": content,
            "route": route,
            "latency": latency,
            "sources": sources or [],
            "context_window": context_window or {},
            "confidence": confidence,
            "image_url": image_url,
            "modality": modality,
            "created_at": now.isoformat(),
            "timestamp": now.strftime("%H:%M"),
            "temporary": True
        }
        self.messages.append(msg)
        return msg

    def get_history(self) -> List[Dict[str, str]]:
        """Returns standard chat history for LLM prompting."""
        self.touch()
        return [
            {"role": m["role"], "content": m["content"]}
            for m in self.messages
            if m.get("role") in ("user", "assistant") and m.get("content")
        ]

    def add_document(self, doc: TemporaryDocument):
        """Registers a temporary document in-memory."""
        self.touch()
        self.documents[doc.id] = doc

    def search_temporary_chunks(
        self,
        query_embedding: List[float],
        top_k: int = 5
    ) -> List[Dict[str, Any]]:
        """In-memory cosine similarity search over temporary documents."""
        self.touch()
        if not query_embedding or not self.documents:
            return []

        scored_chunks: List[Dict[str, Any]] = []

        for doc in self.documents.values():
            for c in doc.chunks:
                emb = c.get("embedding")
                if not emb:
                    continue
                score = compute_cosine_similarity(query_embedding, emb)
                chunk_id = c.get("id") or f"temp_{doc.id}_{c.get('chunk_index', 0)}"
                scored_chunks.append({
                    "id": chunk_id,
                    "chunk_id": chunk_id,
                    "document_id": doc.id,
                    "filename": doc.filename,
                    "chunk_index": c.get("chunk_index", 0),
                    "chunk_type": c.get("chunk_type", "table" if doc.file_type == "spreadsheet" else "text"),
                    "content": c.get("content", ""),
                    "page_number": c.get("page_number", 1),
                    "metadata": c.get("metadata", {}),
                    "cosine_score": round(max(0.0, min(1.0, score)), 4),
                    "confidence_score": round(max(0.0, min(1.0, score)), 4),
                    "match_type": "temporary_document"
                })

        scored_chunks.sort(key=lambda x: x["cosine_score"], reverse=True)
        return scored_chunks[:top_k]

    def cleanup(self):
        """Purges all in-memory data and deletes the isolated directory on disk."""
        self.is_active = False
        self.messages.clear()
        self.documents.clear()

        if self.temp_dir.exists():
            try:
                shutil.rmtree(self.temp_dir, ignore_errors=True)
                logger.info("Purged temporary chat directory", session_id=self.session_id, path=str(self.temp_dir))
            except Exception as e:
                logger.error("Failed to delete temporary chat directory", session_id=self.session_id, error=str(e))

    def to_summary(self) -> Dict[str, Any]:
        return {
            "id": self.session_id,
            "title": "Temporary Chat",
            "temporary": True,
            "created_at": self.created_at.isoformat(),
            "last_accessed_at": self.last_accessed_at.isoformat(),
            "expires_at": self.expires_at().isoformat(),
            "ttl_minutes": self.ttl_minutes,
            "message_count": len(self.messages),
            "documents_count": len(self.documents),
            "is_active": self.is_active
        }


class TemporarySessionManager:
    """Central registry and life-cycle manager for all temporary chat sessions."""

    def __init__(self, base_temp_dir: str = settings.TEMP_SESSIONS_DIR, default_ttl_minutes: int = settings.TEMPORARY_SESSION_TTL_MINUTES):
        self.base_temp_dir = Path(base_temp_dir)
        self.default_ttl_minutes = default_ttl_minutes
        self._sessions: Dict[str, TemporarySession] = {}
        self._lock = asyncio.Lock()

        # Ensure base temp root exists
        self.base_temp_dir.mkdir(parents=True, exist_ok=True)

    async def create_session(self, ttl_minutes: Optional[int] = None) -> TemporarySession:
        """Creates a completely isolated temporary session."""
        async with self._lock:
            session_id = f"temp_{uuid.uuid4().hex}"
            session_token = secrets.token_hex(24)
            ttl = ttl_minutes if ttl_minutes and ttl_minutes > 0 else self.default_ttl_minutes
            temp_dir = self.base_temp_dir / session_id

            session = TemporarySession(
                session_id=session_id,
                session_token=session_token,
                ttl_minutes=ttl,
                temp_dir=temp_dir
            )
            self._sessions[session_id] = session

            logger.info("Created temporary chat session", session_id=session_id, ttl_minutes=ttl)
            return session

    async def has_session(self, session_id: str) -> bool:
        """Returns True if a session with this ID exists, regardless of token."""
        async with self._lock:
            return session_id in self._sessions

    async def get_session(
        self,
        session_id: str,
        token: Optional[str] = None
    ) -> Optional[TemporarySession]:
        """Retrieves an active temporary session, validating token and TTL."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                return None

            # Token isolation check if token is provided
            if token and not secrets.compare_digest(session.session_token, token):
                logger.warning("Unauthorized access attempt to temporary session", session_id=session_id)
                return None

            # Check expiration
            if session.is_expired():
                logger.info("Temporary chat session expired upon access", session_id=session_id)
                session.cleanup()
                self._sessions.pop(session_id, None)
                return None

            session.touch()
            return session

    async def delete_session(
        self,
        session_id: str,
        token: Optional[str] = None
    ) -> bool:
        """Explicitly deletes a temporary session and burns all memory and disk artifacts."""
        async with self._lock:
            session = self._sessions.get(session_id)
            if not session:
                # Still ensure disk directory is removed if orphaned
                orphan_dir = self.base_temp_dir / session_id
                if orphan_dir.exists():
                    shutil.rmtree(orphan_dir, ignore_errors=True)
                return False

            if token and not secrets.compare_digest(session.session_token, token):
                logger.warning("Unauthorized delete attempt on temporary session", session_id=session_id)
                return False

            session.cleanup()
            self._sessions.pop(session_id, None)
            logger.info("Explicitly ended and purged temporary chat session", session_id=session_id)
            return True

    async def cleanup_expired_sessions(self) -> int:
        """Periodically purges abandoned/expired temporary sessions."""
        async with self._lock:
            expired_ids = [
                sid for sid, s in self._sessions.items()
                if s.is_expired()
            ]
            for sid in expired_ids:
                s = self._sessions.pop(sid, None)
                if s:
                    s.cleanup()
                    logger.info("Purged expired temporary chat session", session_id=sid)

            return len(expired_ids)

    def cleanup_orphaned_directories(self) -> int:
        """Startup/Crash cleanup: wipes all orphaned temporary directories left from past crashes."""
        purged = 0
        if not self.base_temp_dir.exists():
            return 0

        active_ids = set(self._sessions.keys())
        try:
            for item in self.base_temp_dir.iterdir():
                if item.is_dir() and item.name not in active_ids:
                    try:
                        shutil.rmtree(item, ignore_errors=True)
                        purged += 1
                        logger.info("Cleaned orphaned temporary session directory", path=str(item))
                    except Exception as err:
                        logger.error("Failed to delete orphaned directory", path=str(item), error=str(err))
        except Exception as e:
            logger.error("Error scanning temporary sessions root directory", error=str(e))

        return purged

    def cleanup_all(self):
        """Server shutdown hook: cleanly deletes every active temporary session and directory."""
        for s in list(self._sessions.values()):
            try:
                s.cleanup()
            except Exception:
                pass
        self._sessions.clear()
        if self.base_temp_dir.exists():
            try:
                shutil.rmtree(self.base_temp_dir, ignore_errors=True)
            except Exception:
                pass


temporary_session_manager = TemporarySessionManager()
