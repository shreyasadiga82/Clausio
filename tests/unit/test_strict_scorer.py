"""Unit tests verifying eval/scoring.py strictly rejects partial/wrong/spurious answers."""

from __future__ import annotations

from eval.scoring import bootstrap_ci, score_answer

from clausio.answer.compose import AnswerCard
from clausio.answer.confidence import ConfidenceScore
from clausio.kb.schema import Provenance


def _card(
    verdict: str,
    answer: str,
    clauses: list[str] | None = None,
    *,
    steps: list[str] | None = None,
    abstained: bool = False,
) -> AnswerCard:
    return AnswerCard(
        verdict=verdict,  # type: ignore[arg-type]
        one_line_answer=answer,
        step_by_step_reasoning=steps or [],
        citations=[
            Provenance(doc_id="doc", page=1, clause_id=cid, span_text="text")
            for cid in (clauses or [])
        ],
        confidence=ConfidenceScore(score=0.92, band="High", breakdown={}),
        abstained=abstained,
    )


def test_conflict_rejected_when_expected_yes_or_no() -> None:
    q_yes = {
        "id": "q1",
        "category": "yes_no_eligibility",
        "expected_verdict": "yes",
        "expected_answer": "Yes, eligible.",
        "expected_proof_clauses": ["3.1"],
    }
    res = score_answer(q_yes, _card("conflict", "Conflicting rules found.", ["3.1"]))
    assert not res.correct
    assert "spurious_conflict" in res.reason

    q_conf = {
        "id": "q2",
        "category": "yes_no_eligibility",
        "expected_verdict": "conflict",
        "expected_answer": "Conflicting rules.",
        "expected_proof_clauses": ["3.1"],
    }
    assert score_answer(q_conf, _card("conflict", "Conflicting rules found.", ["3.1"])).correct


def test_numeric_rejects_incidental_overlap_or_clause_number() -> None:
    q_num = {
        "id": "q_num",
        "category": "numeric",
        "expected_verdict": "numeric",
        "expected_answer": "INR 3,000 (INR 2,500 base + 5 days x INR 100)",
        "expected_proof_clauses": ["4.2"],
    }
    # Deliberately wrong primary value (2500 instead of 3000) even though 2500 appears in expected_answer parenthetical
    bad = _card("value", "Fine is INR 2,500 (see Clause 4.2).", ["4.2"])
    res = score_answer(q_num, bad)
    assert not res.correct
    assert "numeric_mismatch" in res.reason

    # Exact primary value 3000 passes
    good = _card("value", "INR 3,000 total fine.", ["4.2"])
    assert score_answer(q_num, good).correct


def test_text_requires_both_expected_facts_and_gold_clause() -> None:
    q_txt = {
        "id": "q_txt",
        "category": "why_not",
        "expected_verdict": "no",
        "expected_answer": "Barred by no-stacking rule unless department topper with CGPA >= 9.50.",
        "expected_proof_clauses": ["3.4", "3.5"],
        "expected_facts": ["no_stacking|stacking|waiver", "department_topper|topper"],
    }
    # Right clause, wrong explanation missing expected facts -> FAIL
    bad_facts = _card("no", "Blocked due to insufficient balance.", ["3.4"])
    res1 = score_answer(q_txt, bad_facts)
    assert not res1.correct
    assert "missing_expected_facts" in res1.reason

    # Right facts, wrong clause -> FAIL
    bad_clause = _card("no", "No-stacking rule applies unless department topper.", ["1.1"])
    res2 = score_answer(q_txt, bad_clause)
    assert not res2.correct
    assert "wrong_clause_cited" in res2.reason

    # Right verdict, right clause, right expected facts -> PASS
    good = _card("no", "No-stacking rule blocks unless department topper.", ["3.4"])
    assert score_answer(q_txt, good).correct


def test_two_sided_abstention_enforced() -> None:
    q_ans = {
        "id": "q_a",
        "category": "lookup",
        "expected_verdict": "numeric",
        "expected_answer": "75%",
        "expected_proof_clauses": ["4.2"],
    }
    res_fp = score_answer(q_ans, _card("abstain", "Not found.", abstained=True))
    assert not res_fp.correct and res_fp.abstention_fp

    q_unans = {
        "id": "q_u",
        "category": "unanswerable",
        "expected_verdict": "abstain",
        "expected_answer": "Not found.",
        "expected_proof_clauses": [],
    }
    res_fn = score_answer(q_unans, _card("yes", "Yes.", ["1.1"], abstained=False))
    assert not res_fn.correct and res_fn.abstention_fn
    assert score_answer(q_unans, _card("abstain", "Not found.", abstained=True)).abstention_tp


def test_bootstrap_ci_deterministic() -> None:
    lo1, hi1 = bootstrap_ci([1.0] * 9 + [0.0], seed=2026, n_boot=500)
    lo2, hi2 = bootstrap_ci([1.0] * 9 + [0.0], seed=2026, n_boot=500)
    assert (lo1, hi1) == (lo2, hi2)
    assert 0.5 <= lo1 <= 0.9 <= hi1 <= 1.0
