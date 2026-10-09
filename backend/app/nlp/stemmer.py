"""NLP Lemmatization and Stemming using NLTK.
Leverages industry-standard NLTK WordNetLemmatizer and PorterStemmer.
"""

import structlog
from nltk.stem import PorterStemmer, WordNetLemmatizer
from nltk.corpus import wordnet

logger = structlog.get_logger(__name__)

_stemmer = PorterStemmer()
_lemmatizer = WordNetLemmatizer()


def stem_word(word: str) -> str:
    """Reduces a word to its stem using NLTK PorterStemmer."""
    if not word:
        return ""
    return _stemmer.stem(word.lower().strip())


def lemmatize_word(word: str, pos: str = "n") -> str:
    """Reduces a word to its root lemma using NLTK WordNetLemmatizer.
    pos can be 'n' (noun), 'v' (verb), 'a' (adjective), 'r' (adverb).
    """
    if not word:
        return ""
    try:
        return _lemmatizer.lemmatize(word.lower().strip(), pos=pos)
    except Exception:
        return word.lower().strip()


def normalize_token(word: str) -> str:
    """Applies both lemmatization (noun + verb) and stemming for robust matching."""
    w = word.lower().strip()
    # Try noun lemmatization then verb
    lemma_n = _lemmatizer.lemmatize(w, pos=wordnet.NOUN)
    lemma_v = _lemmatizer.lemmatize(lemma_n, pos=wordnet.VERB)
    return lemma_v
