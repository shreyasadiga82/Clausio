"""Unit and gold-set acceptance tests for Phase 5 question understanding and dialogue."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clausio.kb import Atom, Concept, Fact, KBStore, Num, Ontology, PredicateAtom, Var
from clausio.question import (
    ConceptTrie,
    DialogueSession,
    classify_intent,
    compile_question,
    damerau_levenshtein,
    extract_quantities,
    format_console_query,
    load_intent_specs,
    max_edit_threshold,
    normalize_question,
    parse_console_query,
)

ROOT = Path(__file__).resolve().parents[2]


def test_normalize_contractions_and_tokens() -> None:
    nq = normalize_question("Why can't I register — what's the min. CGPA?")
    assert "can not" in nq.normalized
    assert "what is" in nq.normalized
    assert "cgpa" in nq.tokens


def test_quantities_and_lakh_conversion() -> None:
    qs = extract_quantities("With INR 1.5 lakh family income and 75% attendance")
    vals = [(q.canonical_value, q.canonical_unit) for q in qs]
    assert (150_000.0, "INR") in vals
    assert (75.0, "%") in vals


def test_damerau_levenshtein_and_thresholds() -> None:
    assert damerau_levenshtein("attendance", "attendnace") == 1  # transposition
    assert damerau_levenshtein("eligible", "eligble") == 1  # deletion
    assert damerau_levenshtein("", "abc") == 3
    assert max_edit_threshold(3) == 0
    assert max_edit_threshold(5) == 1
    assert max_edit_threshold(9) == 2
    assert max_edit_threshold(14) == 3


def test_trie_longest_match_prefers_longer_phrase() -> None:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    trie = ConceptTrie.from_ontology_and_kb(ont)
    nq = normalize_question("What is the re-evaluation fee for script inspection?")
    matches = trie.longest_match_scan(nq.tokens)
    cids = [cid for m in matches for cid in m.concept_ids]
    assert "reevaluation_fee" in cids
    assert "inspection_fee" in cids


def test_gold_sets_intent_accuracy_concept_f1_and_typo_robustness() -> None:
    """Acceptance: intent >= 90%, concept-match F1 >= 0.90, typo-robustness >= 85%."""
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    trie = ConceptTrie.from_ontology_and_kb(ont)

    intent_ok = 0
    intent_total = 0
    typo_ok = 0
    typo_total = 0

    concept_tp = 0
    concept_fp = 0
    concept_fn = 0

    gold_files = [
        "academic_regulations.json",
        "scholarship_fee_policy.json",
        "lab_hostel_conduct_policy.json",
    ]
    for fname in gold_files:
        data = json.loads((ROOT / "data" / "gold" / fname).read_text(encoding="utf-8"))
        for q in data["questions"]:
            cat = q["category"]
            cq = compile_question(q["question"], ont, specs, trie=trie)

            # "How I understood your question" must always be populated
            assert "intent" in cq.understood_summary
            assert "compiled_query" in cq.understood_summary

            if cat == "unanswerable":
                # Should not fabricate spurious concept matches on unanswerable out-of-scope questions
                concept_fp += len(cq.matched_concepts)
                continue

            # Concept presence precision/recall/F1 on answerable gold questions
            if cq.matched_concepts:
                concept_tp += 1
            else:
                concept_fn += 1

            if cat == "typo_robustness":
                typo_total += 1
                if len(cq.matched_concepts) >= 1 and cq.goal is not None:
                    typo_ok += 1
                continue

            intent_total += 1
            is_lookup_match = cat == "lookup" and cq.intent in {"lookup", "definition", "numeric"}
            is_num_match = cat == "numeric" and cq.intent in {"numeric", "lookup"}
            is_mh_match = cat == "multi_hop" and cq.intent in {
                "lookup",
                "yes_no_eligibility",
                "numeric",
                "what_if",
            }
            if is_lookup_match or is_num_match or is_mh_match or cq.intent == cat:
                intent_ok += 1

    intent_acc = intent_ok / intent_total
    typo_acc = typo_ok / typo_total
    prec = concept_tp / max(1, concept_tp + concept_fp)
    rec = concept_tp / max(1, concept_tp + concept_fn)
    concept_f1 = 2 * prec * rec / max(1e-9, prec + rec)

    assert intent_acc >= 0.90, f"Intent accuracy {intent_acc:.3f} < 0.90"
    assert concept_f1 >= 0.90, (
        f"Concept-match F1 {concept_f1:.3f} < 0.90 (P={prec:.3f}, R={rec:.3f})"
    )
    assert typo_acc >= 0.85, f"Typo robustness {typo_acc:.3f} < 0.85"


def test_slots_scenario_fact_extraction_and_requirement_mode() -> None:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")

    q1 = compile_question(
        "Am I eligible for the End-Semester Exam with 71% attendance and approved Medical Leave?",
        ont,
        specs,
    )
    assert q1.intent == "yes_no_eligibility"
    preds = {f.predicate: f for f in q1.provided_facts}
    assert "attendance" in preds and preds["attendance"].args[1] == Num(71.0, "%")
    assert "medical_leave_approved" in preds and preds["medical_leave_approved"].truth == "true"
    assert q1.goal == PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Atom("yes")])

    q2 = compile_question(
        "What minimum End-Semester Examination marks do I need to pass if my CIA marks are 16?",
        ont,
        specs,
    )
    assert q2.mode == "requirement"
    assert q2.target_predicate == "ese_marks"
    assert any(
        f.predicate == "cia_marks" and f.args[1] == Num(16.0, "marks") for f in q2.provided_facts
    )


def test_querylang_parse_and_format_roundtrip() -> None:
    q_str = "?- exam_eligible(me, X) WITH attendance(me, 72%), medical_leave_approved(me)."
    parsed = parse_console_query(q_str)
    assert parsed.mode == "ask"
    assert parsed.goal == PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Var("X")])
    assert len(parsed.facts) == 2
    formatted = format_console_query(parsed.goal, parsed.facts, mode=parsed.mode)
    assert parse_console_query(formatted) == parsed

    req_q = parse_console_query(
        "REQUIRE(ese_marks) ?- course_passed(me, yes) WITH cia_marks(me, 16)."
    )
    assert req_q.mode == "requirement" and req_q.target_predicate == "ese_marks"

    for prefix, exp_mode in [
        ("WHY", "why"),
        ("WHY_NOT", "why_not"),
        ("WHAT_IF", "what_if"),
        ("ABDUCE", "abduce"),
    ]:
        pq = parse_console_query(f"{prefix} ?- eligible(me, yes).")
        assert pq.mode == exp_mode

    with pytest.raises(ValueError, match="Invalid query syntax"):
        parse_console_query("not a valid query")


def test_dialogue_multi_turn_memory_retraction_and_followup() -> None:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    session = DialogueSession(ont, specs)

    t1 = session.process_turn("My attendance is 72%, am I eligible for End-Semester Exam?")
    assert len(t1.accumulated_facts) == 1
    assert t1.accumulated_facts[0].predicate == "attendance"
    assert t1.accumulated_facts[0].args[1] == Num(72.0, "%")

    # Follow-up updates numeric value without repeating "attendance"
    t2 = session.process_turn("What if it is 78%?")
    att_facts = [f for f in t2.accumulated_facts if f.predicate == "attendance"]
    assert len(att_facts) == 1 and att_facts[0].args[1] == Num(78.0, "%")
    assert t2.compiled.goal is not None and t2.compiled.goal.predicate == "exam_eligible"

    # Retract attendance
    t3 = session.process_turn("forget my attendance")
    assert "attendance" in t3.retracted_predicates
    assert t3.accumulated_facts == []

    # Add and clear all
    session.process_turn("My CGPA is 8.5")
    t4 = session.process_turn("reset")
    assert t4.accumulated_facts == []


def test_ambiguous_question_triggers_clarification_instead_of_guessing() -> None:
    """Acceptance: ambiguous questions trigger clarification instead of guessing."""
    ont = Ontology(
        [
            Concept(id="tier1_fee", label="fee", synonyms=["waiver fee"], predicate="tier1_fee"),
            Concept(id="late_fee", label="fee", synonyms=["penalty fee"], predicate="late_fee"),
        ]
    )
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    session = DialogueSession(ont, specs)
    resp = session.process_turn("What is the fee?")
    assert resp.needs_clarification is True
    assert resp.clarification_question is not None
    assert "tier1_fee" in resp.clarification_options and "late_fee" in resp.clarification_options


def test_question_pipeline_no_hardcoded_domain_words_and_fallback_intent() -> None:
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    cands = classify_intent("xyzzy blorp quux", specs)
    assert cands[0].intent == "lookup"

    kb = KBStore()
    kb.add_fact(Fact(id="f1", predicate="custom_metric", args=[Atom("alice"), Num(10)]))
    trie = ConceptTrie.from_ontology_and_kb(kb=kb)
    assert "custom metric" in trie.vocabulary
    assert "alice" in trie.vocabulary
