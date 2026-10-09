import re
from typing import List, Dict, Any, Optional
from sqlalchemy import select, func, text
from sqlalchemy.ext.asyncio import AsyncSession
import structlog
from app.core.config import settings
from app.storage.models import DocumentChunk, Document
from app.providers.ollama_provider import ollama_provider
from app.nlp.query_processor import nlp_query_processor
from app.nlp.reranker import nlp_reranker

logger = structlog.get_logger(__name__)


class HybridSearchEngine:
    """Production-grade NLP-Powered Hybrid Search Engine:
    1. NLP Query Analysis: NLTK stopwords, contraction expansion, intent classification, entity detection.
    2. Dense Vector Search: pgvector cosine similarity with qwen3-embedding:4b.
    3. Sparse Keyword Search: PostgreSQL Full-Text Search ts_rank_cd with boolean to_tsquery.
    4. Reciprocal Rank Fusion (RRF): Fusion of dense and sparse ranks.
    5. NLP Reranking: rank_bm25 BM25Okapi + Scikit-Learn TF-IDF cosine similarity + entity boosting.
    """

    async def search(
        self,
        query_text: str,
        db: AsyncSession,
        top_k: int = settings.TOP_K_RETRIEVAL,
        document_id: Optional[str] = None,
        chunk_type: Optional[str] = None
    ) -> List[Dict[str, Any]]:
        # -------------------------------------------------------------
        # 1. NLP Query Processing (NLTK + NER + Intent)
        # -------------------------------------------------------------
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

        # -------------------------------------------------------------
        # 2. Dense Semantic Vector Search (pgvector)
        # -------------------------------------------------------------
        query_embedding = await ollama_provider.get_embedding(nlp_q.normalized_text)
        if query_embedding:
            distance_col = DocumentChunk.embedding.cosine_distance(query_embedding).label("distance")
            stmt_dense = (
                select(
                    DocumentChunk,
                    Document.filename,
                    distance_col
                )
                .join(Document, DocumentChunk.document_id == Document.id)
                .order_by(distance_col.asc())
                .limit(top_k * 3)
            )

            if document_id:
                stmt_dense = stmt_dense.where(DocumentChunk.document_id == document_id)
            if chunk_type:
                stmt_dense = stmt_dense.where(DocumentChunk.chunk_type == chunk_type)

            result_dense = await db.execute(stmt_dense)
            for rank, (chunk, filename, dist) in enumerate(result_dense.all()):
                cosine_sim = max(0.0, min(1.0, 1.0 - float(dist))) if dist is not None else 0.0
                c_id = chunk.id
                dense_ranks[c_id] = rank
                candidate_map[c_id] = {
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
                    "cosine_score": round(cosine_sim, 4),
                    "fts_rank": 0.0,
                    "match_type": "semantic"
                }

        # -------------------------------------------------------------
        # 3. Sparse Keyword Search (PostgreSQL Full-Text Search)
        # -------------------------------------------------------------
        if nlp_q.tsquery_string:
            try:
                fts_query_obj = func.to_tsquery("english", nlp_q.tsquery_string)
                ts_vector_col = func.to_tsvector("english", DocumentChunk.content)
                rank_col = func.ts_rank_cd(ts_vector_col, fts_query_obj).label("rank")

                stmt_sparse = (
                    select(
                        DocumentChunk,
                        Document.filename,
                        rank_col
                    )
                    .join(Document, DocumentChunk.document_id == Document.id)
                    .where(ts_vector_col.op("@@")(fts_query_obj))
                    .order_by(text("rank DESC"))
                    .limit(top_k * 3)
                )

                if document_id:
                    stmt_sparse = stmt_sparse.where(DocumentChunk.document_id == document_id)
                if chunk_type:
                    stmt_sparse = stmt_sparse.where(DocumentChunk.chunk_type == chunk_type)

                result_sparse = await db.execute(stmt_sparse)
                for rank, (chunk, filename, rank_val) in enumerate(result_sparse.all()):
                    c_id = chunk.id
                    sparse_ranks[c_id] = rank
                    fts_score = round(float(rank_val), 4)

                    if c_id in candidate_map:
                        candidate_map[c_id]["fts_rank"] = fts_score
                        candidate_map[c_id]["match_type"] = "hybrid"
                    else:
                        candidate_map[c_id] = {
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
                            "cosine_score": 0.0,
                            "fts_rank": fts_score,
                            "match_type": "keyword"
                        }
            except Exception as fe:
                logger.debug("Sparse FTS query skipped or failed", error=str(fe))

        if not candidate_map:
            return []

        # -------------------------------------------------------------
        # 4. Reciprocal Rank Fusion (RRF)
        # -------------------------------------------------------------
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
                confidence = 0.55 * cosine + 0.35 * fts + 0.15
            elif item["match_type"] == "keyword":
                confidence = 0.5 * fts + 0.35
            else:
                confidence = cosine

            item["confidence_score"] = round(min(1.0, max(0.0, confidence)), 4)
            fused_candidates.append(item)

        # -------------------------------------------------------------
        # 5. NLP Reranking: BM25Okapi + Scikit-Learn TF-IDF + Entity Boost
        # -------------------------------------------------------------
        # Document Title / Filename Matching Boost:
        # If query terms match words in a document's filename (e.g. 'students' -> 'Placement and Student Details Form.xlsx'),
        # boost candidate chunks from that document so they are prioritized over incidental mentions in other files.
        query_words = set(re.findall(r"\w+", query_text.lower()))
        for item in fused_candidates:
            fn = item.get("filename", "").lower()
            clean_fn = re.sub(r"^[0-9a-f]{32}_", "", fn)
            fn_tokens = set(re.findall(r"\w+", clean_fn)) - {"pdf", "xlsx", "xls", "csv", "and", "the", "form", "file"}
            matches = sum(1 for qw in query_words if any(qw == ft or qw.rstrip("s") == ft.rstrip("s") for ft in fn_tokens if len(ft) > 3))
            if matches > 0:
                doc_boost = min(0.35, matches * 0.18)
                item["confidence_score"] = round(min(1.0, item.get("confidence_score", 0.0) + doc_boost), 4)
                # Master directory chunk gets an extra boost for extraction
                if item.get("metadata", {}).get("chunk_type") == "master_directory":
                    item["confidence_score"] = round(min(1.0, item["confidence_score"] + 0.15), 4)

        reranked_results = nlp_reranker.rerank(
            query=nlp_q.normalized_text,
            candidates=fused_candidates,
            top_k=top_k,
            query_entities=nlp_q.entities
        )

        # -------------------------------------------------------------
        # 6. Extraction & Tabular Coverage Expansion
        # -------------------------------------------------------------
        # When extracting records/lists (e.g. 'all students', 'names and emails', 'list all')
        # ensure all companion chunks from the primary matching document are preserved so rows aren't truncated
        is_extraction_query = nlp_q.intent == "EXTRACTION" or any(
            kw in query_text.lower() for kw in ("all", "list", "every", "extract", "names", "emails", "roster", "students", "table")
        )

        if is_extraction_query and reranked_results:
            top_doc_id = reranked_results[0].get("document_id")
            top_doc_fn = reranked_results[0].get("filename", "")
            
            # Find companion chunks of the top document from fused_candidates
            companion_chunks = [
                c for c in fused_candidates 
                if c.get("document_id") == top_doc_id and c["chunk_id"] not in {r["chunk_id"] for r in reranked_results}
            ]
            
            # If the top document is a spreadsheet and has complementary chunks, bring them in sequentially
            if companion_chunks and any(ext in top_doc_fn.lower() for ext in (".xlsx", ".xls", ".csv", "form", "details")):
                companion_chunks.sort(key=lambda x: x.get("chunk_index", 0))
                merged_results = [r for r in reranked_results if r.get("document_id") == top_doc_id]
                merged_results.extend(companion_chunks)
                other_docs = [r for r in reranked_results if r.get("document_id") != top_doc_id]
                merged_results.extend(other_docs)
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
