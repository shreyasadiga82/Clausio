"""Declarative YAML intent templates and deterministic keyword/pattern intent scorer."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any

import yaml
from pydantic import BaseModel, Field

from clausio.question.fuzzy import fuzzy_correct_keywords
from clausio.question.normalize import normalize_question


class IntentSpec(BaseModel):
    """Declarative intent template loaded from YAML."""

    id: str
    priority: int = 5
    patterns: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    negative_keywords: list[str] = Field(default_factory=list)


class IntentCandidate(BaseModel):
    """Scored intent classification candidate."""

    intent: str
    score: float
    signals: list[str] = Field(default_factory=list)


def load_intent_specs(path: str | Path) -> list[IntentSpec]:
    """Load declarative IntentSpec definitions from a YAML file."""
    raw: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not raw or not isinstance(raw, dict):
        raise ValueError(f"Invalid intent YAML file: {path}")
    return [IntentSpec.model_validate(item) for item in raw.get("intents", [])]


def _intent_keyword_vocab(specs: Sequence[IntentSpec]) -> set[str]:
    vocab: set[str] = set()
    for spec in specs:
        for kw in spec.keywords:
            for tok in kw.lower().split():
                if len(tok) >= 4:
                    vocab.add(tok)
    return vocab


def classify_intent(
    question_text: str,
    specs: Sequence[IntentSpec],
    *,
    use_fuzzy: bool = True,
    extra_vocab: set[str] | None = None,
    top_k: int = 3,
) -> list[IntentCandidate]:
    """Classify a question into ranked IntentCandidates using pattern and keyword evidence."""
    norm = normalize_question(question_text)
    candidates_text = [norm.normalized]

    if use_fuzzy and norm.tokens:
        kw_vocab = _intent_keyword_vocab(specs)
        if extra_vocab:
            kw_vocab |= extra_vocab
        corrected_tokens = fuzzy_correct_keywords(norm.tokens, kw_vocab)
        corrected_text = " ".join(corrected_tokens)
        if corrected_text != norm.normalized:
            candidates_text.append(corrected_text)

    scored: list[IntentCandidate] = []
    for spec in specs:
        best_score = 0.0
        best_signals: list[str] = []

        for text_variant in candidates_text:
            score = 0.0
            signals: list[str] = []

            for pat in spec.patterns:
                if re.search(pat, text_variant, re.IGNORECASE):
                    score += 10.0 + spec.priority * 0.5
                    signals.append(f"pattern:{pat[:32]}")

            for kw in spec.keywords:
                kw_l = kw.lower()
                if re.search(rf"\b{re.escape(kw_l)}\b", text_variant):
                    score += 2.5 + (0.2 * len(kw_l.split()))
                    signals.append(f"kw:{kw_l}")

            for neg in spec.negative_keywords:
                if re.search(rf"\b{re.escape(neg.lower())}\b", text_variant):
                    score -= 6.0
                    signals.append(f"neg:{neg.lower()}")

            if score > best_score:
                best_score = score
                best_signals = signals

        if best_score > 0.0:
            scored.append(
                IntentCandidate(
                    intent=spec.id,
                    score=round(best_score, 3),
                    signals=best_signals,
                )
            )

    scored.sort(key=lambda c: (-c.score, c.intent))
    if not scored:
        return [IntentCandidate(intent="lookup", score=0.5, signals=["fallback:default"])]
    return scored[:top_k]
