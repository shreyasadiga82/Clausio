"""Comprehensive unit and performance tests for Phase 2 KB core (schema, DSL, ontology, store, validate)."""

from __future__ import annotations

import time
from pathlib import Path

import pytest

from clausio.kb import (
    AggregateLiteral,
    Atom,
    BetweenLiteral,
    CompareLiteral,
    Compound,
    Concept,
    DSLParseError,
    Fact,
    KBStore,
    NegLiteral,
    Num,
    Ontology,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    Str,
    UnitConversionError,
    Var,
    VarTerm,
    are_compatible_units,
    convert_unit,
    format_fact,
    format_rule,
    format_rules,
    normalize_unit,
    parse_program,
    parse_rule,
    parse_rules,
    validate_kb,
)

ROOT = Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------------------
# Schema tests
# ---------------------------------------------------------------------------


def test_schema_terms_and_provenance() -> None:
    prov = Provenance(doc_id="acad", page=2, clause_id="4.2", span_text="attendance < 75%")
    a = Atom("yes")
    v = Var("S")
    n = Num(75, "%")
    s = Str("hello")
    c = Compound("pair", [a, n])
    assert a.term_type == "atom"
    assert v.term_type == "var"
    assert (n.value, n.unit) == (75.0, "%")
    assert s.value == "hello"
    assert c.functor == "pair" and len(c.args) == 2
    assert prov.clause_id == "4.2"


def test_schema_fact_and_rule_defaults() -> None:
    f = Fact(id="F1", predicate="attendance", args=[Atom("alice"), Num(72, "%")])
    assert f.truth == "true"
    assert f.confidence == 1.0
    r = Rule(
        id="R1",
        head=PredicateAtom(predicate="eligible", args=[Var("S"), Atom("yes")]),
        body=[PosLiteral(atom=PredicateAtom(predicate="student", args=[Var("S")]))],
    )
    assert r.priority == 1
    assert r.kind == "defeasible"
    assert r.exception_of is None


# ---------------------------------------------------------------------------
# Rule DSL parser & round-trip tests
# ---------------------------------------------------------------------------


ROUNDTRIP_CASES = [
    """
    rule R12 priority=5 source="4.2":
      IF student(S) AND attendance(S, A) AND A < 75
      THEN exam_eligible(S, no)
    """,
    """
    rule R12e priority=9 exception_of=R12 source="4.3":
      IF medical_leave_approved(S)
      THEN exam_eligible(S, yes)
    """,
    """
    rule R_STRICT priority=10 kind=strict source="4.5" doc="acad" page=2:
      IF student(S) AND attendance(S, A) AND A < 60%
      THEN exam_eligible(S, no)
    """,
    """
    rule R_NAF priority=3 source="6.2":
      IF student(S) AND grade(S, "F") AND NOT detained(S)
      THEN supplementary_eligible(S, yes)
    """,
    """
    rule R_ARITH priority=4 source="4.3":
      IF days_late(S, D) AND D > 15 AND Extra is (D - 15) * 100 AND Fee is 2500 + Extra
      THEN late_fee(S, Fee)
    """,
    """
    rule R_BETWEEN priority=4 source="4.3":
      IF student(S) AND attendance(S, A) AND A between 65% and 74%
      THEN condonable(S, yes)
    """,
    """
    rule R_AGG priority=5 source="6.1":
      IF student(S) AND count(C, (backlog(S, C) AND active(C)), N) AND N >= 3
      THEN promoted(S, no)
    """,
    """
    rule R_COMPOUND priority=2 source="1.1":
      IF record(S, pair(math, 85[marks])) AND Total is 85 + -5
      THEN checked(S, Total)
    """,
    """
    rule R_FACT_STYLE priority=1 source="1.0":
      THEN base_tuition(200000[INR])
    """,
]


@pytest.mark.parametrize("dsl_text", ROUNDTRIP_CASES)
def test_dsl_roundtrip_single_rule(dsl_text: str) -> None:
    rule = parse_rule(dsl_text)
    printed = format_rule(rule)
    reparsed = parse_rule(printed)
    assert reparsed == rule


def test_dsl_multi_rule_program_with_comments_and_facts() -> None:
    program = """
    # Academic eligibility rules
    fact F1 source="1.1" doc="acad" page=1 askable=true: student(alice).
    fact F2 truth=false confidence=0.9: detained(alice).

    rule R1 priority=5 source="4.2":
      IF student(S) AND attendance(S, A) AND A < 75
      THEN exam_eligible(S, no)

    // Exception rule
    rule R2 priority=9 exception_of=R1 source="4.3":
      IF medical_leave_approved(S)
      THEN exam_eligible(S, yes)
    """
    rules, facts = parse_program(program)
    assert len(rules) == 2
    assert len(facts) == 2
    assert facts[0].askable is True
    assert facts[1].truth == "false" and facts[1].confidence == 0.9
    assert format_fact(facts[0]) == 'fact F1 askable=true source="1.1" doc="acad": student(alice).'
    assert parse_rules(format_rules(rules)) == rules


@pytest.mark.parametrize("agg_func", ["count", "sum", "min", "max", "avg"])
def test_dsl_all_aggregates_roundtrip(agg_func: str) -> None:
    text = f"rule RA priority=1:\n  IF student(S) AND {agg_func}(V, score(S, V), R)\n  THEN summary(S, R)"
    r = parse_rule(text)
    assert isinstance(r.body[1], AggregateLiteral)
    assert r.body[1].func == agg_func
    assert parse_rule(format_rule(r)) == r


@pytest.mark.parametrize("cmp_op", ["<", "<=", ">", ">=", "==", "!="])
def test_dsl_all_comparators_roundtrip(cmp_op: str) -> None:
    text = f"rule RC priority=1:\n  IF val(X) AND X {cmp_op} 10\n  THEN ok(X)"
    r = parse_rule(text)
    assert isinstance(r.body[1], CompareLiteral)
    assert r.body[1].op == cmp_op
    assert parse_rule(format_rule(r)) == r


@pytest.mark.parametrize(
    ("bad_dsl", "expected_line", "hint_substr"),
    [
        ("rule R1 priority=5\n  IF a(X)\n  THEN b(X)", 2, ":"),
        ("rule R1:\n  IF a(X) and b(X)\n  THEN c(X)", 2, "AND"),
        ("rule R1:\n  IF a(X) AND X = 5\n  THEN b(X)", 2, "=="),
        ("rule R1:\n  IF a(X)\n  b(X)", 3, "THEN"),
        ('rule R1:\n  IF a("unterminated)\n  THEN b(X)', 2, "quote"),
        ("rule R1:\n  IF BadPred(X)\n  THEN ok(X)", 2, "lowercase"),
        ("rule R1:\n  IF 10 is X + 1\n  THEN ok(X)", 2, "variable"),
        ("rule R1:\n  IF a(X) @\n  THEN b(X)", 2, "Remove invalid"),
    ],
)
def test_dsl_syntax_errors_include_line_col_and_hint(
    bad_dsl: str, expected_line: int, hint_substr: str
) -> None:
    with pytest.raises(DSLParseError) as exc_info:
        parse_rule(bad_dsl)
    err = exc_info.value
    assert err.line == expected_line
    assert err.column >= 1
    assert err.suggestion is not None and hint_substr in str(err)


# ---------------------------------------------------------------------------
# Ontology & unit conversion tests
# ---------------------------------------------------------------------------


def test_ontology_load_directory_and_isa_closure() -> None:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    assert len(ont.concepts) >= 35
    assert ont.is_a("ug_student", "student")
    assert ont.is_a("pg_student", "student")
    assert ont.is_a("final_year_student", "student")
    assert "student" in ont.ancestors("ug_student")
    assert {"ug_student", "pg_student", "final_year_student"} <= ont.descendants("student")
    assert "attendance" in ont.resolve_synonym("class attendance")
    assert "family_income" in ont.resolve_synonym("household income")


def test_ontology_cycle_safe_isa() -> None:
    ont = Ontology(
        [
            Concept(id="a", label="A", parents=["b"]),
            Concept(id="b", label="B", parents=["a"]),
        ]
    )
    assert ont.ancestors("a") == {"b"}
    assert ont.descendants("a") == {"b"}


@pytest.mark.parametrize(
    ("val", "u_from", "u_to", "expected"),
    [
        (1.5, "lakh", "INR", 150_000.0),
        (200_000.0, "INR", "lakh", 2.0),
        (1.0, "crore", "lakh", 100.0),
        (48.0, "hours", "days", 2.0),
        (2.0, "weeks", "days", 14.0),
        (1.0, "months", "days", 30.0),
        (1.0, "years", "days", 365.0),
        (75.0, "%", "percent", 75.0),
    ],
)
def test_unit_conversions(val: float, u_from: str, u_to: str, expected: float) -> None:
    assert convert_unit(val, u_from, u_to) == pytest.approx(expected)


def test_unit_helpers_and_errors() -> None:
    assert normalize_unit("percent") == "%"
    assert normalize_unit("Rs.") == "INR"
    assert are_compatible_units("INR", "lakh") is True
    assert are_compatible_units("INR", "days") is False
    with pytest.raises(UnitConversionError):
        convert_unit(10.0, "INR", "days")
    with pytest.raises(UnitConversionError):
        convert_unit(10.0, "widgets", "INR")


# ---------------------------------------------------------------------------
# KBStore CRUD, indexing, versioning, diff, JSON I/O, and 10k-rule benchmark
# ---------------------------------------------------------------------------


def test_store_crud_and_indexes() -> None:
    store = KBStore()
    f1 = Fact(
        id="f1",
        predicate="attendance",
        args=[Atom("alice"), Num(72, "%")],
        source=Provenance(doc_id="acad", clause_id="4.2"),
    )
    f2 = Fact(
        id="f2",
        predicate="attendance",
        args=[Atom("bob"), Num(85, "%")],
        source=Provenance(doc_id="acad", clause_id="4.2"),
    )
    store.add_fact(f1)
    store.add_fact(f2)
    assert len(store.query_facts(predicate="attendance")) == 2
    assert store.query_facts(predicate="attendance", arg0=Atom("alice")) == [f1]

    with pytest.raises(KeyError):
        store.add_fact(f1)

    f1_upd = f1.model_copy(update={"args": [Atom("alice"), Num(78, "%")]})
    store.update_fact(f1_upd, actor="reviewer")
    assert store.get_fact("f1") == f1_upd
    assert store.delete_fact("f2") is True
    assert store.delete_fact("missing") is False

    r1 = parse_rule(
        'rule R1 priority=5 source="4.2": IF attendance(S, A) AND A < 75 THEN eligible(S, no)'
    )
    r2 = parse_rule(
        'rule R2 priority=9 exception_of=R1 source="4.3": IF medical(S) THEN eligible(S, yes)'
    )
    store.add_rule(r1)
    store.add_rule(r2)
    assert [r.id for r in store.query_rules(head_predicate="eligible")] == ["R2", "R1"]
    assert [r.id for r in store.get_exceptions_for("R1")] == ["R2"]
    assert store.version == 6
    assert len(store.history) == 6
    assert store.delete_rule("R2") is True
    assert store.get_exceptions_for("R1") == []


def test_store_save_load_and_diff(tmp_path: Path) -> None:
    s1 = KBStore()
    s1.add_fact(Fact(id="f1", predicate="student", args=[Atom("alice")]))
    s1.add_rule(parse_rule("rule R1 priority=1: IF student(S) THEN active(S)"))
    s1.add_rule(parse_rule("rule R2 priority=1: IF active(S) THEN ok(S)"))
    p = tmp_path / "kb_v1.json"
    s1.save_json(p)

    s2 = KBStore.load_json(p)
    assert s2.facts == s1.facts
    assert s2.rules == s1.rules
    assert s2.version == s1.version

    s2.add_fact(Fact(id="f2", predicate="student", args=[Atom("bob")]))
    s2.delete_rule("R2")
    s2.update_rule(parse_rule("rule R1 priority=5: IF student(S) THEN active(S)"))
    diff = s1.diff(s2)
    assert diff.added_facts == ["f2"]
    assert diff.removed_rules == ["R2"]
    assert diff.modified_rules == ["R1"]


def test_store_10k_rules_save_load_under_2s(tmp_path: Path) -> None:
    """Acceptance: loading/saving a 10,000-rule KB takes < 2 s."""
    store = KBStore()
    rules = [
        Rule(
            id=f"R_{i}",
            head=PredicateAtom(predicate="eligible", args=[Var("S"), Atom("yes")]),
            body=[
                PosLiteral(atom=PredicateAtom(predicate="score", args=[Var("S"), Var("X")])),
                CompareLiteral(op=">=", left=Var("X"), right=Num(float(i % 100))),
            ],
            priority=i % 10,
            source=Provenance(doc_id="bench", page=1, clause_id=f"1.{i}"),
        )
        for i in range(10_000)
    ]
    store.load_bulk(rules=rules)
    out_path = tmp_path / "kb_10k.json"

    t0 = time.perf_counter()
    store.save_json(out_path)
    save_secs = time.perf_counter() - t0

    t1 = time.perf_counter()
    loaded = KBStore.load_json(out_path)
    load_secs = time.perf_counter() - t1

    assert len(loaded.rules) == 10_000
    assert save_secs < 2.0, f"Saving 10k rules took {save_secs:.3f}s (limit < 2.0s)"
    assert load_secs < 2.0, f"Loading 10k rules took {load_secs:.3f}s (limit < 2.0s)"


# ---------------------------------------------------------------------------
# Static validation tests (seeded errors & warnings)
# ---------------------------------------------------------------------------


def test_validate_catches_duplicate_ids() -> None:
    f = Fact(id="F1", predicate="student", args=[Atom("alice")])
    r = parse_rule("rule R1 priority=1: IF student(S) THEN ok(S)")
    rep = validate_kb(KBStore(), raw_facts=[f, f], raw_rules=[r, r])
    assert rep.valid is False
    codes = {e.code for e in rep.errors}
    assert {"DUPLICATE_FACT_ID", "DUPLICATE_RULE_ID"} <= codes


def test_validate_catches_arity_mismatch_and_unknown_pred() -> None:
    store = KBStore()
    store.add_fact(Fact(id="f1", predicate="attendance", args=[Atom("alice"), Num(80)]))
    store.add_fact(Fact(id="f2", predicate="attendance", args=[Atom("bob")]))
    rep = validate_kb(store, known_predicates={"attendance": 2})
    assert rep.valid is False
    assert any(e.code == "ARITY_MISMATCH" for e in rep.errors)

    store2 = KBStore()
    store2.add_fact(Fact(id="f3", predicate="mystery_pred", args=[Atom("x")]))
    rep2 = validate_kb(store2, known_predicates={"attendance": 2})
    assert any(w.code == "UNKNOWN_PREDICATE" for w in rep2.warnings)


@pytest.mark.parametrize(
    "bad_rule",
    [
        "rule RU1: IF student(S) THEN ok(S, MissingVar)",
        "rule RU2: IF student(S) AND NOT blocked(Other) THEN ok(S)",
        "rule RU3: IF student(S) AND Unbound > 5 THEN ok(S)",
        "rule RU4: IF student(S) AND Y is Unbound + 1 THEN ok(S, Y)",
    ],
)
def test_validate_catches_unsafe_variables(bad_rule: str) -> None:
    store = KBStore()
    store.add_fact(Fact(id="f1", predicate="student", args=[Atom("a")]))
    store.add_fact(Fact(id="f2", predicate="blocked", args=[Atom("a")]))
    store.add_rule(parse_rule(bad_rule))
    rep = validate_kb(store)
    assert rep.valid is False
    assert any(e.code == "UNSAFE_VARIABLE" for e in rep.errors)


def test_validate_catches_missing_exception_target_and_cycles() -> None:
    store = KBStore()
    store.add_fact(Fact(id="f1", predicate="a", args=[Atom("x")]))
    store.add_rule(parse_rule("rule R_MISS priority=5 exception_of=NONEXISTENT: IF a(X) THEN b(X)"))
    store.add_rule(parse_rule("rule R_C1 priority=5 exception_of=R_C2: IF a(X) THEN c(X)"))
    store.add_rule(parse_rule("rule R_C2 priority=5 exception_of=R_C1: IF a(X) THEN c(X)"))
    rep = validate_kb(store)
    codes = {e.code for e in rep.errors}
    assert "MISSING_EXCEPTION_TARGET" in codes
    assert "EXCEPTION_CYCLE" in codes


def test_validate_catches_low_exception_priority_and_unstratified_negation() -> None:
    store = KBStore()
    store.add_fact(Fact(id="f1", predicate="base", args=[Atom("x")]))
    store.add_rule(parse_rule("rule R1 priority=10: IF base(X) THEN p(X)"))
    store.add_rule(parse_rule("rule R2 priority=5 exception_of=R1: IF base(X) THEN p(X)"))
    store.add_rule(parse_rule("rule R_NEG1 priority=1: IF base(X) AND NOT q(X) THEN r(X)"))
    store.add_rule(parse_rule("rule R_NEG2 priority=1: IF base(X) AND r(X) THEN q(X)"))
    rep = validate_kb(store)
    assert rep.valid is False
    assert any(w.code == "LOW_EXCEPTION_PRIORITY" for w in rep.warnings)
    assert any(e.code == "UNSTRATIFIED_NEGATION" for e in rep.errors)


def test_validate_clean_kb_and_positive_cycle_warning() -> None:
    store = KBStore()
    store.add_fact(Fact(id="f1", predicate="edge", args=[Atom("a"), Atom("b")]))
    store.add_rule(parse_rule("rule RP1: IF edge(X, Y) THEN path(X, Y)"))
    store.add_rule(parse_rule("rule RP2: IF edge(X, Z) AND path(Z, Y) THEN path(X, Y)"))
    rep = validate_kb(store)
    assert rep.valid is True
    assert any(w.code == "RULE_CYCLE" for w in rep.warnings)


def test_between_and_pos_neg_models() -> None:
    b = BetweenLiteral(value=Var("X"), low=Num(1), high=Num(10))
    p = PosLiteral(atom=PredicateAtom(predicate="ok", args=[Var("X")]))
    n = NegLiteral(atom=PredicateAtom(predicate="bad", args=[Var("X")]))
    assert b.lit_type == "between"
    assert p.lit_type == "pos"
    assert n.lit_type == "neg"


def test_dsl_escaped_strings_zero_arity_and_prefix_between() -> None:
    r = parse_rule(
        'rule R_STR priority=2:\n  IF flag AND msg(S, "line1\\n\\"quoted\\"") AND between(A, 1, 5) AND student(S, A)\n  THEN ok(S)'
    )
    reparsed = parse_rule(format_rule(r))
    assert reparsed == r


def test_dsl_error_branches_and_parse_rules_rejects_fact() -> None:
    with pytest.raises(DSLParseError):
        parse_rules("fact F1: student(alice).")
    with pytest.raises(DSLParseError):
        parse_rule("rule R1: THEN a(x)\nrule R2: THEN b(y)")
    with pytest.raises(DSLParseError):
        parse_rule("rule R1 kind=magic: THEN a(x)")
    with pytest.raises(DSLParseError):
        parse_rule("rule R1 unknown_attr=1: THEN a(x)")
    with pytest.raises(DSLParseError):
        parse_program("invalid_stmt X:")


def test_store_query_rules_by_arg0_and_kind_and_concept() -> None:
    store = KBStore()
    store.add_concept(Concept(id="c1", label="Attendance"))
    r1 = parse_rule("rule R1 priority=3 kind=strict: IF student(alice) THEN eligible(alice, yes)")
    r2 = parse_rule("rule R2 priority=2 kind=defeasible: IF student(S) THEN eligible(S, no)")
    store.add_rule(r1)
    store.add_rule(r2)
    # Query with arg0=alice returns both alice-specific rule and variable-head rule
    res = store.query_rules(head_predicate="eligible", arg0=Atom("alice"))
    assert [r.id for r in res] == ["R1", "R2"]
    assert [r.id for r in store.query_rules(head_predicate="eligible", kind="strict")] == ["R1"]
    assert store.query_facts(truth="true") == []
    with pytest.raises(KeyError):
        store.update_fact(Fact(id="missing", predicate="p"))
    with pytest.raises(KeyError):
        store.update_rule(r1.model_copy(update={"id": "missing"}))


def test_ontology_predicate_arities_and_all_surface_forms(tmp_path: Path) -> None:
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=True)
    arities = ont.predicate_arities()
    assert arities["medical_leave_approved"] == 1
    assert arities["attendance"] == 2
    assert "attendance" in ont.all_surface_forms()
    bad_yaml = tmp_path / "bad.yaml"
    bad_yaml.write_text("just_a_string", encoding="utf-8")
    with pytest.raises(ValueError, match="Invalid ontology YAML"):
        ont.load_yaml_file(bad_yaml)
    assert isinstance(Var("X"), VarTerm)


def test_validate_undefined_body_predicate_and_compound_vars() -> None:
    store = KBStore()
    store.add_rule(parse_rule("rule R1: IF wrap(pair(S, V)) AND missing_pred(S) THEN out(S, V)"))
    rep = validate_kb(store)
    assert rep.valid is True
    assert any(w.code == "UNDEFINED_PREDICATE" for w in rep.warnings)
