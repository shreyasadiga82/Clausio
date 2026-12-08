"""Extraction coverage metrics and importance-ranked unmatched clause reporting."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from clausio.ingest.structure import Document

_MODAL_RE = re.compile(
    r"\b(?:shall\s+not|must\s+not|may\s+not|shall|must|may|prohibited|forbidden|required|mandatory|"
    r"eligible|ineligible|entitled|forfeits|restricted|exempt|unless|except|provided\s+that|"
    r"notwithstanding|subject\s+to)\b",
    re.IGNORECASE,
)
_NUMBER_RE = re.compile(r"\d+(?:\.\d+)?%?")


class UnmatchedClause(BaseModel):
    """A document clause that produced no extracted facts or rules, ranked by importance."""

    clause_id: str
    page: int
    text: str
    importance_score: float
    reasons: list[str] = Field(default_factory=list)
    suggested_dsl: str | None = None


class CoverageReport(BaseModel):
    """Coverage statistics for knowledge extraction over a Document."""

    total_clauses: int
    evaluable_clauses: int
    knowledge_producing_clauses: int
    clause_coverage_pct: float
    unmatched_ranked: list[UnmatchedClause] = Field(default_factory=list)


def score_clause_importance(text: str) -> tuple[float, list[str]]:
    """Score a clause's normative/numeric density without NLP."""
    score = 0.0
    reasons: list[str] = []
    modals = _MODAL_RE.findall(text)
    if modals:
        score += 2.0 * len(set(m.lower() for m in modals))
        reasons.append(f"modals: {', '.join(sorted(set(m.lower() for m in modals)))}")
    nums = _NUMBER_RE.findall(text)
    if nums:
        score += 1.5 * min(len(nums), 4)
        reasons.append(f"numbers: {len(nums)}")
    if re.search(r"\b(?:if|when|where|unless|except)\b", text, re.IGNORECASE):
        score += 1.5
        reasons.append("conditional_keyword")
    return round(score, 2), reasons


def compute_coverage(doc: Document, matched_clause_ids: set[str]) -> CoverageReport:
    """Compute extraction coverage and rank unmatched normative clauses with suggested draft DSL."""
    from clausio.extract.universal import draft_rule_suggestion

    evaluable = [
        c
        for c in doc.clauses
        if c.kind in {"clause", "bullet"} or (c.kind == "paragraph" and len(c.text.strip()) >= 12)
    ]
    matched_eval = [c for c in evaluable if c.id in matched_clause_ids]
    unmatched: list[UnmatchedClause] = []
    for c in evaluable:
        if c.id in matched_clause_ids:
            continue
        score, reasons = score_clause_importance(c.text)
        suggested_dsl: str | None = None
        if score > 0:
            _, suggested_dsl = draft_rule_suggestion(doc.id, c)
        unmatched.append(
            UnmatchedClause(
                clause_id=c.id,
                page=c.page,
                text=c.text,
                importance_score=score,
                reasons=reasons,
                suggested_dsl=suggested_dsl,
            )
        )
    unmatched.sort(key=lambda u: (-u.importance_score, u.page, u.clause_id))
    pct = (len(matched_eval) / len(evaluable) * 100.0) if evaluable else 100.0
    return CoverageReport(
        total_clauses=len(doc.clauses),
        evaluable_clauses=len(evaluable),
        knowledge_producing_clauses=len(matched_eval),
        clause_coverage_pct=round(pct, 2),
        unmatched_ranked=unmatched,
    )
