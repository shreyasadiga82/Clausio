"""Phase 11 tests verifying Universal Clause Compiler, Concept Induction, Held-Out Accuracy, and Review Drafts."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from clausio.api.main import create_app
from clausio.extract import extract_document, load_patterns_from_directory, populate_kb_from_items
from clausio.ingest import ingest_file
from clausio.kb import KBStore, Ontology, induce_ontology_from_document

ROOT = Path(__file__).resolve().parents[2]


def _rule_threshold_sig(rule: object) -> tuple[str, str, tuple[tuple[object, ...], ...]]:
    from clausio.kb.schema import Rule

    assert isinstance(rule, Rule)
    thresh: list[tuple[object, ...]] = []
    for lit in rule.body:
        if hasattr(lit, "op"):
            thresh.append((lit.op, getattr(lit.right, "value", None)))
        elif hasattr(lit, "low"):
            thresh.append(
                ("between", getattr(lit.low, "value", None), getattr(lit.high, "value", None))
            )
    return (rule.source.doc_id, rule.source.clause_id, tuple(thresh))


def test_universal_compiler_retains_80pct_without_curated_packs() -> None:
    """With curated packs removed, universal compiler retains >= 80% of curated rule thresholds on sample corpus."""
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=True)

    docs = [
        ingest_file(ROOT / "data" / "corpus" / "academic_regulations.docx"),
        ingest_file(ROOT / "data" / "corpus" / "scholarship_fee_policy.pdf"),
        ingest_file(ROOT / "data" / "corpus" / "lab_hostel_conduct_policy.docx"),
    ]
    cur_reps = [extract_document(d, pats, ont, tpats) for d in docs]
    uni_reps = [extract_document(d, [], None, []) for d in docs]

    cur_sigs = {
        _rule_threshold_sig(it.rule) for r in cur_reps for it in r.items if it.rule is not None
    }
    uni_sigs = {
        _rule_threshold_sig(it.rule) for r in uni_reps for it in r.items if it.rule is not None
    }

    matched = len(cur_sigs & uni_sigs)
    ratio = matched / max(1, len(cur_sigs))
    assert ratio >= 0.80, (
        f"Universal-only threshold retention {ratio:.3f} ({matched}/{len(cur_sigs)}) < 0.80"
    )


def test_heldout_documents_rule_precision_recall_and_concept_induction() -> None:
    """Acceptance: rule recall >= 60%, precision >= 85% on held-out docs + concept induction."""
    labels = json.loads((ROOT / "data" / "heldout" / "labels.json").read_text(encoding="utf-8"))[
        "labels"
    ]
    heldout_files = {
        fp.stem: fp
        for fp in sorted((ROOT / "data" / "heldout").iterdir())
        if fp.is_file() and fp.suffix.lower() in {".docx", ".pdf"}
    }
    assert set(heldout_files) >= {
        "hr_leave_attendance_policy",
        "bank_loan_terms",
        "library_equipment_policy",
        "assignment_aid201a_spec",
    }

    store = KBStore()
    reports = {}
    for doc_id, fpath in heldout_files.items():
        doc = ingest_file(fpath)
        # Strictly zero curated packs / zero preloaded ontology
        rep = extract_document(doc, [], None, [])
        reports[doc_id] = rep
        for item in rep.items:
            obj = item.rule if item.rule is not None else item.fact
            assert obj is not None
            assert obj.source.doc_id == doc_id
            assert obj.source.page >= 1
            assert obj.source.clause_id != ""
        populate_kb_from_items(store, rep.items)
        induced = induce_ontology_from_document(doc, store)
        assert len(induced) >= 2

    # Concept induction must automatically detect percentage, INR, duration units without hand-written YAML
    units_found = {c.unit for c in store.concepts.values() if c.unit}
    assert "%" in units_found
    assert any(u in units_found for u in ("days", "months"))

    # Evaluate rule/fact precision & recall against data/heldout/labels.json
    rule_labels = [lbl for lbl in labels if lbl["expected_type"] == "rule"]
    fact_labels = [lbl for lbl in labels if lbl["expected_type"] == "fact"]

    rule_hits = 0
    precision_total = 0
    precision_ok = 0

    for lbl in rule_labels:
        rep = reports[lbl["doc_id"]]
        cand_rules = [
            it.rule for it in rep.items if it.rule is not None and it.clause_id == lbl["clause_id"]
        ]
        if not cand_rules:
            continue
        precision_total += 1
        matched_this = False
        for r in cand_rules:
            kind_ok = r.kind == lbl["expected_kind"]
            out_ok = lbl["expected_outcome"] is None or (
                len(r.head.args) >= 2
                and getattr(r.head.args[1], "value", None) == lbl["expected_outcome"]
            )
            exc_ok = (not lbl.get("requires_exception_of")) or (r.exception_of is not None)
            if kind_ok and out_ok and exc_ok:
                matched_this = True
                break
        if matched_this:
            rule_hits += 1
            precision_ok += 1

    for lbl in fact_labels:
        rep = reports[lbl["doc_id"]]
        assert any(it.fact is not None and it.clause_id == lbl["clause_id"] for it in rep.items), (
            f"Missing held-out fact for {lbl['doc_id']} {lbl['clause_id']}"
        )

    recall = rule_hits / len(rule_labels)
    precision = precision_ok / max(1, precision_total)
    assert recall >= 0.60, f"Held-out rule recall {recall:.3f} < 0.60"
    assert precision >= 0.85, f"Held-out rule precision {precision:.3f} < 0.85"


def test_unmatched_normative_clauses_enter_review_queue_with_draft_and_persist(
    tmp_path: Path,
) -> None:
    """Every unmatched normative clause enters ReviewQueue with suggested_dsl and Rule Studio edit persists."""
    db_file = tmp_path / "phase11_review.db"
    pack_path = tmp_path / "accepted_pack.rl"
    app = create_app(preload_corpus=False, require_auth=False, db_path=db_file)
    app.state.clausio.accepted_pack_path = pack_path
    client = TestClient(app)

    doc_path = ROOT / "data" / "heldout" / "assignment_aid201a_spec.docx"
    with doc_path.open("rb") as fh:
        up = client.post(
            "/documents",
            files={
                "file": (
                    "assignment_aid201a_spec.docx",
                    fh,
                    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                )
            },
        )
    assert up.status_code == 200
    unmatched_norm = [
        u
        for u in up.json()["extraction"]["coverage"]["unmatched_ranked"]
        if u["importance_score"] > 0
    ]
    assert len(unmatched_norm) >= 1
    assert all(u["suggested_dsl"] for u in unmatched_norm)

    review_items = client.get("/review").json()
    drafts = [it for it in review_items if it["pattern_id"] == "universal_draft"]
    assert len(drafts) == len(unmatched_norm)
    assert all(it.get("suggested_dsl") for it in drafts)

    # Accept/Edit first draft and verify persistence into accepted_pack.rl
    target = drafts[0]
    edit_res = client.post(
        f"/review/{target['id']}",
        json={
            "action": "edit",
            "dsl_text": 'rule R_ACCEPTED_AID priority=7 source="p_2": IF report(S) THEN formatting_compliant(S, yes)',
        },
    )
    assert edit_res.status_code == 200
    assert pack_path.is_file()
    assert "R_ACCEPTED_AID" in pack_path.read_text(encoding="utf-8")
