"""Transparent, deterministic confidence scoring and abstention thresholds."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from clausio.infer.proof import DefeatRecord, ProofNode
from clausio.kb.store import KBStore
from clausio.question.trie import TrieMatch


class ConfidenceScore(BaseModel):
    """Transparent confidence score, band, and component breakdown."""

    score: float = Field(ge=0.0, le=1.0)
    band: Literal["High", "Medium", "Low"]
    breakdown: dict[str, float] = Field(default_factory=dict)


def _collect_proof_confidences(node: ProofNode, kb: KBStore) -> list[float]:
    """Collect extraction confidences of rules and facts appearing in a proof tree."""
    vals: list[float] = []
    if node.rule_id and node.rule_id in kb.rules:
        # Rules do not carry float confidence on Rule directly; default 0.95 for extracted, 1.0 for manual
        r = kb.rules[node.rule_id]
        vals.append(1.0 if r.origin == "manual" else 0.95)
    elif node.status == "fact" and node.source and node.source.clause_id:
        vals.append(0.95)
    for child in node.children:
        vals.extend(_collect_proof_confidences(child, kb))
    return vals


def compute_confidence(
    matched_concepts: list[TrieMatch],
    proofs: list[ProofNode],
    kb: KBStore,
    *,
    assumptions_count: int = 0,
    defeated: list[DefeatRecord] | None = None,
    has_conflict: bool = False,
    abstained: bool = False,
    extra_penalty: float = 0.0,
) -> ConfidenceScore:
    """Compute transparent confidence score and High/Medium/Low band (docs/CONFIDENCE.md)."""
    if abstained:
        return ConfidenceScore(
            score=0.0,
            band="Low",
            breakdown={
                "match_quality": 0.0,
                "source_confidence": 0.0,
                "depth_penalty": 0.0,
                "assumptions_penalty": 0.0,
                "defeasible_penalty": 0.0,
                "conflict_penalty": 0.0,
            },
        )

    match_quality = (
        sum(m.score for m in matched_concepts) / len(matched_concepts) if matched_concepts else 0.0
    )

    src_confs: list[float] = []
    max_depth = 1
    for p in proofs:
        src_confs.extend(_collect_proof_confidences(p, kb))
        max_depth = max(max_depth, p.depth())

    source_confidence = min(src_confs) if src_confs else (0.95 if proofs else 0.0)
    depth_penalty = min(0.15, 0.02 * max(0, max_depth - 2))
    assumptions_penalty = min(0.30, 0.12 * max(0, assumptions_count))

    used_defeasible = any(
        p.rule_id and p.rule_id in kb.rules and kb.rules[p.rule_id].kind == "defeasible"
        for p in proofs
    )
    if defeated:
        defeasible_penalty = 0.02
    elif used_defeasible:
        defeasible_penalty = 0.03
    else:
        defeasible_penalty = 0.0

    conflict_penalty = 0.45 if has_conflict else 0.0

    raw = (
        0.45 * match_quality
        + 0.55 * source_confidence
        - depth_penalty
        - assumptions_penalty
        - defeasible_penalty
        - conflict_penalty
        - max(0.0, extra_penalty)
    )
    score = round(max(0.0, min(1.0, raw)), 4)
    band: Literal["High", "Medium", "Low"] = (
        "High" if score >= 0.80 else ("Medium" if score >= 0.50 else "Low")
    )
    breakdown = {
        "match_quality": round(match_quality, 4),
        "source_confidence": round(source_confidence, 4),
        "depth_penalty": round(depth_penalty, 4),
        "assumptions_penalty": round(assumptions_penalty, 4),
        "defeasible_penalty": round(defeasible_penalty, 4),
        "conflict_penalty": round(conflict_penalty, 4),
    }
    if extra_penalty > 0.0:
        breakdown["extra_penalty"] = round(extra_penalty, 4)
    return ConfidenceScore(
        score=score,
        band=band,
        breakdown=breakdown,
    )
