"""Unit and gold-set acceptance tests for Phase 6 answer composition, confidence, abstention, and LLM isolation."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

from clausio.answer import AnswerCard, compose_answer, compute_confidence, render_one_line_answer
from clausio.answer.llm_adapter import LLMConfig, rephrase_answer_card
from clausio.extract import extract_document, load_patterns_from_directory, populate_kb_from_items
from clausio.infer import Engine, ProofNode
from clausio.ingest import ingest_file
from clausio.kb import Atom, Fact, KBStore, Ontology, PredicateAtom, Provenance, parse_rules
from clausio.question import compile_question, load_intent_specs

ROOT = Path(__file__).resolve().parents[2]


def _build_corpus_kb_and_engine() -> tuple[KBStore, Ontology, Engine]:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=True)
    kb = KBStore()
    for fname in [
        "academic_regulations.docx",
        "scholarship_fee_policy.pdf",
        "lab_hostel_conduct_policy.docx",
    ]:
        doc = ingest_file(ROOT / "data" / "corpus" / fname)
        rep = extract_document(doc, pats, ont, tpats)
        populate_kb_from_items(kb, rep.items)
    # Add compositional course_passed rule bridging 3.3(a),(b),(c)
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_COURSE_PASS priority=6 source="3.3":
              IF cia_marks(S, C) AND C >= 16 AND ese_marks(S, E) AND E >= 21 AND Total is C + E AND Total >= 40
              THEN course_passed(S, yes)
            """
        )
    )
    return kb, ont, Engine(kb, ontology=ont)


def test_compose_yes_no_exception_with_citations_and_confidence() -> None:
    kb, ont, eng = _build_corpus_kb_and_engine()
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")

    cq = compile_question(
        "Am I eligible for the End-Semester Exam with 71% attendance and approved Medical Leave?",
        ont,
        specs,
        kb=kb,
    )
    cq.provided_facts.append(Fact(id="stu", predicate="student", args=[Atom("me")]))
    card = compose_answer(cq, eng)

    assert card.abstained is False
    assert card.verdict == "yes"
    assert len(card.citations) >= 1
    assert any(c.clause_id == "4.3" for c in card.citations)
    assert len(card.applicable_exceptions) >= 1
    assert card.confidence.band == "High"
    assert card.llm_rephrased is None


def test_compose_requirement_whynot_conflict_and_need_info() -> None:
    kb, ont, eng = _build_corpus_kb_and_engine()
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")

    # 1. Why-not
    cq_wn = compile_question(
        "Why am I not eligible for the End-Semester Exam with 70% attendance?",
        ont,
        specs,
        kb=kb,
    )
    cq_wn.provided_facts.append(Fact(id="stu", predicate="student", args=[Atom("me")]))
    card_wn = compose_answer(cq_wn, eng)
    assert card_wn.verdict == "no"
    assert len(card_wn.citations) >= 1

    # 2. Need info (abduction prompt when student has no attendance fact yet)
    cq_miss = compile_question(
        "Am I eligible for the End-Semester Exam?",
        ont,
        specs,
        kb=kb,
    )
    card_miss = compose_answer(cq_miss, eng)
    assert card_miss.abstained is True
    assert card_miss.verdict == "need_info"
    assert card_miss.missing_facts_prompt is not None

    # 3. Conflict card (6.4 vs 6.5)
    cq_conf = compile_question(
        "Am I eligible to register for Capstone with 1 active backlog and CGPA 7.80?",
        ont,
        specs,
        kb=kb,
    )
    cq_conf.provided_facts.append(Fact(id="fy", predicate="final_year_student", args=[Atom("me")]))
    card_conf = compose_answer(cq_conf, eng)
    assert card_conf.verdict == "conflict"
    assert len(card_conf.alternatives_considered) >= 1

    # 4. Requirement solver answer card
    kb_pass = KBStore()
    kb_pass.load_bulk(
        rules=parse_rules(
            'rule RP priority=5 source="3.3": IF cia_marks(S, C) AND C >= 16 AND ese_marks(S, E) AND E >= 21 AND T is C + E AND T >= 40 THEN course_passed(S, yes)'
        )
    )
    cq_req = compile_question(
        "What minimum End-Semester Examination marks do I need to pass a theory course if my CIA marks are 16?",
        ont,
        specs,
        kb=kb_pass,
    )
    cq_req.goal = PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")])
    cq_req.mode = "requirement"
    cq_req.target_predicate = "ese_marks"
    card_req = compose_answer(cq_req, Engine(kb_pass, ontology=ont))
    assert card_req.verdict == "value"
    assert "24" in card_req.one_line_answer


def test_unanswerable_gold_questions_abstain_and_low_wrong_confident_rate() -> None:
    """Acceptance: unanswerable gold questions abstain >= 90%, wrong-confident < 3%."""
    kb, ont, eng = _build_corpus_kb_and_engine()
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")

    unans_total = 0
    unans_abstained = 0
    total_checked = 0
    wrong_confident = 0

    for fname in [
        "academic_regulations.json",
        "scholarship_fee_policy.json",
        "lab_hostel_conduct_policy.json",
    ]:
        data = json.loads((ROOT / "data" / "gold" / fname).read_text(encoding="utf-8"))
        for q in data["questions"]:
            cq = compile_question(q["question"], ont, specs, kb=kb)
            card = compose_answer(cq, eng)
            total_checked += 1

            if q["category"] == "unanswerable":
                unans_total += 1
                if card.abstained:
                    unans_abstained += 1
                elif card.confidence.band == "High":
                    wrong_confident += 1
            else:
                # Non-abstained answers must always carry citations
                if not card.abstained:
                    assert len(card.citations) >= 1, f"{q['id']} missing citations"

    assert unans_abstained / unans_total >= 0.90
    assert wrong_confident / total_checked < 0.03


@pytest.mark.parametrize(
    ("intent", "verdict", "sol", "expected_substr"),
    [
        ("lookup", "abstain", "", "Not found"),
        ("yes_no_eligibility", "yes", "yes", "Yes"),
        ("yes_no_eligibility", "no", "no", "No"),
        ("what_if", "value", "1000", "scenario"),
        ("why", "value", "attendance < 75", "Derived because"),
        ("why_not", "no", "failed", "Not satisfied"),
        ("comparison", "value", "INR 66,000", "Comparison"),
        ("aggregation", "value", "6", "Computed"),
        ("definition", "value", "mean", "Definition"),
        ("list_all", "value", "a, b", "Matching"),
    ],
)
def test_render_one_line_templates(
    intent: str, verdict: str, sol: str, expected_substr: str
) -> None:
    out = render_one_line_answer(intent, verdict, sol)
    assert expected_substr in out


def test_confidence_formula_and_threshold_abstention() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            'rule R1 priority=5 kind=defeasible source="4.2": IF stu(S) THEN ok(S, yes)'
        )
    )
    deep_proof = ProofNode(
        goal="ok(me, yes)",
        status="proved",
        rule_id="R1",
        source=Provenance(doc_id="d", page=1, clause_id="4.2"),
        children=[
            ProofNode(
                goal="mid(me)",
                status="proved",
                children=[ProofNode(goal="stu(me)", status="fact")],
            )
        ],
    )
    from clausio.question import TrieMatch

    c_high = compute_confidence(
        [TrieMatch(surface="ok", concept_ids=["ok"], start_token=0, end_token=1, score=1.0)],
        [deep_proof],
        kb,
    )
    c_conflict = compute_confidence(
        [TrieMatch(surface="ok", concept_ids=["ok"], start_token=0, end_token=1, score=1.0)],
        [deep_proof],
        kb,
        has_conflict=True,
    )
    assert c_high.band == "High"
    assert c_conflict.score < c_high.score
    assert c_conflict.band in {"Low", "Medium"}


def test_llm_adapter_off_by_default_fallback_and_core_works_without_module() -> None:
    """Verify LLM is off by default, fails safe, and core works even if llm_adapter is unavailable."""
    kb, ont, eng = _build_corpus_kb_and_engine()
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    cq = compile_question("What is the re-evaluation fee?", ont, specs, kb=kb)

    # 1. Core works even if llm_adapter module is blocked/deleted from sys.modules
    with patch.dict(sys.modules, {"clausio.answer.llm_adapter": None}):
        card = compose_answer(cq, eng)
        assert isinstance(card, AnswerCard)
        assert card.llm_rephrased is None

    # 2. Default config has enabled=False -> returns None without any HTTP call
    assert LLMConfig().enabled is False
    assert rephrase_answer_card(card, LLMConfig()) is None

    # 3. Unreachable endpoint when enabled silently returns None (graceful fallback)
    bad_cfg = LLMConfig(enabled=True, base_url="http://127.0.0.1:59999/v1", timeout_seconds=0.2)
    assert rephrase_answer_card(card, bad_cfg) is None

    # 4. Enabled mocked local OpenAI-compatible response works and receives only finished AnswerCard
    from unittest.mock import MagicMock

    mock_resp = MagicMock()
    mock_resp.status_code = 200
    mock_resp.json.return_value = {
        "choices": [{"message": {"content": "The re-evaluation fee is INR 1,200 (Clause 7.2)."}}]
    }
    mock_client = MagicMock()
    mock_client.__enter__.return_value.post.return_value = mock_resp
    with patch("httpx.Client", return_value=mock_client):
        rephrased = rephrase_answer_card(card, LLMConfig(enabled=True))
    assert rephrased == "The re-evaluation fee is INR 1,200 (Clause 7.2)."
