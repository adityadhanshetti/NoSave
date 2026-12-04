"""Embedding storage + in-memory cosine search (replaces pgvector so no database server is needed).

Embeddings are stored as float32 bytes in SQLite and searched with numpy. A laptop-scale corpus
(tens of thousands of chunks) fits comfortably in RAM; the matrix is cached and rebuilt lazily
whenever documents are added or removed.
"""
from typing import Dict, List, Optional, Sequence, Tuple
import numpy as np
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


def encode_embedding(vec: Sequence[float]) -> bytes:
    return np.asarray(vec, dtype=np.float32).tobytes()


def decode_embedding(blob: bytes) -> np.ndarray:
    return np.frombuffer(blob, dtype=np.float32)


class VectorIndex:
    def __init__(self):
        self._ids: List[str] = []
        self._doc_ids: List[str] = []
        self._matrix: Optional[np.ndarray] = None  # L2-normalised, shape (n, dim)
        self._dirty = True

    def invalidate(self) -> None:
        self._dirty = True

    async def _load(self, db: AsyncSession) -> None:
        from app.storage.models import DocumentChunk
        rows = (await db.execute(
            select(DocumentChunk.id, DocumentChunk.document_id, DocumentChunk.embedding)
            .where(DocumentChunk.embedding.is_not(None))
        )).all()
        ids, docs, vecs, dim = [], [], [], None
        for cid, did, blob in rows:
            v = decode_embedding(blob)
            dim = dim or v.shape[0]
            if v.shape[0] != dim:  # embedding model changed mid-corpus: skip stale vectors
                continue
            ids.append(cid)
            docs.append(did)
            vecs.append(v)
        if vecs:
            m = np.vstack(vecs).astype(np.float32)
            norms = np.linalg.norm(m, axis=1, keepdims=True)
            norms[norms == 0] = 1.0
            self._matrix = m / norms
        else:
            self._matrix = None
        self._ids, self._doc_ids, self._dirty = ids, docs, False

    async def search(
        self, db: AsyncSession, query_vec: Sequence[float], top_k: int, document_id: Optional[str] = None
    ) -> List[Tuple[str, float]]:
        """Returns [(chunk_id, cosine_similarity)] best first."""
        if self._dirty:
            await self._load(db)
        if self._matrix is None or not len(query_vec):
            return []
        q = np.asarray(query_vec, dtype=np.float32)
        if q.shape[0] != self._matrix.shape[1]:
            return []
        n = np.linalg.norm(q)
        if n == 0:
            return []
        scores = self._matrix @ (q / n)
        if document_id:
            mask = np.fromiter((d == document_id for d in self._doc_ids), dtype=bool, count=len(self._doc_ids))
            scores = np.where(mask, scores, -1.0)
        k = min(top_k, len(scores))
        top = np.argpartition(-scores, k - 1)[:k]
        top = top[np.argsort(-scores[top])]
        return [(self._ids[i], float(scores[i])) for i in top if scores[i] > -1.0]


vector_index = VectorIndex()
