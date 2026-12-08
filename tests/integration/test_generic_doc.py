"""Integration tests proving Clausio builds a live queryable KB from ANY arbitrary uploaded document (zero demo data, zero NLP/RAG)."""

from __future__ import annotations

from pathlib import Path

from docx import Document as DocxDocument
from fastapi.testclient import TestClient

from clausio.api.main import create_app


def test_arbitrary_uploaded_docx_kb_extraction_and_reasoning(tmp_path: Path) -> None:
    """Upload a brand-new DOCX (with tables, limits, key-values, prohibitions) into a clean empty workspace and answer questions."""
    app = create_app(preload_corpus=False, db_path=tmp_path / "generic_doc.db")
    client = TestClient(app)

    boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.test", "name": "Admin", "password": "AdminPassword123!"},
    )
    assert boot.status_code == 200

    # Confirm 0 concepts, 0 facts, 0 rules, 0 documents on clean empty boot
    kb_empty = client.get("/kb").json()
    assert kb_empty.get("doc_ids") == []
    assert kb_empty["rules"] == []
    assert kb_empty["facts"] == []
    assert kb_empty["concepts"] == []

    # Verify Eval endpoint does NOT serve stale demo stats prior to running evaluation
    ev_init = client.get("/eval/results").json()
    assert ev_init["evaluated"] is False
    assert ev_init["total_questions"] == 0

    # Build a real portable DOCX specification matching real-world assignment documents
    docx_path = tmp_path / "project_assignment_spec.docx"
    d = DocxDocument()
    d.add_heading("Assignment - 1 Specification", level=1)
    tbl = d.add_table(rows=5, cols=4)
    rows_meta = [
        ("Course Code", "AID201A", "Course Title", "Artificial Intelligence"),
        ("Department", "Computer Science and Engineering", "Programme", "B. Tech."),
        ("Section", "Component", "Max Marks", "Weight"),
        ("A", "Document Processing and Knowledge Base Construction", "3", "20%"),
        ("A", "Question Processing and Information Retrieval", "7", "47%"),
    ]
    for r_idx, row_vals in enumerate(rows_meta):
        for c_idx, val in enumerate(row_vals):
            tbl.rows[r_idx].cells[c_idx].text = val

    d.add_paragraph("Maximum marks is 15.")
    d.add_paragraph("Restrict your report to a maximum of 6 pages.")
    d.add_paragraph("Submission Date: 20th Nov 2026")
    d.add_paragraph("Submission after the due date is not permitted.")
    d.add_paragraph(
        "Students must design an AI-based Document QA system. "
        "NLP and RAG techniques should not be used."
    )
    d.save(docx_path)

    with docx_path.open("rb") as fh:
        up = client.post(
            "/documents", files={"file": ("project_assignment_spec.docx", fh, "text/plain")}
        )
    assert up.status_code == 200
    ext = up.json()["extraction"]
    assert ext["facts_count"] >= 8
    assert ext["table_items_count"] >= 3

    kb_live = client.get("/kb").json()
    assert len(kb_live["facts"]) >= 8
    assert len(kb_live["concepts"]) >= 4
    # Zero preloaded academic corpus leakage
    assert all(c["id"] != "medical_leave_approved" for c in kb_live["concepts"])

    # Ask grounded questions strictly derived from the newly uploaded document
    q_cases = [
        ("What is the submission date?", "value", "20th Nov 2026"),
        ("What is the maximum marks?", "value", "15"),
        ("How many pages is the report restricted to?", "value", "6"),
        ("Are NLP and RAG allowed?", "no", "prohibited"),
        ("Can I submit after the due date?", "no", "prohibited"),
        ("What is the course code?", "value", "AID201A"),
        ("How many marks for Question Processing and Information Retrieval?", "value", "7"),
    ]
    for question, expected_verdict, expected_substr in q_cases:
        res = client.post("/ask", json={"question": question}).json()
        card = res["answer_card"]
        assert card["abstained"] is False, (
            f"Unexpectedly abstained on: {question} ({res['query_text']})"
        )
        assert card["verdict"] == expected_verdict, (
            f"{question}: {card['verdict']} != {expected_verdict}"
        )
        assert expected_substr.lower() in card["one_line_answer"].lower(), (
            f"{question}: expected {expected_substr!r} in {card['one_line_answer']!r}"
        )
        assert len(card["citations"]) >= 1
        assert len(card["proof_trees"]) >= 1

    # Unrelated question MUST cleanly abstain
    unans = client.post("/ask", json={"question": "What is the cafeteria pizza price?"}).json()
    assert unans["answer_card"]["abstained"] is True
    assert unans["answer_card"]["verdict"] == "abstain"


def test_arbitrary_uploaded_policy_txt_and_warranty_rules(tmp_path: Path) -> None:
    """Upload an arbitrary synthetic HR & warranty TXT policy into an empty workspace and query it cleanly."""
    app = create_app(preload_corpus=False, db_path=tmp_path / "generic_txt_policy.db")
    client = TestClient(app)

    boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.test", "name": "Admin", "password": "AdminPassword123!"},
    )
    assert boot.status_code == 200

    policy_txt = (
        "ACME Employee & Equipment Warranty Policy\n\n"
        "1.1 Maximum annual leave is 18 days.\n\n"
        "1.2 Warranty Coverage: 24 months.\n\n"
        "1.3 Minimum tenure for remote sabbatical is 36 months.\n\n"
        "1.4 Third-party unauthorized repair is not permitted.\n\n"
        "1.5 If warranty seal is broken then claim rejection applies.\n"
    )
    txt_file = tmp_path / "acme_hr_warranty_policy.txt"
    txt_file.write_text(policy_txt, encoding="utf-8")

    with txt_file.open("rb") as fh:
        up = client.post(
            "/documents",
            files={"file": ("acme_hr_warranty_policy.txt", fh, "text/plain")},
        )
    assert up.status_code == 200
    ext = up.json()["extraction"]
    assert ext["facts_count"] >= 4
    assert ext["rules_count"] >= 1

    cases = [
        ("What is the maximum annual leave?", "value", "18"),
        ("What is the warranty coverage?", "value", "24 months"),
        ("What is the minimum tenure for remote sabbatical?", "value", "36"),
        ("Is third-party unauthorized repair allowed?", "no", "prohibited"),
    ]
    for question, expected_verdict, expected_substr in cases:
        res = client.post("/ask", json={"question": question}).json()
        card = res["answer_card"]
        assert card["abstained"] is False, f"Unexpectedly abstained on: {question}"
        assert card["verdict"] == expected_verdict, (
            f"{question}: {card['verdict']} != {expected_verdict}"
        )
        assert expected_substr.lower() in card["one_line_answer"].lower()
        assert len(card["citations"]) >= 1
        assert len(card["proof_trees"]) >= 1

    # Out-of-scope query must safely abstain
    out_of_scope = client.post(
        "/ask", json={"question": "What is the corporate jet parking fee?"}
    ).json()
    assert out_of_scope["answer_card"]["abstained"] is True
    assert out_of_scope["answer_card"]["verdict"] == "abstain"
