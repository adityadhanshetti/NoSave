"""NLP Text Normalization and Cleansing Module.
Provides offline, deterministic text preprocessing:
- Unicode NFKC normalization
- PDF ligature unpacking (e.g. 'fi', 'fl', 'ffi')
- De-hyphenation across line breaks
- Typographic quote and dash standardization
- Zero-width and non-printing character sanitization
- English contraction expansion
"""

import re
import unicodedata
from typing import Dict

# PDF ligatures common in academic papers and documents
LIGATURE_MAP: Dict[str, str] = {
    "ﬁ": "fi",
    "ﬂ": "fl",
    "ﬃ": "ffi",
    "ﬄ": "ffl",
    "ﬀ": "ff",
    "ﬅ": "st",
    "ﬆ": "st",
    "œ": "oe",
    "Œ": "OE",
    "æ": "ae",
    "Æ": "AE",
    "\u2019": "'",
    "\u2018": "'",
    "\u201c": '"',
    "\u201d": '"',
    "\u2014": " - ",
    "\u2013": " - ",
    "\u2026": "...",
    "\u00a0": " ",      # Non-breaking space
    "\u200b": "",       # Zero-width space
    "\u200c": "",       # Zero-width non-joiner
    "\u200d": "",       # Zero-width joiner
    "\ufeff": "",       # BOM
}

# Common English contractions
CONTRACTION_MAP: Dict[str, str] = {
    r"\bwhat's\b": "what is",
    r"\bthat's\b": "that is",
    r"\bthere's\b": "there is",
    r"\bhere's\b": "here is",
    r"\bit's\b": "it is",
    r"\bwho's\b": "who is",
    r"\bwhere's\b": "where is",
    r"\bhow's\b": "how is",
    r"\bcan't\b": "cannot",
    r"\bwon't\b": "will not",
    r"\bdon't\b": "do not",
    r"\bdoesn't\b": "does not",
    r"\bdidn't\b": "did not",
    r"\bisn't\b": "is not",
    r"\baren't\b": "are not",
    r"\bwasn't\b": "was not",
    r"\bweren't\b": "were not",
    r"\bhaven't\b": "have not",
    r"\bhasn't\b": "has not",
    r"\bhadn't\b": "had not",
    r"\bshouldn't\b": "should not",
    r"\bwouldn't\b": "would not",
    r"\bcouldn't\b": "could not",
    r"\blet's\b": "let us",
    r"\bi'm\b": "i am",
    r"\byou're\b": "you are",
    r"\bwe're\b": "we are",
    r"\bthey're\b": "they are",
    r"\bi've\b": "i have",
    r"\byou've\b": "you have",
    r"\bwe've\b": "we have",
    r"\bthey've\b": "they have",
    r"\bi'll\b": "i will",
    r"\byou'll\b": "you will",
    r"\bhe'll\b": "he will",
    r"\bshe'll\b": "she will",
    r"\bwe'll\b": "we will",
    r"\bthey'll\b": "they will",
}


def clean_ligatures(text: str) -> str:
    """Replaces Unicode typographic ligatures and invisible characters."""
    for lig, rep in LIGATURE_MAP.items():
        if lig in text:
            text = text.replace(lig, rep)
    return text


def repair_hyphenation(text: str) -> str:
    """Repairs words split by hyphens across line breaks (e.g. 'multi-\\nmodal' -> 'multimodal')."""
    # Matches a word character, hyphen, newline, optional spaces, and word character
    return re.sub(r"(\b[a-zA-Z]{2,})-\s*[\r\n]+\s*([a-zA-Z]{2,}\b)", r"\1\2", text)


def expand_contractions(text: str) -> str:
    """Expands English contractions in queries or text."""
    for pattern, replacement in CONTRACTION_MAP.items():
        text = re.sub(pattern, replacement, text, flags=re.IGNORECASE)
    return text


def normalize_whitespace(text: str) -> str:
    """Standardizes spaces and repeated line breaks while preserving paragraph boundaries."""
    # Collapse multiple spaces/tabs into single space on the same line
    text = re.sub(r"[^\S\r\n]+", " ", text)
    # Collapse 3 or more newlines into 2 (paragraph break)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def normalize_text(text: str, expand_contraction: bool = False) -> str:
    """Comprehensive NLP text normalization pipeline."""
    if not text:
        return ""

    # 1. Unicode NFKC normalization
    text = unicodedata.normalize("NFKC", text)

    # 2. Ligatures and invisible characters
    text = clean_ligatures(text)

    # 3. De-hyphenate broken lines
    text = repair_hyphenation(text)

    # 4. Optional contraction expansion
    if expand_contraction:
        text = expand_contractions(text)

    # 5. Whitespace standardization
    text = normalize_whitespace(text)

    return text
