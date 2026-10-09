"""Natural Language Processing (NLP) Package for NOSave.
Leverages popular Python libraries:
- NLTK: tokenization, lemmatization, stemming, stopwords, n-grams
- Scikit-Learn: TfidfVectorizer, cosine_similarity
- rank_bm25: BM25Okapi scoring
"""

from app.nlp.normalizer import normalize_text, clean_ligatures, expand_contractions
from app.nlp.stemmer import stem_word, lemmatize_word, normalize_token
from app.nlp.tokenizers import split_sentences, tokenize_words, generate_ngrams, chunk_by_sentences
from app.nlp.entity_extractor import extract_entities, extract_keywords_tfidf, extract_chunk_nlp_features, ALL_STOPWORDS
from app.nlp.query_processor import nlp_query_processor, NLPQuery
from app.nlp.reranker import nlp_reranker

__all__ = [
    "normalize_text",
    "clean_ligatures",
    "expand_contractions",
    "stem_word",
    "lemmatize_word",
    "normalize_token",
    "split_sentences",
    "tokenize_words",
    "generate_ngrams",
    "chunk_by_sentences",
    "extract_entities",
    "extract_keywords_tfidf",
    "extract_chunk_nlp_features",
    "ALL_STOPWORDS",
    "nlp_query_processor",
    "NLPQuery",
    "nlp_reranker",
]
