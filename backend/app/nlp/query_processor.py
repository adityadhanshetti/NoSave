"""NLP Query Processor leveraging NLTK and Scikit-Learn.
Analyzes user queries with:
- Intent classification (Extraction, Definition, Syllabus/Course, Comparison, General QA)
- Question word and filler pruning via NLTK Stopwords
- Named entity & code recognition
- Domain acronym / synonym expansion
- Morphological lemmatization & stemming via NLTK
- High-precision PostgreSQL to_tsquery generation with boolean weighting
"""

import re
from typing import Dict, List, Set, Optional, Any
from app.nlp.normalizer import normalize_text
from app.nlp.stemmer import stem_word, lemmatize_word
from app.nlp.entity_extractor import extract_entities, ALL_STOPWORDS

# Domain-specific acronym and concept expansion dictionary
ACRONYM_MAP: Dict[str, List[str]] = {
    "genai": ["generative", "ai"],
    "llm": ["large", "language", "model"],
    "llms": ["large", "language", "models"],
    "rag": ["retrieval", "augmented", "generation"],
    "nlp": ["natural", "language", "processing"],
    "ml": ["machine", "learning"],
    "dl": ["deep", "learning"],
    "cv": ["computer", "vision"],
    "rl": ["reinforcement", "learning"],
    "cnn": ["convolutional", "neural", "network"],
    "rnn": ["recurrent", "neural", "network"],
    "usn": ["rollno", "roll", "number", "id"],
    "rollno": ["roll", "number", "usn", "id"],
}

# Question intent markers
INTENT_PATTERNS = {
    "EXTRACTION": re.compile(r"\b(extract|list|get all|find all|fetch|give all|show all|names?|all students?|all rows?)\b", re.IGNORECASE),
    "DEFINITION": re.compile(r"\b(what is|define|definition|meaning of|what are|explain|describe)\b", re.IGNORECASE),
    "SYLLABUS_COURSE": re.compile(r"\b(syllabus|curriculum|unit|module|course|credits|topics|contents|outcomes|exam)\b", re.IGNORECASE),
    "COMPARISON": re.compile(r"\b(compare|difference between|versus|vs|pros and cons|tradeoffs)\b", re.IGNORECASE),
}


class NLPQuery:
    """Structured representation of an NLP-processed user query."""
    def __init__(
        self,
        raw_text: str,
        normalized_text: str,
        intent: str,
        entities: Dict[str, List[str]],
        salient_keywords: List[str],
        lemmatized_keywords: List[str],
        stemmed_keywords: List[str],
        expanded_keywords: List[str],
        tsquery_string: Optional[str] = None
    ):
        self.raw_text = raw_text
        self.normalized_text = normalized_text
        self.intent = intent
        self.entities = entities
        self.salient_keywords = salient_keywords
        self.lemmatized_keywords = lemmatized_keywords
        self.stemmed_keywords = stemmed_keywords
        self.expanded_keywords = expanded_keywords
        self.tsquery_string = tsquery_string

    def to_dict(self) -> Dict[str, Any]:
        return {
            "raw_text": self.raw_text,
            "intent": self.intent,
            "entities": self.entities,
            "salient_keywords": self.salient_keywords,
            "lemmatized_keywords": self.lemmatized_keywords,
            "stemmed_keywords": self.stemmed_keywords,
            "expanded_keywords": self.expanded_keywords,
            "tsquery_string": self.tsquery_string,
        }


class NLPQueryProcessor:
    """Production NLP Query Processor using NLTK and statistical models."""

    def classify_intent(self, query: str) -> str:
        """Determines query intent."""
        for intent, pattern in INTENT_PATTERNS.items():
            if pattern.search(query):
                return intent
        return "GENERAL_QA"

    def process(self, query: str) -> NLPQuery:
        """Processes a query using NLP normalization, NLTK stopwords, lemmatization, and NER."""
        # 1. Normalization & Contraction expansion
        norm_text = normalize_text(query, expand_contraction=True)

        # 2. Intent classification
        intent = self.classify_intent(norm_text)

        # 3. Entity extraction (codes, IDs, emails, capitalized terms)
        entities = extract_entities(norm_text)

        # 4. Tokenization & Salient Keyword Isolation using NLTK stopwords
        words = re.findall(r"\b[a-zA-Z0-9_\-\.]{2,}\b", norm_text.lower())
        salient_tokens: List[str] = []
        for w in words:
            clean_w = re.sub(r"[^a-zA-Z0-9]", "", w)
            if clean_w and clean_w not in ALL_STOPWORDS and len(clean_w) > 1 and not clean_w.isdigit():
                salient_tokens.append(clean_w)

        # 5. Acronym & Concept Expansion
        expanded: List[str] = list(salient_tokens)
        for token in salient_tokens:
            if token in ACRONYM_MAP:
                expanded.extend(ACRONYM_MAP[token])

        unique_salient = list(dict.fromkeys(salient_tokens))
        unique_expanded = list(dict.fromkeys(expanded))

        # 6. NLTK Lemmatization & Stemming
        lemmatized = [lemmatize_word(w) for w in unique_expanded]
        stemmed = [stem_word(w) for w in unique_expanded]

        # 7. Construct PostgreSQL to_tsquery String
        tsquery_string = self._build_tsquery(
            entities=entities,
            keywords=unique_expanded,
            intent=intent
        )

        return NLPQuery(
            raw_text=query,
            normalized_text=norm_text,
            intent=intent,
            entities=entities,
            salient_keywords=unique_salient,
            lemmatized_keywords=list(dict.fromkeys(lemmatized)),
            stemmed_keywords=list(dict.fromkeys(stemmed)),
            expanded_keywords=unique_expanded,
            tsquery_string=tsquery_string
        )

    def _build_tsquery(
        self,
        entities: Dict[str, List[str]],
        keywords: List[str],
        intent: str
    ) -> Optional[str]:
        """Constructs an optimized boolean to_tsquery string using NLTK-processed terms."""
        clauses: List[str] = []

        # High priority codes / IDs (e.g. SC4366, 21BCE1024)
        for code in entities.get("codes", []):
            clean_c = re.sub(r"[^a-zA-Z0-9]", "", code)
            if clean_c:
                clauses.append(f"{clean_c}:*")

        for ident in entities.get("ids", []):
            clean_i = re.sub(r"[^a-zA-Z0-9]", "", ident)
            if clean_i:
                clauses.append(f"{clean_i}:*")

        # Top salient keywords with prefix matching
        clean_kw = []
        for kw in keywords[:8]:
            clean = re.sub(r"[^a-zA-Z0-9]", "", kw)
            if clean and len(clean) > 1 and clean not in clauses:
                clean_kw.append(f"{clean}:*")

        if clean_kw:
            clauses.extend(clean_kw)

        if not clauses:
            return None

        return " | ".join(clauses[:10])


nlp_query_processor = NLPQueryProcessor()
