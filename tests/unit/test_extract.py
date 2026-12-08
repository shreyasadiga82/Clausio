"""Unit and benchmark tests for Phase 3 declarative extraction engine."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from clausio.extract import (
    PatternSpec,
    ReviewQueue,
    compute_coverage,
    extract_document,
    extract_numbers,
    extract_ranges,
    load_patterns_from_directory,
    parse_comparator_phrase,
    parse_single_number,
    parse_word_number,
    populate_kb_from_items,
)
from clausio.extract.patterns import CompiledPattern, build_body_literals
from clausio.ingest import ingest_file
from clausio.kb import Atom, Fact, KBStore, Ontology, Provenance

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Numeric, word-number, ordinal, currency, duration, and range tests
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("phrase", "expected"),
    [
        ("seventy-five", 75.0),
        ("two hundred", 200.0),
        ("three", 3.0),
        ("twelfth", 12.0),
        ("one thousand five hundred", 1500.0),
    ],
)
def test_parse_word_numbers_and_ordinals(phrase: str, expected: float) -> None:
    assert parse_word_number(phrase) == expected


def test_extract_numbers_variants() -> None:
    text = (
        "Maintain seventy-five percent attendance, pay Rs. 5,000 or INR 1.5 lakh "
        "within 7 working days on the 8th attempt, scoring 85.5 marks."
    )
    nums = extract_numbers(text)
    vals_units = [(n.value, n.unit, n.is_ordinal) for n in nums]
    assert (75.0, "%", False) in vals_units
    assert (5000.0, "INR", False) in vals_units
    assert (150_000.0, "INR", False) in vals_units
    assert (7.0, "days", False) in vals_units
    assert (8.0, None, True) in vals_units
    assert (85.5, None, False) in vals_units


def test_extract_ranges_and_comparators() -> None:
    ranges = extract_ranges("Score between 65% and 75% or pay INR 1,00,001 to INR 5,00,000")
    assert len(ranges) == 2
    assert (ranges[0].low, ranges[0].high, ranges[0].unit) == (65.0, 75.0, "%")
    assert (ranges[1].low, ranges[1].high, ranges[1].unit) == (100001.0, 500000.0, "INR")

    assert parse_comparator_phrase("strictly below") == "<"
    assert parse_comparator_phrase("at least") == ">="
    assert parse_comparator_phrase("not exceeding") == "<="
    assert parse_comparator_phrase("greater than") == ">"
    assert parse_comparator_phrase("exactly") == "=="
    assert parse_single_number("1,250") == 1250.0
    assert parse_single_number("3rd") == 3.0


# ---------------------------------------------------------------------------
# Pattern compiler & overlap resolution tests
# ---------------------------------------------------------------------------


def test_pattern_dsl_alternatives_optional_and_overlap() -> None:
    spec_low = PatternSpec.model_validate(
        {
            "id": "p_low",
            "priority": 3,
            "pattern": "{METRIC:m} is {CMP:c} {PCT:v}",
            "emit": {
                "kind": "rule",
                "priority": 3,
                "head": {"predicate": "status", "args": ["Var:S", "Atom:flagged"]},
                "body": [
                    {"lit": "pos", "predicate": "{m|concept}", "args": ["Var:S", "Var:V"]},
                    {"lit": "compare", "op": "{c|op}", "left": "Var:V", "right": "{v|num}"},
                ],
            },
        }
    )
    spec_high = PatternSpec.model_validate(
        {
            "id": "p_high",
            "priority": 9,
            "pattern": "a candidate whose {METRIC:m} is {CMP:c} {PCT:v} shall (not|NOT) pass",
            "emit": {
                "kind": "rule",
                "priority": 9,
                "head": {"predicate": "passed", "args": ["Var:S", "Atom:no"]},
                "body": [
                    {"lit": "pos", "predicate": "{m|concept}", "args": ["Var:S", "Var:V"]},
                    {"lit": "compare", "op": "{c|op}", "left": "Var:V", "right": "{v|num}"},
                ],
            },
        }
    )
    from clausio.ingest.structure import Clause, Document

    doc = Document(
        id="test_doc",
        title="Test",
        source_path="test.txt",
        pages=1,
        clauses=[
            Clause(
                id="1.1",
                text="a candidate whose attendance is below 75% shall not pass.",
                raw_text="1.1 a candidate whose attendance is below 75% shall not pass.",
                page=1,
                level=2,
            )
        ],
    )
    report = extract_document(
        doc,
        [spec_low, spec_high],
        Ontology.from_directory(ROOT / "ontology", include_examples=True),
    )
    assert len(report.items) == 1
    assert report.items[0].pattern_id == "p_high"
    assert report.items[0].rule is not None
    assert report.items[0].rule.source.clause_id == "1.1"


def test_pattern_compiler_errors() -> None:
    with pytest.raises(ValueError, match="Unclosed"):
        CompiledPattern(
            PatternSpec.model_validate(
                {
                    "id": "bad1",
                    "pattern": "hello {NUM",
                    "emit": {"kind": "fact", "head": {"predicate": "x", "args": []}},
                }
            )
        )
    with pytest.raises(ValueError, match="Unknown pattern placeholder"):
        CompiledPattern(
            PatternSpec.model_validate(
                {
                    "id": "bad2",
                    "pattern": "hello {MAGIC:x}",
                    "emit": {"kind": "fact", "head": {"predicate": "x", "args": []}},
                }
            )
        )
    lits = build_body_literals([], {})
    assert lits == []


# ---------------------------------------------------------------------------
# Gold extraction precision/recall & coverage tests
# ---------------------------------------------------------------------------


def test_extraction_precision_recall_and_provenance_on_corpus() -> None:
    """Acceptance: precision >= 0.90, recall >= 0.80, every item has provenance, coverage report."""
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=True)
    gold_raw = json.loads(
        (ROOT / "data" / "gold" / "extraction_labels.json").read_text(encoding="utf-8")
    )
    labels = gold_raw["labels"]

    docs = {
        "academic_regulations": ingest_file(ROOT / "data" / "corpus" / "academic_regulations.docx"),
        "scholarship_fee_policy": ingest_file(
            ROOT / "data" / "corpus" / "scholarship_fee_policy.pdf"
        ),
        "lab_hostel_conduct_policy": ingest_file(
            ROOT / "data" / "corpus" / "lab_hostel_conduct_policy.docx"
        ),
    }
    reports = {d: extract_document(doc, pats, ont, tpats) for d, doc in docs.items()}

    # Every item must carry valid provenance
    for doc_id, rep in reports.items():
        assert rep.coverage.clause_coverage_pct > 0.0
        assert rep.table_items_count >= 1
        for item in rep.items:
            obj = item.rule if item.rule is not None else item.fact
            assert obj is not None
            assert obj.source.doc_id == doc_id
            assert obj.source.page >= 1
            assert obj.source.clause_id != ""
            assert obj.source.span_text != ""

    # Verify exception link 4.3 -> 4.2 in academic_regulations
    r43_items = [it for it in reports["academic_regulations"].items if it.clause_id == "4.3"]
    assert len(r43_items) == 1 and r43_items[0].rule is not None
    assert r43_items[0].rule.exception_of is not None

    extracted_gold_tuples = {
        (
            doc_id,
            it.clause_id,
            it.item_type,
            it.rule.head.predicate if it.rule else (it.fact.predicate if it.fact else ""),
        )
        for doc_id, rep in reports.items()
        for it in rep.items
    }
    gold_tuples = {
        (lbl["doc_id"], lbl["clause_id"], lbl["expected_type"], lbl["expected_predicate"])
        for lbl in labels
    }
    gold_clauses = {(lbl["doc_id"], lbl["clause_id"]) for lbl in labels}
    pred_on_gold_clauses = {t for t in extracted_gold_tuples if (t[0], t[1]) in gold_clauses}

    tp = len(pred_on_gold_clauses & gold_tuples)
    precision = tp / len(pred_on_gold_clauses)
    recall = tp / len(gold_tuples)

    assert precision >= 0.90, f"Extraction precision {precision:.3f} < 0.90"
    assert recall >= 0.80, f"Extraction recall {recall:.3f} < 0.80"

    # Populate KBStore from extracted items
    store = KBStore()
    for rep in reports.values():
        populate_kb_from_items(store, rep.items)
    assert len(store.facts) + len(store.rules) >= 60


# ---------------------------------------------------------------------------
# Coverage ranking & ReviewQueue tests
# ---------------------------------------------------------------------------


def test_coverage_ranks_normative_clauses_higher() -> None:
    from clausio.ingest.structure import Clause, Document

    doc = Document(
        id="cov",
        title="Cov",
        source_path="cov.txt",
        pages=1,
        clauses=[
            Clause(
                id="1.1",
                text="Background commentary only.",
                raw_text="1.1 Background.",
                page=1,
                level=2,
            ),
            Clause(
                id="1.2",
                text="Students shall not enter unless attendance is at least 75%.",
                raw_text="1.2 ...",
                page=1,
                level=2,
            ),
        ],
    )
    cov = compute_coverage(doc, set())
    assert cov.clause_coverage_pct == 0.0
    assert cov.unmatched_ranked[0].clause_id == "1.2"
    assert cov.unmatched_ranked[0].importance_score > cov.unmatched_ranked[1].importance_score


def test_review_queue_accept_edit_reject_manual_and_export(tmp_path: Path) -> None:
    doc = ingest_file(ROOT / "data" / "corpus" / "academic_regulations.docx")
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=True)
    rep = extract_document(
        doc, pats, Ontology.from_directory(ROOT / "ontology", include_examples=True), tpats
    )

    rq = ReviewQueue(rep.items)
    rule_items = [it for it in rq.list_items() if it.item_type == "rule"]
    fact_items = [it for it in rq.list_items() if it.item_type == "fact"]
    assert rule_items and fact_items

    rq.accept(rule_items[0].id)
    rq.reject(rule_items[1].id)
    rq.edit_rule(
        rule_items[2].id,
        'rule R_CUSTOM priority=8 source="9.9": IF student(S) THEN verified(S)',
    )
    rq.edit_fact(
        fact_items[0].id,
        Fact(
            id=fact_items[0].id,
            predicate="manual_fact",
            args=[Atom("x")],
            source=Provenance(doc_id="academic_regulations", clause_id="1.1"),
        ),
    )
    rq.add_manual_rule(
        'rule R_MANUAL priority=5 source="10.1": IF extra(S) THEN approved(S)',
        doc_id="academic_regulations",
    )
    rq.add_manual_fact(Fact(id="F_MANUAL", predicate="campus_open", args=[Atom("yes")]))

    assert len(rq.list_items("accepted")) == 1
    assert len(rq.list_items("rejected")) == 1

    out_rl = tmp_path / "manual_rules.rl"
    exported = rq.export_manual_rules(out_rl)
    assert exported == 2
    assert "R_CUSTOM" in out_rl.read_text(encoding="utf-8")

    store = KBStore()
    applied = rq.apply_to_store(store)
    assert applied == 5  # 1 accepted + 2 edited + 2 added manual
    assert "R_MANUAL" in store.rules
    assert "F_MANUAL" in store.facts

    with pytest.raises(KeyError):
        rq.accept("nonexistent")


def test_extract_engine_remains_domain_agnostic() -> None:
    """Verify no corpus domain terms are hardcoded inside src/clausio/extract/."""
    forbidden_domain_words = {"cgpa", "scholarship", "hostel", "kettle", "capstone", "tuition"}
    for py_file in (ROOT / "src" / "clausio" / "extract").glob("*.py"):
        content = py_file.read_text(encoding="utf-8").lower()
        for word in forbidden_domain_words:
            assert word not in content, f"Hardcoded domain term '{word}' found in {py_file.name}"
