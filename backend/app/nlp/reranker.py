"""NLP Candidate Reranking using rank_bm25 and Scikit-Learn.
Combines:
1. BM25Okapi scoring across candidate chunk contents
2. TF-IDF Cosine Similarity via Scikit-Learn
3. Exact Named Entity & Code match boosting
"""

from typing import List, Dict, Any
import numpy as np
import structlog
from rank_bm25 import BM25Okapi
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics.pairwise import cosine_similarity
from app.nlp.tokenizers import tokenize_words
from app.nlp.entity_extractor import ALL_STOPWORDS

logger = structlog.get_logger(__name__)


class NLPReranker:
    """Reranks retrieved candidate chunks using BM25, TF-IDF, and exact entity bonuses."""

    def rerank(
        self,
        query: str,
        candidates: List[Dict[str, Any]],
        top_k: int = 10,
        query_entities: Dict[str, List[str]] = None
    ) -> List[Dict[str, Any]]:
        """Reranks candidates using BM25Okapi + TF-IDF + Entity boosts."""
        if not candidates:
            return []

        query_tokens = [
            w for w in tokenize_words(query)
            if w not in ALL_STOPWORDS and len(w) > 1
        ]
        if not query_tokens:
            query_tokens = tokenize_words(query)

        # -------------------------------------------------------------
        # 1. BM25Okapi Scoring (rank_bm25)
        # -------------------------------------------------------------
        corpus_tokenized = []
        for c in candidates:
            text = c.get("content", "")
            tokens = tokenize_words(text)
            corpus_tokenized.append(tokens if tokens else ["empty"])

        bm25_scores = [0.0] * len(candidates)
        try:
            bm25 = BM25Okapi(corpus_tokenized)
            raw_bm25 = bm25.get_scores(query_tokens)
            max_bm25 = max(raw_bm25) if len(raw_bm25) > 0 and max(raw_bm25) > 0 else 1.0
            bm25_scores = [float(s / max_bm25) for s in raw_bm25]
        except Exception as e:
            logger.debug("BM25 scoring skipped", error=str(e))

        # -------------------------------------------------------------
        # 2. TF-IDF Cosine Similarity (Scikit-Learn)
        # -------------------------------------------------------------
        tfidf_scores = [0.0] * len(candidates)
        try:
            corpus_texts = [c.get("content", "") for c in candidates]
            all_texts = [query] + corpus_texts
            vectorizer = TfidfVectorizer(
                stop_words=list(ALL_STOPWORDS),
                ngram_range=(1, 2),
                sublinear_tf=True
            )
            tfidf_mat = vectorizer.fit_transform(all_texts)
            q_vec = tfidf_mat[0:1]
            doc_vecs = tfidf_mat[1:]
            cos_sims = cosine_similarity(q_vec, doc_vecs)[0]
            tfidf_scores = [float(s) for s in cos_sims]
        except Exception as e:
            logger.debug("TF-IDF similarity skipped", error=str(e))

        # -------------------------------------------------------------
        # 3. Entity & Identifier Match Bonus
        # -------------------------------------------------------------
        target_codes = set(query_entities.get("codes", [])) if query_entities else set()
        target_ids = set(query_entities.get("ids", [])) if query_entities else set()
        target_phrases = [p.lower() for p in (query_entities.get("named_phrases", []) if query_entities else [])]

        for idx, item in enumerate(candidates):
            content_lower = item.get("content", "").lower()
            bm25_val = bm25_scores[idx]
            tfidf_val = tfidf_scores[idx]

            # Entity match bonus
            entity_bonus = 0.0
            for code in target_codes:
                if code.lower() in content_lower:
                    entity_bonus += 0.25
            for ident in target_ids:
                if ident.lower() in content_lower:
                    entity_bonus += 0.25
            for phrase in target_phrases:
                if phrase in content_lower:
                    entity_bonus += 0.15

            entity_bonus = min(0.35, entity_bonus)

            # Blend with existing candidate scores
            existing_conf = item.get("confidence_score", 0.0)
            existing_cosine = item.get("cosine_score", 0.0)

            # NLP Composite Score:
            # 35% Vector Cosine + 30% BM25 + 20% TF-IDF + 15% Entity Bonus
            nlp_composite = (
                0.35 * existing_cosine
                + 0.30 * bm25_val
                + 0.20 * tfidf_val
                + entity_bonus
            )

            # Updated confidence
            final_conf = max(existing_conf, min(1.0, nlp_composite))

            item["bm25_score"] = round(bm25_val, 4)
            item["tfidf_score"] = round(tfidf_val, 4)
            item["entity_bonus"] = round(entity_bonus, 4)
            item["confidence_score"] = round(final_conf, 4)

        # Sort by updated confidence descending
        candidates.sort(key=lambda x: (x.get("confidence_score", 0), x.get("bm25_score", 0)), reverse=True)
        return candidates[:top_k]


nlp_reranker = NLPReranker()
