import re
from typing import List, Dict, Any, Optional
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.config import settings
from app.storage.models import DocumentChunk, Document
from app.storage.vectors import vector_index
from app.providers.ollama_provider import ollama_provider
from app.nlp.query_processor import nlp_query_processor
from app.nlp.reranker import nlp_reranker

logger = structlog.get_logger(__name__)


def _chunk_to_candidate(chunk, filename: str, cosine_score: float, fts_rank: float, match_type: str) -> Dict[str, Any]:
    """Builds the candidate dict shared by dense and sparse retrieval stages."""
    return {
        "chunk_id": chunk.id,
        "document_id": chunk.document_id,
        "filename": filename,
        "chunk_index": chunk.chunk_index,
        "chunk_type": chunk.chunk_type,
        "content": chunk.content,
        "page_number": chunk.page_number,
        "timestamp_start": chunk.timestamp_start,
        "timestamp_end": chunk.timestamp_end,
        "metadata": chunk.metadata_json or {},
        "cosine_score": cosine_score,
        "fts_rank": fts_rank,
        "match_type": match_type,
    }


def _to_fts5_query(tsquery_string: Optional[str]) -> Optional[str]:
    """Converts the NLP processor's 'a:* | b:*' boolean string into an FTS5 prefix-OR query."""
    if not tsquery_string:
        return None
    terms = []
    for part in tsquery_string.split("|"):
        term = re.sub(r"[^A-Za-z0-9]", "", part.replace(":*", ""))
        if term:
            terms.append(f'"{term}"*')
    return " OR ".join(terms) or None


class HybridSearchEngine:
    """NLP-powered hybrid search engine running entirely on an embedded SQLite file:
    1. NLP query analysis: NLTK stopwords, contraction expansion, intent classification, entity detection.
    2. Dense search: in-memory cosine similarity over float32 embeddings (numpy).
    3. Sparse search: SQLite FTS5 (bm25) keyword search.
    4. Reciprocal Rank Fusion of dense and sparse ranks.
    5. NLP reranking: BM25Okapi + TF-IDF cosine + entity boosting.
    """

    async def _fetch_chunks(self, db: AsyncSession, chunk_ids: List[str]) -> Dict[str, Any]:
        if not chunk_ids:
            return {}
        stmt = (
            select(DocumentChunk, Document.filename)
            .join(Document, DocumentChunk.document_id == Document.id)
            .where(DocumentChunk.id.in_(chunk_ids))
        )
        return {c.id: (c, fn) for c, fn in (await db.execute(stmt)).all()}

    async def search(
        self,
        query_text: str,
        db: AsyncSession,
        top_k: int = settings.TOP_K_RETRIEVAL,
        document_id: Optional[str] = None,
        chunk_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        # 1. NLP query processing (NLTK + NER + intent)
        nlp_q = nlp_query_processor.process(query_text)
        logger.debug(
            "NLP Query Processed",
            intent=nlp_q.intent,
            entities=nlp_q.entities,
            salient=nlp_q.salient_keywords[:6],
            tsquery=nlp_q.tsquery_string
        )

        candidate_map: Dict[str, Dict[str, Any]] = {}
        dense_ranks: Dict[str, int] = {}
        sparse_ranks: Dict[str, int] = {}
        pool = top_k * 3

        # 2. Dense semantic search (numpy cosine over cached embeddings)
        query_embedding = await ollama_provider.get_embedding(nlp_q.normalized_text)
        dense_hits = await vector_index.search(db, query_embedding, pool, document_id) if query_embedding else []
        # 3. Sparse keyword search (SQLite FTS5)
        sparse_hits: List[tuple] = []
        fts_query = _to_fts5_query(nlp_q.tsquery_string)
        if fts_query:
            try:
                sql = "SELECT chunk_id, bm25(chunks_fts) AS score FROM chunks_fts WHERE chunks_fts MATCH :q"
                params: Dict[str, Any] = {"q": fts_query, "n": pool}
                if document_id:
                    sql += " AND document_id = :d"
                    params["d"] = document_id
                sql += " ORDER BY score LIMIT :n"  # bm25() is lower = better
                rows = (await db.execute(text(sql), params)).all()
                # Convert to a positive, higher-is-better score comparable to ts_rank
                sparse_hits = [(r[0], max(0.0, -float(r[1]))) for r in rows]
            except Exception as fe:
                logger.debug("Sparse FTS query skipped or failed", error=str(fe))

        chunks = await self._fetch_chunks(db, [c for c, _ in dense_hits] + [c for c, _ in sparse_hits])

        for rank, (c_id, sim) in enumerate(dense_hits):
            if c_id not in chunks:
                continue
            chunk, filename = chunks[c_id]
            if chunk_type and chunk.chunk_type != chunk_type:
                continue
            dense_ranks[c_id] = rank
            candidate_map[c_id] = _chunk_to_candidate(
                chunk, filename, cosine_score=round(max(0.0, min(1.0, sim)), 4), fts_rank=0.0, match_type="semantic"
            )

        for rank, (c_id, fts_score) in enumerate(sparse_hits):
            if c_id not in chunks:
                continue
            chunk, filename = chunks[c_id]
            if chunk_type and chunk.chunk_type != chunk_type:
                continue
            sparse_ranks[c_id] = rank
            fts_score = round(fts_score, 4)
            if c_id in candidate_map:
                candidate_map[c_id]["fts_rank"] = fts_score
                candidate_map[c_id]["match_type"] = "hybrid"
            else:
                candidate_map[c_id] = _chunk_to_candidate(
                    chunk, filename, cosine_score=0.0, fts_rank=fts_score, match_type="keyword"
                )

        if not candidate_map:
            return []

        # 4. Reciprocal Rank Fusion (RRF)
        k = 60.0  # Standard RRF constant
        fused_candidates = []

        for c_id, item in candidate_map.items():
            d_rank = dense_ranks.get(c_id)
            s_rank = sparse_ranks.get(c_id)

            rrf = 0.0
            if d_rank is not None:
                rrf += 1.0 / (k + d_rank + 1)
            if s_rank is not None:
                rrf += 1.0 / (k + s_rank + 1)

            item["rrf_score"] = round(rrf, 5)

            cosine = item["cosine_score"]
            fts = min(1.0, item["fts_rank"] / 1.5)
            if item["match_type"] == "hybrid":
                # BM25 is ~0 on small collections (IDF collapses); agreement of both retrievers is still evidence
                fts = max(fts, 0.3)

            if item["match_type"] == "hybrid":
                confidence = 0.55 * cosine + 0.35 * fts + 0.15
            elif item["match_type"] == "keyword":
                confidence = 0.5 * fts + 0.35
            else:
                confidence = cosine

            item["confidence_score"] = round(min(1.0, max(0.0, confidence)), 4)
            fused_candidates.append(item)

        # 5. Filename boost + NLP reranking (BM25Okapi + TF-IDF + entity boost)
        # If query terms match words in a document's filename (e.g. 'students' -> 'Student Details.xlsx'),
        # boost chunks from that document over incidental mentions in other files.
        query_words = set(re.findall(r"\w+", query_text.lower()))
        for item in fused_candidates:
            fn = item.get("filename", "").lower()
            clean_fn = re.sub(r"^[0-9a-f]{32}_", "", fn)
            fn_tokens = set(re.findall(r"\w+", clean_fn)) - {"pdf", "xlsx", "xls", "csv", "and", "the", "form", "file"}
            matches = sum(1 for qw in query_words if any(qw == ft or qw.rstrip("s") == ft.rstrip("s") for ft in fn_tokens if len(ft) > 3))
            if matches > 0:
                doc_boost = min(0.35, matches * 0.18)
                item["confidence_score"] = round(min(1.0, item.get("confidence_score", 0.0) + doc_boost), 4)
                if item.get("metadata", {}).get("chunk_type") == "master_directory":
                    item["confidence_score"] = round(min(1.0, item["confidence_score"] + 0.15), 4)

        reranked_results = nlp_reranker.rerank(
            query=nlp_q.normalized_text,
            candidates=fused_candidates,
            top_k=top_k,
            query_entities=nlp_q.entities
        )

        # 6. Extraction & tabular coverage expansion: when listing records, keep companion chunks
        # of the primary matching document so rows aren't truncated
        is_extraction_query = nlp_q.intent == "EXTRACTION" or any(
            kw in query_text.lower() for kw in ("all", "list", "every", "extract", "names", "emails", "roster", "students", "table")
        )

        if is_extraction_query and reranked_results:
            top_doc_id = reranked_results[0].get("document_id")
            top_doc_fn = reranked_results[0].get("filename", "")
            ranked_ids = {r["chunk_id"] for r in reranked_results}

            companion_chunks = [
                c for c in fused_candidates
                if c.get("document_id") == top_doc_id and c["chunk_id"] not in ranked_ids
            ]

            if companion_chunks and any(ext in top_doc_fn.lower() for ext in (".xlsx", ".xls", ".csv", "form", "details")):
                companion_chunks.sort(key=lambda x: x.get("chunk_index", 0))
                merged_results = [r for r in reranked_results if r.get("document_id") == top_doc_id]
                merged_results.extend(companion_chunks)
                merged_results.extend(r for r in reranked_results if r.get("document_id") != top_doc_id)
                reranked_results = merged_results[:top_k]

        logger.info(
            "NLP Hybrid search completed",
            query=query_text[:60],
            intent=nlp_q.intent,
            candidates=len(fused_candidates),
            top_k=len(reranked_results),
            top_confidence=reranked_results[0]["confidence_score"] if reranked_results else 0.0
        )
        return reranked_results


vector_search = HybridSearchEngine()
