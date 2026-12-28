"""Text cleaning shared by both search methods.

Keyword search needs single words (tokens). Embedding models read whole sentences, so they only get
the light clean-up: grammar and small words carry meaning for them.
"""
import re

# Part numbers such as "FS-027" or "PRT-1103". They tie a request to one exact part, while a
# similar change on another part of the same kind is still a useful match.
PART_NUMBER = re.compile(r"\b(?:PRT-\d+|[A-Z]{2}-\d{3})\b")
NON_WORD = re.compile(r"[^a-z0-9]+")

STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "has", "have", "in", "is",
    "it", "its", "no", "not", "of", "on", "or", "so", "that", "the", "this", "to", "was", "we",
    "when", "while", "with", "our", "after", "once", "since", "than", "which", "will", "seems",
}


def clean(text):
    """Remove part numbers and extra whitespace. Used for embeddings."""
    return " ".join(PART_NUMBER.sub(" ", text).split())


def tokenize(text):
    """Lowercase words without punctuation or stopwords. Used for keyword search."""
    words = NON_WORD.split(clean(text).lower())
    return [w for w in words if w and w not in STOPWORDS]
