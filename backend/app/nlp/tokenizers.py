"""NLP Tokenization using NLTK and sentence boundary heuristics.
Leverages NLTK sent_tokenize, word_tokenize, and ngrams,
with domain preservation for Markdown headings, table rows, and technical codes.
"""

import re
from typing import List
from nltk.tokenize import sent_tokenize, word_tokenize
from nltk.util import ngrams


def split_sentences(text: str) -> List[str]:
    """Splits text into linguistic sentences using NLTK punkt tokenizer,
    preserving Markdown structures and table lines.
    """
    if not text:
        return []

    lines = text.split("\n")
    sentences: List[str] = []

    for line in lines:
        line_clean = line.strip()
        if not line_clean:
            continue

        # If it's a markdown header, table row, or bullet point, keep intact
        if (
            line_clean.startswith("#")
            or line_clean.startswith("|")
            or line_clean.startswith("- ")
            or line_clean.startswith("* ")
            or re.match(r"^\d+\.\s", line_clean)
        ):
            sentences.append(line_clean)
            continue

        try:
            # Use NLTK punkt sentence tokenizer
            sents = sent_tokenize(line_clean)
            for s in sents:
                s_clean = s.strip()
                if s_clean:
                    sentences.append(s_clean)
        except Exception:
            # Fallback to line
            sentences.append(line_clean)

    return sentences


def tokenize_words(text: str, lower: bool = True, strip_punct: bool = True) -> List[str]:
    """Tokenizes text into words using NLTK word_tokenize with hyphenated term preservation."""
    if not text:
        return []

    if lower:
        text = text.lower()

    if strip_punct:
        # Match alphanumeric tokens and hyphenated technical terms
        return re.findall(r"\b[a-zA-Z0-9]+(?:-[a-zA-Z0-9]+)*\b", text)
    else:
        try:
            return word_tokenize(text)
        except Exception:
            return text.split()


def generate_ngrams(tokens: List[str], n: int = 2) -> List[str]:
    """Generates contiguous n-grams using NLTK ngrams."""
    if len(tokens) < n:
        return []
    try:
        raw_ngrams = list(ngrams(tokens, n))
        return [" ".join(gram) for gram in raw_ngrams]
    except Exception:
        return [" ".join(tokens[i : i + n]) for i in range(len(tokens) - n + 1)]


def chunk_by_sentences(
    text: str,
    max_chars: int = 1200,
    min_chars: int = 150,
    overlap_sentences: int = 1
) -> List[str]:
    """Sentence-window chunker using NLTK sentence boundaries.
    Never splits words or clauses mid-sentence.
    """
    sentences = split_sentences(text)
    if not sentences:
        return [text] if text.strip() else []

    chunks: List[str] = []
    current_sentences: List[str] = []
    current_length = 0

    i = 0
    while i < len(sentences):
        sent = sentences[i]
        sent_len = len(sent)

        # Large single elements (giant code or table lines)
        if sent_len > max_chars:
            if current_sentences:
                chunks.append(" ".join(current_sentences).strip())
                current_sentences = []
                current_length = 0
            chunks.append(sent)
            i += 1
            continue

        if current_length + sent_len + 1 <= max_chars:
            current_sentences.append(sent)
            current_length += sent_len + 1
            i += 1
        else:
            if current_sentences:
                chunks.append(" ".join(current_sentences).strip())

            # Sentence overlap for boundary context
            if overlap_sentences > 0 and len(current_sentences) >= overlap_sentences:
                overlap = current_sentences[-overlap_sentences:]
                current_sentences = list(overlap)
                current_length = sum(len(s) + 1 for s in current_sentences)
            else:
                current_sentences = []
                current_length = 0

            current_sentences.append(sent)
            current_length += sent_len + 1
            i += 1

    if current_sentences:
        final_chunk = " ".join(current_sentences).strip()
        if chunks and len(final_chunk) < min_chars and (len(chunks[-1]) + len(final_chunk) < max_chars * 1.2):
            chunks[-1] += " " + final_chunk
        else:
            chunks.append(final_chunk)

    return chunks
