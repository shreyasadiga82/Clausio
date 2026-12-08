"""Strict deterministic evaluation scoring and bootstrap confidence intervals."""

from __future__ import annotations

import random
import re
from dataclasses import dataclass
from typing import Any

from clausio.answer.compose import AnswerCard

_CLAUSE_REF_RE = re.compile(
    r"\b(?:clause|cl\.?|section|table)\s+\d+(?:\.\d+)*\b",
    re.IGNORECASE,
)
_RULE_ID_NUM_RE = re.compile(r"\bR_[A-Z0-9_]+\b")
_OUT_OF_DENOM_RE = re.compile(r"\bout\s+of\s+\d[\d,]*(?:\.\d+)?\b", re.IGNORECASE)
_SLASH_DENOM_RE = re.compile(r"/\s*\d[\d,]*(?:\.\d+)?\b")
_NUMBER_RE = re.compile(r"(?<![A-Za-z0-9_.])(-?\d[\d,]*(?:\.\d+)?)(?![A-Za-z0-9_])(?!\.\d)")


@dataclass(frozen=True)
class ScoreOutcome:
    """Per-question strict scoring result."""

    correct: bool
    clause_precision: float
    clause_recall: float
    clause_f1: float
    reason: str
    abstention_tp: bool = False
    abstention_fp: bool = False
    abstention_fn: bool = False


def extract_answer_numbers(text: str, *, target_only: bool = False) -> list[float]:
    """Extract numeric magnitudes after stripping clause/table references and rule IDs.

    When ``target_only=True`` (used for expected answers), focus on headline values:
    - If ``= <expr>`` exists, evaluate the RHS value after ``=``.
    - Strip parenthetical breakdowns like ``(INR 2,500 base + ...)`` when the prefix already has a number.
    - Strip ``to a flat X`` transitions? Keep the target after ``to`` if ``from X ... to Y`` appears.
    """
    cleaned = _CLAUSE_REF_RE.sub(" ", text)
    cleaned = _RULE_ID_NUM_RE.sub(" ", cleaned)
    cleaned = _OUT_OF_DENOM_RE.sub(" ", cleaned)
    cleaned = _SLASH_DENOM_RE.sub(" ", cleaned)

    if target_only:
        if re.match(r"^(?:because|since)\b", cleaned.strip(), re.IGNORECASE):
            m_tail = re.search(
                r"\(\s*(?:inr|rs\.?)?\s*(-?\d[\d,]*(?:\.\d+)?)\s*%?\s*\)\s*\.?\s*$",
                cleaned.strip(),
                re.IGNORECASE,
            )
            if m_tail:
                cleaned = m_tail.group(1)
        head_only = re.sub(r"\([^)]*\)", " ", cleaned)
        if _NUMBER_RE.search(head_only):
            cleaned = head_only
        if "=" in cleaned and not re.search(r"[<>!]=", cleaned):
            rhs = cleaned.split("=", 1)[1].strip()
            if _NUMBER_RE.search(rhs):
                cleaned = rhs
        m_because = re.split(r",?\s+because\b", cleaned, maxsplit=1, flags=re.IGNORECASE)
        if len(m_because) > 1 and _NUMBER_RE.search(m_because[0]):
            cleaned = m_because[0]
        m_from_to = re.search(
            r"\bfrom\s+(?:inr\s*)?[\d,.]+.*?\bto\s+(?:a\s+flat\s+)?(?:inr\s*)?(-?\d[\d,]*(?:\.\d+)?)",
            cleaned,
            re.IGNORECASE,
        )
        if m_from_to:
            cleaned = m_from_to.group(1)

    vals: list[float] = []
    for m in _NUMBER_RE.finditer(cleaned):
        raw = m.group(1).replace(",", "")
        try:
            vals.append(float(raw))
        except ValueError:
            continue
    return vals


def numbers_match(got_vals: list[float], exp_vals: list[float], rel_tol: float = 0.005) -> bool:
    """Return True iff every expected target number matches a got number within tolerance."""
    if not exp_vals:
        return bool(got_vals)
    if not got_vals:
        return False
    for exp in exp_vals:
        tol = max(1e-3, rel_tol * abs(exp))
        if not any(abs(got - exp) <= tol for got in got_vals):
            return False
    return True


def _normalize_fact_text(text: str) -> str:
    low = text.lower().replace(",", "").replace("a_plus", "a+").replace("b_plus", "b+")
    low = low.replace("_", " ")
    low = re.sub(r"\s+", " ", low).strip()
    return low


def check_expected_facts(
    answer_text: str,
    expected_facts: list[str],
    expected_answer: str = "",
) -> tuple[bool, list[str]]:
    """Verify every expected key fact (supporting '|' alternative expressions) is present."""
    norm_ans = _normalize_fact_text(answer_text)
    if not expected_facts and expected_answer:
        stop = {
            "that",
            "this",
            "with",
            "from",
            "have",
            "been",
            "will",
            "must",
            "shall",
            "clause",
            "under",
            "only",
            "more",
            "than",
            "student",
            "students",
            "eligible",
            "not",
        }
        toks = [
            w
            for w in re.findall(r"[a-z0-9]{4,}", _normalize_fact_text(expected_answer))
            if w not in stop
        ]
        expected_facts = list(dict.fromkeys(toks[:3]))

    missing: list[str] = []
    for spec in expected_facts:
        alts = [_normalize_fact_text(part) for part in spec.split("|") if part.strip()]
        if not alts:
            continue
        if not any(alt in norm_ans for alt in alts):
            missing.append(spec)
    return (len(missing) == 0), missing


def score_answer(
    q: dict[str, Any],
    card: AnswerCard,
    *,
    expected_facts_override: list[str] | None = None,
) -> ScoreOutcome:
    """Strictly score an AnswerCard against gold expectations without lenient shortcuts."""
    cat = str(q.get("category", ""))
    exp_verdict = str(q.get("expected_verdict", "text"))
    gold_clauses = {str(c).strip() for c in q.get("expected_proof_clauses", []) if str(c).strip()}
    ret_clauses = {
        c.clause_id.strip() for c in card.citations if c.clause_id and c.clause_id.strip()
    }

    if gold_clauses and ret_clauses:
        inter = gold_clauses & ret_clauses
        c_prec = len(inter) / len(ret_clauses)
        c_rec = len(inter) / len(gold_clauses)
        c_f1 = (2 * c_prec * c_rec / (c_prec + c_rec)) if (c_prec + c_rec) else 0.0
    elif not gold_clauses and not ret_clauses:
        c_prec = c_rec = c_f1 = 1.0
    else:
        c_prec = c_rec = c_f1 = 0.0

    # 1. Two-sided abstention enforcement
    if cat == "unanswerable" or exp_verdict == "abstain":
        if card.abstained:
            return ScoreOutcome(True, 1.0, 1.0, 1.0, "", abstention_tp=True)
        return ScoreOutcome(
            False,
            0.0,
            0.0,
            0.0,
            f"failed_to_abstain (verdict={card.verdict})",
            abstention_fn=True,
        )

    if card.abstained:
        return ScoreOutcome(
            False,
            c_prec,
            c_rec,
            c_f1,
            f"false_abstention ({card.verdict}: {card.one_line_answer})",
            abstention_fp=True,
        )

    # 2. Strict conflict policy: conflict ONLY counts if expected_verdict == "conflict"
    if card.verdict == "conflict" and exp_verdict != "conflict":
        return ScoreOutcome(
            False,
            c_prec,
            c_rec,
            c_f1,
            f"spurious_conflict (got conflict, expected {exp_verdict})",
        )

    # 3. Proof citation gate (must cite >= 1 gold clause when gold specifies proof clauses)
    clause_hit = bool(gold_clauses & ret_clauses) if gold_clauses else True
    if not clause_hit:
        return ScoreOutcome(
            False,
            c_prec,
            c_rec,
            c_f1,
            f"wrong_clause_cited (got {sorted(ret_clauses)}, expected {sorted(gold_clauses)})",
        )

    # 4. Polar / conflict verdicts
    if exp_verdict in {"yes", "no", "conflict"}:
        if card.verdict != exp_verdict:
            return ScoreOutcome(
                False,
                c_prec,
                c_rec,
                c_f1,
                f"wrong_verdict (got {card.verdict}, expected {exp_verdict})",
            )
        facts_spec = (
            expected_facts_override
            if expected_facts_override is not None
            else list(q.get("expected_facts", []))
        )
        if facts_spec and (cat in {"why", "why_not"} or expected_facts_override is not None):
            full_txt = card.one_line_answer + " " + " ".join(card.step_by_step_reasoning)
            ok_facts, missing = check_expected_facts(
                full_txt, facts_spec, str(q.get("expected_answer", ""))
            )
            if not ok_facts:
                return ScoreOutcome(
                    False,
                    c_prec,
                    c_rec,
                    c_f1,
                    f"missing_expected_facts ({missing})",
                )
        return ScoreOutcome(True, c_prec, c_rec, c_f1, "")

    # 5. Strict numeric check (headline value tolerance against one_line_answer, not trace overlap)
    if exp_verdict == "numeric":
        exp_nums = extract_answer_numbers(str(q.get("expected_answer", "")), target_only=True)
        got_nums = extract_answer_numbers(card.one_line_answer, target_only=False)
        if not numbers_match(got_nums, exp_nums):
            return ScoreOutcome(
                False,
                c_prec,
                c_rec,
                c_f1,
                f"numeric_mismatch (got {got_nums}, expected {exp_nums})",
            )
        return ScoreOutcome(True, c_prec, c_rec, c_f1, "")

    # 6. Strict text / why check (must verify expected_facts + gold clause)
    facts_spec = (
        expected_facts_override
        if expected_facts_override is not None
        else list(q.get("expected_facts", []))
    )
    full_txt = card.one_line_answer + " " + " ".join(card.step_by_step_reasoning)
    ok_facts, missing = check_expected_facts(
        full_txt, facts_spec, str(q.get("expected_answer", ""))
    )
    if not ok_facts:
        return ScoreOutcome(
            False,
            c_prec,
            c_rec,
            c_f1,
            f"missing_expected_facts ({missing})",
        )
    return ScoreOutcome(True, c_prec, c_rec, c_f1, "")


def bootstrap_ci(
    values: list[float],
    *,
    seed: int = 2026,
    n_boot: int = 2000,
    alpha: float = 0.05,
) -> tuple[float, float]:
    """Deterministic percentile bootstrap confidence interval for a metric array."""
    n = len(values)
    if n == 0:
        return (0.0, 0.0)
    if n == 1:
        v = round(values[0], 4)
        return (v, v)
    rng = random.Random(seed)
    means: list[float] = []
    for _ in range(n_boot):
        s = sum(values[rng.randrange(n)] for _ in range(n))
        means.append(s / n)
    means.sort()
    lo_idx = max(0, int((alpha / 2.0) * n_boot))
    hi_idx = min(n_boot - 1, int((1.0 - alpha / 2.0) * n_boot))
    return (round(means[lo_idx], 4), round(means[hi_idx], 4))
