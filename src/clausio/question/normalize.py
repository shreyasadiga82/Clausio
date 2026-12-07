"""Deterministic question text normalization (lowercase, contractions, punctuation)."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

_CONTRACTIONS: dict[str, str] = {
    "i'm": "i am",
    "i've": "i have",
    "i'll": "i will",
    "i'd": "i would",
    "you're": "you are",
    "we're": "we are",
    "they're": "they are",
    "it's": "it is",
    "that's": "that is",
    "what's": "what is",
    "who's": "who is",
    "where's": "where is",
    "when's": "when is",
    "why's": "why is",
    "how's": "how is",
    "isn't": "is not",
    "aren't": "are not",
    "wasn't": "was not",
    "weren't": "were not",
    "don't": "do not",
    "doesn't": "does not",
    "didn't": "did not",
    "won't": "will not",
    "wouldn't": "would not",
    "can't": "can not",
    "cannot": "can not",
    "couldn't": "could not",
    "shouldn't": "should not",
    "haven't": "have not",
    "hasn't": "has not",
    "hadn't": "had not",
    "mustn't": "must not",
}

_TOKEN_RE = re.compile(r"\d[\d,]*(?:\.\d+)?%?|>=|<=|!=|==|[a-z0-9_]+")


class NormalizedQuestion(BaseModel):
    """Normalized question text and token sequence."""

    raw: str
    normalized: str
    tokens: list[str] = Field(default_factory=list)


def normalize_question(text: str) -> NormalizedQuestion:
    """Normalize a user question deterministically without NLP."""
    lowered = text.strip().lower()
    # Expand contractions using fixed dictionary
    for contr, expanded in _CONTRACTIONS.items():
        lowered = re.sub(rf"\b{re.escape(contr)}\b", expanded, lowered)
    # Normalize unicode dashes to ASCII hyphen/space
    lowered = lowered.replace("—", " ").replace("–", " ").replace("-", " ")
    # Remove trailing sentence punctuation while keeping %, numbers, comparators
    cleaned = re.sub(r"[?!;]+$", "", lowered).strip()
    cleaned = re.sub(r"\s+", " ", cleaned)
    tokens = _TOKEN_RE.findall(cleaned)
    return NormalizedQuestion(raw=text, normalized=cleaned, tokens=tokens)
