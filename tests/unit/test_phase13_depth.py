"""Phase 13 unit & API depth tests: multi-turn follow-ups, cross-doc comparison, rule explain, teach diff, and p95 latency."""

from __future__ import annotations

import math
import time
from pathlib import Path

from eval.run_eval import load_dev_questions, load_full_workspace
from fastapi.testclient import TestClient

from clausio.answer import compose_answer
from clausio.api.main import create_app
from clausio.infer import Engine
from clausio.question import DialogueSession, compile_question


def test_multiturn_followup_inheritance() -> None:
    """Multi-turn follow-ups ('and if my attendance were 80?') inherit goal predicate and update session facts."""
    kb, ont, specs = load_full_workspace()
    eng = Engine(kb, ontology=ont)
    session = DialogueSession(ont, specs, kb=kb)

    r1 = session.process_turn("Am I eligible for the End-Semester Exam with 70% attendance?")
    c1 = compose_answer(r1.compiled, eng)
    assert r1.compiled.goal is not None
    assert r1.compiled.goal.predicate == "exam_eligible"
    assert c1.verdict == "no"

    r2 = session.process_turn("and if my attendance were 80?")
    assert r2.compiled.goal is not None
    assert r2.compiled.goal.predicate == "exam_eligible"
    assert any(
        f.predicate == "attendance" and getattr(f.args[1], "value", None) == 80.0
        for f in r2.accumulated_facts
    )
    c2 = compose_answer(r2.compiled, eng)
    assert c2.verdict == "yes"

    r3 = session.process_turn("what if I also have medical leave approved?")
    assert r3.compiled.goal is not None
    assert r3.compiled.goal.predicate == "exam_eligible"
    assert len(r3.accumulated_facts) >= 2


def test_cross_document_comparison_aggregation() -> None:
    """Cross-document questions compare matching numeric rules/facts across >=2 documents."""
    kb, ont, specs = load_full_workspace()
    eng = Engine(kb, ontology=ont)
    cq = compile_question("Which policy has the higher penalty?", ont, intent_specs=specs, kb=kb)
    card = compose_answer(cq, eng)

    assert not card.abstained
    assert card.verdict == "value"
    cited_docs = {c.doc_id for c in card.citations if c.doc_id}
    assert len(cited_docs) >= 2
    assert "lab_hostel_conduct_policy" in card.one_line_answer
    assert "10000" in card.one_line_answer


def test_explain_specific_rule_and_teach_clausio(tmp_path: Path) -> None:
    """Verify POST /explain/rule returns sibling/defeat diagnostics and POST /rules/teach computes before/after diff."""
    app = create_app(
        preload_corpus=True,
        require_auth=False,
        db_path=tmp_path / "phase13_depth.db",
    )
    client = TestClient(app)

    # 1. Establish a session where medical exception (4.3) defeats default attendance bar (4.2)
    ask_res = client.post(
        "/ask",
        json={
            "question": "What if my attendance is 68% and I have approved Medical Leave for the End-Semester Exam?",
            "session_id": "p13_s",
        },
    )
    assert ask_res.status_code == 200
    assert ask_res.json()["answer_card"]["verdict"] == "yes"

    # 2. Ask why-not on rule R_academic_regulations_4_2_15 and verify sibling diagnostics
    ex_res = client.post(
        "/explain/rule",
        json={
            "rule_id": "R_academic_regulations_4_2_15",
            "goal_predicate": "exam_eligible",
            "session_id": "p13_s",
        },
    )
    assert ex_res.status_code == 200
    ex_body = ex_res.json()
    assert ex_body["status"] in {"failed_premise", "defeated"}
    assert len(ex_body["siblings"]) >= 2
    assert any(s["status"] == "fired" for s in ex_body["siblings"])

    # Verify explicit defeat explanation when no-stacking rule overrides Tier 1 merit rule
    ask_def = client.post(
        "/ask",
        json={
            "question": "Can a student with family income INR 80,000, CGPA 9.20, and 0 active backlogs receive Tier 1 scholarship?",
            "session_id": "p13_def",
        },
    )
    assert ask_def.status_code == 200
    ex_def = client.post(
        "/explain/rule",
        json={
            "rule_id": "R_scholarship_fee_policy_3_1_4",
            "goal_predicate": "scholarship_eligible",
            "session_id": "p13_def",
        },
    )
    assert ex_def.status_code == 200
    assert ex_def.json()["status"] == "defeated"
    assert ex_def.json()["defeated_by"] == "R_SCHOL_NO_STACK_INCOME"

    # 3. Teach Clausio a new higher-priority rule and check Before vs After diff
    teach_res = client.post(
        "/rules/teach",
        json={
            "question": "Am I eligible for the End-Semester Exam with 59% attendance?",
            "session_id": "p13_teach",
            "dsl_text": (
                'rule R_TEST_TEACH kind=strict priority=15 source="manual_override":\n'
                "  IF attendance(S, A) AND A >= 59\n"
                "  THEN exam_eligible(S, yes)"
            ),
        },
    )
    assert teach_res.status_code == 200
    t_body = teach_res.json()
    assert t_body["validation"]["valid"] is True
    assert t_body["before_card"]["verdict"] == "no"
    assert t_body["after_card"]["verdict"] == "yes"
    assert t_body["changed"] is True


def test_three_doc_query_p95_latency_under_300ms() -> None:
    """Warm p95 end-to-end query compilation + inference + composition latency < 300 ms across 3 docs."""
    kb, ont, specs = load_full_workspace()
    eng = Engine(kb, ontology=ont)
    qs = load_dev_questions()
    latencies_ms: list[float] = []

    # Warm-up pass
    cq0 = compile_question(qs[0]["question"], ont, intent_specs=specs, kb=kb)
    compose_answer(cq0, eng)

    for q in qs[:60]:
        t0 = time.perf_counter()
        cq = compile_question(q["question"], ont, intent_specs=specs, kb=kb)
        compose_answer(cq, eng)
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)

    latencies_ms.sort()
    p95_idx = min(len(latencies_ms) - 1, math.ceil(0.95 * len(latencies_ms)) - 1)
    p95_ms = latencies_ms[p95_idx]
    assert p95_ms < 300.0, f"Three-doc p95 latency {p95_ms:.1f} ms >= 300 ms"
