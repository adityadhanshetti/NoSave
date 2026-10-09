"""NLP Entity Extraction and Statistical Keyphrase Extraction.
Leverages:
- NLTK stopwords and tokenization
- Scikit-learn TfidfVectorizer with sublinear term-frequency scaling and n-gram extraction (1, 2)
- Regex entity extractors for course codes, IDs, emails, dates, and capitalized phrases
"""

import re
from typing import List, Dict, Set, Any
import structlog
from nltk.corpus import stopwords as nltk_stopwords
from sklearn.feature_extraction.text import TfidfVectorizer
from app.nlp.stemmer import normalize_token
from app.nlp.tokenizers import tokenize_words, split_sentences

logger = structlog.get_logger(__name__)

# Load NLTK stopwords and enrich with document-specific filler words
try:
    ENGLISH_STOPWORDS: Set[str] = set(nltk_stopwords.words("english"))
except Exception:
    ENGLISH_STOPWORDS = {
        "a", "about", "above", "after", "again", "against", "all", "am", "an", "and",
        "any", "are", "as", "at", "be", "because", "been", "before", "being", "below",
        "between", "both", "but", "by", "can", "did", "do", "does", "doing", "don't",
        "down", "during", "each", "few", "for", "from", "further", "had", "has", "have",
        "having", "he", "her", "here", "hers", "herself", "him", "himself", "his", "how",
        "i", "if", "in", "into", "is", "it", "its", "itself", "just", "me", "more", "most",
        "my", "myself", "no", "nor", "not", "now", "of", "off", "on", "once", "only", "or",
        "other", "our", "ours", "ourselves", "out", "over", "own", "s", "same", "she",
        "should", "so", "some", "such", "t", "than", "that", "the", "their", "theirs",
        "them", "themselves", "then", "there", "these", "they", "this", "those", "through",
        "to", "too", "under", "until", "up", "very", "was", "we", "were", "what", "when",
        "where", "which", "while", "who", "whom", "why", "will", "with", "you", "your", "yours"
    }

DOMAIN_STOPWORDS: Set[str] = {
    "page", "section", "table", "row", "column", "figure", "fig", "sheet",
    "tell", "give", "show", "find", "extract", "provide", "please", "summary"
}

ALL_STOPWORDS: Set[str] = ENGLISH_STOPWORDS.union(DOMAIN_STOPWORDS)

# Regex Entity Patterns
EMAIL_REGEX = re.compile(r"\b[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Z|a-z]{2,}\b")
CODE_REGEX = re.compile(r"\b[A-Z]{2,5}[-_]?\d{3,5}[A-Z]?\b")  # e.g. SC4366, CS101
ID_REGEX = re.compile(r"\b\d{1,2}[A-Z]{2,4}\d{2,5}\b")        # e.g. 21BCE1024, 1MS19CS001
DATE_REGEX = re.compile(r"\b(?:\d{1,2}[/-]\d{1,2}[/-]\d{2,4}|(?:19|20)\d{2})\b")
CAPITALIZED_PHRASE_REGEX = re.compile(r"\b[A-Z][a-zA-Z0-9]*(?:\s+[A-Z][a-zA-Z0-9]*)+\b")


def extract_entities(text: str) -> Dict[str, List[str]]:
    """Extracts typed entities (codes, IDs, emails, dates, capitalized titles)."""
    if not text:
        return {"codes": [], "ids": [], "emails": [], "dates": [], "named_phrases": []}

    entities: Dict[str, List[str]] = {
        "codes": list(set(CODE_REGEX.findall(text))),
        "ids": list(set(ID_REGEX.findall(text))),
        "emails": list(set(EMAIL_REGEX.findall(text))),
        "dates": list(set(DATE_REGEX.findall(text))),
        "named_phrases": []
    }

    raw_caps = CAPITALIZED_PHRASE_REGEX.findall(text)
    filtered_caps = set()
    for cap in raw_caps:
        words = cap.split()
        if len(words) <= 5 and not all(w.lower() in ALL_STOPWORDS for w in words):
            filtered_caps.add(cap)

    entities["named_phrases"] = list(filtered_caps)[:10]
    return entities


def extract_keywords_tfidf(text: str, max_keywords: int = 8) -> List[str]:
    """Extracts top statistical keyphrases and unigrams using Scikit-Learn TfidfVectorizer."""
    if not text or len(text.strip()) < 20:
        return []

    try:
        # Use sentence list as pseudo-documents to compute intra-document TF-IDF
        sentences = split_sentences(text)
        if len(sentences) < 2:
            sentences = [s.strip() for s in text.split("\n") if len(s.strip()) > 10]
        if not sentences:
            sentences = [text]

        vectorizer = TfidfVectorizer(
            stop_words=list(ALL_STOPWORDS),
            ngram_range=(1, 2),
            max_features=50,
            sublinear_tf=True
        )

        tfidf_matrix = vectorizer.fit_transform(sentences)
        feature_names = vectorizer.get_feature_names_out()

        # Sum TF-IDF scores across sentences
        scores = tfidf_matrix.sum(axis=0).A1
        scored_features = sorted(zip(feature_names, scores), key=lambda x: x[1], reverse=True)

        keywords = []
        for feat, score in scored_features:
            # Filter pure digits or single char
            if len(feat) > 2 and not feat.isdigit():
                keywords.append(feat)
                if len(keywords) >= max_keywords:
                    break
        return keywords
    except Exception as e:
        logger.debug("TF-IDF extraction fallback", error=str(e))
        words = [w.lower() for w in tokenize_words(text) if w.lower() not in ALL_STOPWORDS and len(w) > 2]
        return list(dict.fromkeys(words))[:max_keywords]


def extract_chunk_nlp_features(text: str) -> Dict[str, Any]:
    """Generates complete NLP feature dictionary for document chunks."""
    entities = extract_entities(text)
    keywords = extract_keywords_tfidf(text, max_keywords=8)
    words = tokenize_words(text)
    sentences = split_sentences(text)

    # All salient search terms: entities + keywords
    salient_terms = set(keywords)
    salient_terms.update(entities.get("codes", []))
    salient_terms.update(entities.get("ids", []))
    salient_terms.update([p.lower() for p in entities.get("named_phrases", [])])

    return {
        "entities": entities,
        "keywords": keywords,
        "salient_terms": list(salient_terms)[:15],
        "word_count": len(words),
        "sentence_count": len(sentences),
    }
