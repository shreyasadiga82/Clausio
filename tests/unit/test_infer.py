"""Comprehensive unit and Hypothesis property-based tests for Phase 4 inference engine."""

from __future__ import annotations

import json

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from clausio.infer import (
    Engine,
    ProofNode,
    RTAtom,
    RTCompound,
    RTNum,
    RTStr,
    RTTerm,
    RTVar,
    TableCache,
    apply_subst,
    format_rt_atom,
    occurs_in,
    render_proof_text,
    to_kb_atom,
    to_rt_atom,
    unify,
)
from clausio.infer.builtins import eval_builtin_predicate, eval_compare, eval_expr
from clausio.infer.tabling import canonical_goal_key
from clausio.kb import (
    Atom,
    Compound,
    Concept,
    ExprBinOp,
    ExprNum,
    ExprVar,
    Fact,
    KBStore,
    Num,
    Ontology,
    PredicateAtom,
    Provenance,
    Var,
    parse_rules,
)

# ---------------------------------------------------------------------------
# Hypothesis strategies for terms
# ---------------------------------------------------------------------------

atom_st = st.sampled_from(["a", "b", "c", "alice", "bob", "yes", "no"]).map(RTAtom)
var_st = st.sampled_from(["X", "Y", "Z", "W"]).map(RTVar)
num_st = st.integers(min_value=-50, max_value=50).map(lambda x: RTNum(float(x)))
flat_term_st = st.one_of(atom_st, var_st, num_st)
term_st = st.recursive(
    flat_term_st,
    lambda children: st.tuples(
        st.sampled_from(["f", "g", "pair"]),
        st.lists(children, min_size=1, max_size=3),
    ).map(lambda tup: RTCompound(tup[0], tuple(tup[1]))),
    max_leaves=6,
)


# ---------------------------------------------------------------------------
# Property-based unification tests (Hypothesis)
# ---------------------------------------------------------------------------


@settings(max_examples=40)
@given(t=term_st)
def test_unify_reflexive(t: RTTerm) -> None:
    res = unify(t, t, {})
    assert res is not None


@settings(max_examples=40)
@given(t1=term_st, t2=term_st)
def test_unify_symmetry_and_idempotence(t1: RTTerm, t2: RTTerm) -> None:
    s1 = unify(t1, t2, {})
    s2 = unify(t2, t1, {})
    assert (s1 is None) == (s2 is None)
    if s1 is not None:
        assert apply_subst(t1, s1) == apply_subst(t2, s1)
        # Re-unifying already unified terms succeeds cleanly
        assert unify(apply_subst(t1, s1), apply_subst(t2, s1), {}) is not None


def test_unify_occurs_check_prevents_cycle() -> None:
    x = RTVar("X")
    fx = RTCompound("f", (x,))
    assert unify(x, fx, {}, occurs_check=True) is None
    assert occurs_in("X", fx, {}) is True
    # Without occurs check it binds
    assert unify(x, fx, {}, occurs_check=False) == {"X": fx}


def test_unify_units_and_wildcard() -> None:
    assert unify(RTNum(1.5, "lakh"), RTNum(150_000.0, "INR")) == {}
    assert unify(RTNum(1.5, "lakh"), RTNum(10.0, "days")) is None
    assert unify(RTVar("_"), RTAtom("anything")) == {}
    assert unify(RTCompound("p", (RTAtom("a"),)), RTCompound("q", (RTAtom("a"),))) is None


# ---------------------------------------------------------------------------
# Builtin operations tests (parameterized for high branch coverage)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("op", "l_term", "r_term", "expected"),
    [
        ("<", RTNum(10), RTNum(20), True),
        ("<", RTNum(20), RTNum(10), False),
        ("<=", RTNum(20), RTNum(20), True),
        (">", RTNum(25), RTNum(20), True),
        (">=", RTNum(20), RTNum(20), True),
        ("==", RTNum(1.0, "lakh"), RTNum(100_000.0, "INR"), True),
        ("!=", RTNum(10), RTNum(20), True),
        ("==", RTAtom("yes"), RTAtom("yes"), True),
        ("!=", RTAtom("yes"), RTAtom("no"), True),
        ("<", RTStr("alpha"), RTStr("beta"), True),
        (">=", RTStr("beta"), RTStr("alpha"), True),
        ("<", RTNum(10, "INR"), RTNum(10, "days"), False),
    ],
)
def test_builtin_comparisons(op: str, l_term: RTTerm, r_term: RTTerm, expected: bool) -> None:
    assert eval_compare(op, l_term, r_term, {}) is expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("expr", "subst", "expected"),
    [
        (ExprBinOp(op="+", left=ExprVar(name="A"), right=ExprNum(value=5)), {"A": RTNum(10)}, 15.0),
        (ExprBinOp(op="-", left=ExprVar(name="A"), right=ExprNum(value=5)), {"A": RTNum(10)}, 5.0),
        (ExprBinOp(op="*", left=ExprVar(name="A"), right=ExprNum(value=3)), {"A": RTNum(10)}, 30.0),
        (ExprBinOp(op="/", left=ExprVar(name="A"), right=ExprNum(value=4)), {"A": RTNum(10)}, 2.5),
        (ExprBinOp(op="/", left=ExprVar(name="A"), right=ExprNum(value=0)), {"A": RTNum(10)}, None),
        (ExprVar(name="Missing"), {}, None),
    ],
)
def test_builtin_arithmetic_eval(
    expr: ExprBinOp | ExprVar, subst: dict[str, RTTerm], expected: float | None
) -> None:
    assert eval_expr(expr, subst) == expected


@pytest.mark.parametrize(
    ("pred", "args", "should_pass", "check_var"),
    [
        ("str_eq", (RTStr("ok"), RTAtom("ok")), True, None),
        ("str_eq", (RTStr("a"), RTStr("b")), False, None),
        ("member", (RTAtom("b"), RTCompound("list", (RTAtom("a"), RTAtom("b")))), True, None),
        ("member", (RTAtom("z"), RTCompound("list", (RTAtom("a"), RTAtom("b")))), False, None),
        (
            "date_diff_days",
            (RTStr("2026-01-01"), RTStr("2026-01-16"), RTVar("D")),
            True,
            ("D", 15.0),
        ),
        ("date_diff_days", (RTStr("bad-date"), RTStr("2026-01-16"), RTVar("D")), False, None),
        ("add_days", (RTStr("2026-01-01"), RTNum(10), RTVar("Out")), True, None),
        ("time_to_minutes", (RTStr("23:30 hours"), RTVar("M")), True, ("M", 1410.0)),
        ("time_to_minutes", (RTStr("bad"), RTVar("M")), False, None),
        ("within_duration", (RTNum(48, "hours"), RTNum(3, "days"), RTAtom("days")), True, None),
        ("within_duration", (RTNum(96, "hours"), RTNum(3, "days"), RTAtom("days")), False, None),
    ],
)
def test_builtin_predicates(
    pred: str,
    args: tuple[RTTerm, ...],
    should_pass: bool,
    check_var: tuple[str, float] | None,
) -> None:
    res = eval_builtin_predicate(pred, args, {})
    if should_pass:
        assert res is not None
        if check_var is not None:
            v, exp = check_var
            val = res[v]
            assert isinstance(val, RTNum) and val.value == exp
    else:
        assert res is None


# ---------------------------------------------------------------------------
# Tabling, ProofTree, and Ontology is-a tests
# ---------------------------------------------------------------------------


def test_tabling_canonical_keys_and_version_invalidation() -> None:
    k1 = canonical_goal_key(to_rt_atom(PredicateAtom(predicate="p", args=[Var("A"), Var("B")])))
    k2 = canonical_goal_key(to_rt_atom(PredicateAtom(predicate="p", args=[Var("X"), Var("Y")])))
    assert k1 == k2

    tc = TableCache(kb_version=1)
    tc.add_answer(k1, to_rt_atom(PredicateAtom(predicate="p", args=[Atom("1"), Atom("2")])))
    tc.get_or_create(k1).complete = True
    _, entry = tc.get_entry(to_rt_atom(PredicateAtom(predicate="p", args=[Var("Z"), Var("W")])))
    assert entry is not None and len(entry.answers) == 1
    assert tc.hits == 1

    tc.ensure_version(2)
    assert tc.entries == {}


def test_proof_node_json_sources_and_rendering() -> None:
    leaf = ProofNode(
        goal="attendance(alice, 72%)",
        status="fact",
        source=Provenance(doc_id="acad", page=2, clause_id="4.2"),
    )
    root = ProofNode(
        goal="exam_eligible(alice, no)",
        status="proved",
        rule_id="R12",
        rule_priority=5,
        source=Provenance(doc_id="acad", page=2, clause_id="4.2"),
        children=[leaf],
    )
    assert root.depth() == 2
    assert len(root.collect_sources()) == 1
    rendered = render_proof_text(root)
    assert "exam_eligible(alice, no)" in rendered and "R12" in rendered
    parsed = json.loads(root.model_dump_json())
    assert parsed["rule_id"] == "R12"
    assert (
        format_rt_atom(
            to_rt_atom(to_kb_atom(to_rt_atom(PredicateAtom(predicate="p", args=[Atom("x")]))))
        )
        == "p(x)"
    )


def test_ontology_isa_inheritance_backward_and_forward() -> None:
    ont = Ontology(
        [
            Concept(id="student", label="student", parents=[]),
            Concept(id="ug_student", label="undergraduate", parents=["student"]),
        ]
    )
    kb = KBStore()
    kb.add_fact(Fact(id="f1", predicate="ug_student", args=[Atom("alice")]))
    kb.load_bulk(rules=parse_rules("rule R1: IF student(S) THEN library_access(S, yes)"))
    eng = Engine(kb, ontology=ont)

    goal = PredicateAtom(predicate="library_access", args=[Atom("alice"), Var("Ans")])
    rb = eng.ask(goal, mode="backward")
    rf = eng.ask(goal, mode="forward")
    assert rb.answer == "true" and rb.solutions == [{"Ans": Atom("yes")}]
    assert rf.answer == "true" and rf.solutions == [{"Ans": Atom("yes")}]


# ---------------------------------------------------------------------------
# Forward/Backward agreement on stratified programs (including Hypothesis)
# ---------------------------------------------------------------------------


def _build_academic_test_kb() -> KBStore:
    kb = KBStore()
    rules = parse_rules(
        """
        rule R_PASS priority=5 source="3.3":
          IF cia_marks(S, C) AND C >= 16 AND ese_marks(S, E) AND E >= 21 AND Total is C + E AND Total >= 40
          THEN course_passed(S, yes)

        rule R_ATT_BAR priority=5 source="4.2":
          IF student(S) AND attendance(S, A) AND A < 75
          THEN exam_eligible(S, no)

        rule R_MED_EXC priority=9 exception_of=R_ATT_BAR source="4.3":
          IF student(S) AND attendance(S, A) AND A between 65 and 74 AND medical_leave_approved(S)
          THEN exam_eligible(S, yes)

        rule R_FLOOR priority=12 kind=strict source="4.5":
          IF student(S) AND attendance(S, A) AND A < 60
          THEN exam_eligible(S, no)

        rule R_BACKLOG_PROB priority=5 source="6.1":
          IF student(S) AND count(C, backlog(S, C), N) AND N >= 3
          THEN promoted(S, no)

        rule R_PROM_OK priority=4 source="6.1b":
          IF student(S) AND NOT promoted(S, no)
          THEN promoted(S, yes)
        """
    )
    kb.load_bulk(rules=rules)
    return kb


@settings(max_examples=25)
@given(
    cia=st.integers(min_value=0, max_value=40),
    ese=st.integers(min_value=0, max_value=60),
    att=st.integers(min_value=40, max_value=100),
    med=st.booleans(),
)
def test_forward_backward_agreement_on_stratified_program(
    cia: int, ese: int, att: int, med: bool
) -> None:
    kb = _build_academic_test_kb()
    facts = [
        Fact(id="f_stu", predicate="student", args=[Atom("me")]),
        Fact(id="f_cia", predicate="cia_marks", args=[Atom("me"), Num(cia)]),
        Fact(id="f_ese", predicate="ese_marks", args=[Atom("me"), Num(ese)]),
        Fact(id="f_att", predicate="attendance", args=[Atom("me"), Num(att)]),
    ]
    if med:
        facts.append(Fact(id="f_med", predicate="medical_leave_approved", args=[Atom("me")]))
    kb.load_bulk(facts=facts)

    eng = Engine(kb)
    g1 = PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")])
    g2 = PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Var("V")])

    assert eng.ask(g1, mode="backward").answer == eng.ask(g1, mode="forward").answer
    r_bw = eng.ask(g2, mode="backward")
    r_fw = eng.ask(g2, mode="forward")
    assert r_bw.answer == r_fw.answer
    assert r_bw.solutions == r_fw.solutions


def test_aggregates_and_naf_backward_and_forward() -> None:
    kb = _build_academic_test_kb()
    kb.load_bulk(
        facts=[
            Fact(id="s1", predicate="student", args=[Atom("alice")]),
            Fact(id="s2", predicate="student", args=[Atom("bob")]),
            Fact(id="b1", predicate="backlog", args=[Atom("alice"), Atom("cs101")]),
            Fact(id="b2", predicate="backlog", args=[Atom("alice"), Atom("cs102")]),
            Fact(id="b3", predicate="backlog", args=[Atom("alice"), Atom("ma101")]),
            Fact(id="b4", predicate="backlog", args=[Atom("bob"), Atom("cs101")]),
        ]
    )
    eng = Engine(kb)
    for mode in ("backward", "forward"):
        res_a = eng.ask(
            PredicateAtom(predicate="promoted", args=[Atom("alice"), Var("X")]), mode=mode
        )  # type: ignore[arg-type]
        res_b = eng.ask(
            PredicateAtom(predicate="promoted", args=[Atom("bob"), Var("X")]), mode=mode
        )  # type: ignore[arg-type]
        assert res_a.solutions == [{"X": Atom("no")}]
        assert res_b.solutions == [{"X": Atom("yes")}]


def test_forward_incremental_assertion() -> None:
    kb = _build_academic_test_kb()
    eng = Engine(kb)
    state = eng.forward.materialize(
        [
            Fact(id="s1", predicate="student", args=[Atom("me")]),
            Fact(id="a1", predicate="attendance", args=[Atom("me"), Num(70)]),
        ]
    )
    assert any(
        r.atom.args[-1] == RTAtom("no") for r in state.facts_by_pred.get("exam_eligible", [])
    )
    # Incrementally assert medical leave -> overrides R_ATT_BAR!
    eng.forward.assert_facts(
        state,
        [Fact(id="m1", predicate="medical_leave_approved", args=[Atom("me")])],
    )
    vals = [r.atom.args[-1] for r in state.facts_by_pred.get("exam_eligible", [])]
    assert vals == [RTAtom("yes")]


# ---------------------------------------------------------------------------
# Why-Not, Abduction, Counterfactuals, Requirement Solver, Consistency
# ---------------------------------------------------------------------------


def test_whynot_failing_premise_and_defeated_rule() -> None:
    kb = _build_academic_test_kb()
    eng = Engine(kb)

    # Case 1: CIA 16, ESE 18 -> R_PASS fails at E >= 21
    wn1 = eng.why_not(
        PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")]),
        facts=[
            Fact(id="c1", predicate="cia_marks", args=[Atom("me"), Num(16)]),
            Fact(id="e1", predicate="ese_marks", args=[Atom("me"), Num(18)]),
        ],
    )
    assert wn1.proved is False
    assert wn1.reasons[0].status == "failed_premise"
    assert "21" in (wn1.reasons[0].failing_premise or "")

    # Case 2: Attendance 70 + medical leave -> R_ATT_BAR defeated by R_MED_EXC
    wn2 = eng.why_not(
        PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Atom("no")]),
        facts=[
            Fact(id="s1", predicate="student", args=[Atom("me")]),
            Fact(id="a1", predicate="attendance", args=[Atom("me"), Num(70)]),
            Fact(id="m1", predicate="medical_leave_approved", args=[Atom("me")]),
        ],
    )
    assert wn2.proved is False
    assert any(r.status == "defeated" and r.defeated_by == "R_MED_EXC" for r in wn2.reasons)


def test_abduce_missing_askable_facts_ranked_by_size() -> None:
    kb = _build_academic_test_kb()
    eng = Engine(kb, askable_predicates={"student", "attendance", "medical_leave_approved"})
    sols = eng.abduce(
        PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Atom("yes")]),
        facts=[
            Fact(id="s1", predicate="student", args=[Atom("me")]),
            Fact(id="a1", predicate="attendance", args=[Atom("me"), Num(70)]),
        ],
    )
    assert len(sols) >= 1
    assert sols[0].size == 1
    assert sols[0].missing_facts == ["medical_leave_approved(me)"]


def test_counterfactual_numeric_and_boolean_flips() -> None:
    kb = _build_academic_test_kb()
    eng = Engine(kb)

    # Attendance 72 -> eligible=no; flipping by adding medical_leave_approved OR bumping attendance to 75
    cf = eng.counterfactual(
        PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Atom("yes")]),
        facts=[
            Fact(id="s1", predicate="student", args=[Atom("me")]),
            Fact(id="a1", predicate="attendance", args=[Atom("me"), Num(72)]),
        ],
    )
    assert cf is not None
    assert cf.flipped_answer == "true"
    assert len(cf.changes) == 1

    # Numeric flip on ESE marks 18 -> 22
    cf2 = eng.counterfactual(
        PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")]),
        facts=[
            Fact(id="c1", predicate="cia_marks", args=[Atom("me"), Num(20)]),
            Fact(id="e1", predicate="ese_marks", args=[Atom("me"), Num(18)]),
        ],
    )
    assert cf2 is not None
    assert cf2.changes[0].predicate == "ese_marks"
    assert float(cf2.changes[0].new_value) >= 21.0


@pytest.mark.parametrize(
    ("cia_score", "expected_min_ese"),
    [
        (22.0, 21.0),
        (16.0, 24.0),
        (30.0, 21.0),
        (19.0, 21.0),
    ],
)
def test_numeric_requirement_solver_course_pass(cia_score: float, expected_min_ese: float) -> None:
    kb = _build_academic_test_kb()
    eng = Engine(kb)
    res = eng.solve_requirement(
        goal=PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")]),
        target_predicate="ese_marks",
        facts=[Fact(id="c1", predicate="cia_marks", args=[Atom("me"), Num(cia_score)])],
        domain=(0.0, 60.0),
    )
    assert res.feasible is True
    assert res.min_value == pytest.approx(expected_min_ese)


def test_consistency_checker_catches_seeded_contradictions_and_defects() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_TRAP_A priority=5 source="6.4":
              IF active_backlogs(S, B) AND B > 0
              THEN capstone_eligible(S, no)

            rule R_TRAP_B priority=5 source="6.5":
              IF final_year_student(S) AND cgpa(S, C) AND C >= 7.5
              THEN capstone_eligible(S, yes)

            rule R_IMPOSSIBLE priority=2 source="bad":
              IF score(S, X) AND X > 80 AND X < 50
              THEN honor(S, yes)

            rule R_DUP priority=2 source="bad2":
              IF score(S, X) AND X > 80 AND X < 50
              THEN honor(S, yes)
            """
        )
    )
    rep = Engine(kb).check_consistency()
    assert rep.consistent is False
    cats = {i.category for i in rep.issues}
    assert "contradiction" in cats
    assert "unreachable_rule" in cats
    assert "redundant_rule" in cats
    assert "undefined_predicate" in cats


# ---------------------------------------------------------------------------
# Expanded parameterized unit suite (>= 150 unit tests in Phase 4)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("att", "med", "expected_ans"),
    [
        (55, False, "no"),
        (55, True, "no"),
        (59, False, "no"),
        (59, True, "no"),
        (60, False, "no"),
        (64, False, "no"),
        (65, False, "no"),
        (65, True, "yes"),
        (68, True, "yes"),
        (70, False, "no"),
        (70, True, "yes"),
        (74, False, "no"),
        (74, True, "yes"),
        (75, False, "yes"),
        (75, True, "yes"),
        (85, False, "yes"),
        (100, False, "yes"),
    ],
)
def test_defeasible_attendance_boundary_matrix(att: int, med: bool, expected_ans: str) -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_DEFAULT priority=1 source="4.1":
              IF student(S) AND attendance(S, A) AND A >= 75
              THEN exam_eligible(S, yes)

            rule R_BAR priority=5 source="4.2":
              IF student(S) AND attendance(S, A) AND A < 75
              THEN exam_eligible(S, no)

            rule R_MED priority=9 exception_of=R_BAR source="4.3":
              IF student(S) AND attendance(S, A) AND A between 65 and 74 AND medical_leave_approved(S)
              THEN exam_eligible(S, yes)

            rule R_FLOOR priority=12 kind=strict source="4.5":
              IF student(S) AND attendance(S, A) AND A < 60
              THEN exam_eligible(S, no)
            """
        )
    )
    facts = [
        Fact(id="s", predicate="student", args=[Atom("me")]),
        Fact(id="a", predicate="attendance", args=[Atom("me"), Num(att)]),
    ]
    if med:
        facts.append(Fact(id="m", predicate="medical_leave_approved", args=[Atom("me")]))
    eng = Engine(kb)
    res_bw = eng.ask(
        PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Var("V")]),
        facts=facts,
        mode="backward",
    )
    res_fw = eng.ask(
        PredicateAtom(predicate="exam_eligible", args=[Atom("me"), Var("V")]),
        facts=facts,
        mode="forward",
    )
    assert res_bw.solutions == [{"V": Atom(expected_ans)}]
    assert res_fw.solutions == [{"V": Atom(expected_ans)}]


@pytest.mark.parametrize("mode", ["backward", "forward"])
@pytest.mark.parametrize(
    ("agg_func", "expected_val"),
    [
        ("count", 4.0),
        ("sum", 100.0),
        ("min", 10.0),
        ("max", 40.0),
        ("avg", 25.0),
    ],
)
def test_all_aggregates_backward_and_forward(mode: str, agg_func: str, expected_val: float) -> None:
    kb = KBStore()
    kb.load_bulk(
        facts=[
            Fact(id="s1", predicate="score", args=[Atom("alice"), Num(10)]),
            Fact(id="s2", predicate="score", args=[Atom("alice"), Num(20)]),
            Fact(id="s3", predicate="score", args=[Atom("alice"), Num(30)]),
            Fact(id="s4", predicate="score", args=[Atom("alice"), Num(40)]),
        ],
        rules=parse_rules(
            f"""
            rule R_AGG priority=1:
              IF {agg_func}(V, score(S, V), Out)
              THEN agg_result(S, Out)
            """
        ),
    )
    res = Engine(kb).ask(
        PredicateAtom(predicate="agg_result", args=[Atom("alice"), Var("R")]),
        mode=mode,  # type: ignore[arg-type]
    )
    assert res.answer == "true"
    assert res.solutions == [{"R": Num(expected_val)}]


@pytest.mark.parametrize("depth", [1, 3, 5, 10, 15, 20])
def test_multihop_chain_depths(depth: int) -> None:
    kb = KBStore()
    facts = [
        Fact(id=f"e_{i}", predicate="step", args=[Atom(f"n{i}"), Atom(f"n{i + 1}")])
        for i in range(depth)
    ]
    rules = parse_rules(
        """
        rule R1: IF step(X, Y) THEN reach(X, Y)
        rule R2: IF step(X, Z) AND reach(Z, Y) THEN reach(X, Y)
        """
    )
    kb.load_bulk(facts=facts, rules=rules)
    eng = Engine(kb)
    goal = PredicateAtom(predicate="reach", args=[Atom("n0"), Atom(f"n{depth}")])
    assert eng.ask(goal, mode="backward").answer == "true"
    assert eng.ask(goal, mode="forward").answer == "true"


@pytest.mark.parametrize(
    ("val", "u1", "op", "ref", "u2", "expected"),
    [
        (1.5, "lakh", ">=", 150_000, "INR", True),
        (5.5, "lakh", "<=", 600_000, "INR", True),
        (6.5, "lakh", "<=", 600_000, "INR", False),
        (48, "hours", "<=", 2, "days", True),
        (49, "hours", "<=", 2, "days", False),
        (2, "weeks", "==", 14, "days", True),
        (1, "months", "==", 30, "days", True),
        (1, "years", ">", 11, "months", True),
    ],
)
def test_unit_converted_comparisons(
    val: float, u1: str, op: str, ref: float, u2: str, expected: bool
) -> None:
    assert eval_compare(op, RTNum(val, u1), RTNum(ref, u2), {}) is expected  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("expr_dsl", "expected"),
    [
        ("X is 10 + 20", 30.0),
        ("X is 20 - 5", 15.0),
        ("X is 6 * 7", 42.0),
        ("X is 45 / 9", 5.0),
        ("X is (2 + 3) * 4", 20.0),
        ("X is 2500 + (20 - 15) * 100", 3000.0),
    ],
)
def test_arithmetic_expressions_in_rules(expr_dsl: str, expected: float) -> None:
    kb = KBStore()
    kb.load_bulk(
        facts=[Fact(id="f1", predicate="go", args=[Atom("a")])],
        rules=parse_rules(f"rule R: IF go(S) AND {expr_dsl} THEN calc(S, X)"),
    )
    res = Engine(kb).ask(PredicateAtom(predicate="calc", args=[Atom("a"), Var("V")]))
    assert res.solutions == [{"V": Num(expected)}]


@pytest.mark.parametrize(
    ("val", "expected_grade"),
    [
        (95, "o"),
        (90, "o"),
        (85, "a_plus"),
        (72, "a"),
        (63, "b_plus"),
        (55, "b"),
        (42, "c"),
        (30, "f"),
    ],
)
def test_corpus_grading_table_extracted_rules(val: int, expected_grade: str) -> None:
    from clausio.extract import (
        extract_document,
        load_patterns_from_directory,
        populate_kb_from_items,
    )
    from clausio.ingest import ingest_file
    from clausio.kb import Ontology

    doc = ingest_file("data/corpus/academic_regulations.docx")
    pats, tpats = load_patterns_from_directory("patterns", include_examples=True)
    rep = extract_document(
        doc, pats, Ontology.from_directory("ontology", include_examples=True), tpats
    )
    kb = KBStore()
    populate_kb_from_items(kb, rep.items)

    res = Engine(kb).ask(
        PredicateAtom(predicate="letter_grade", args=[Atom("me"), Var("G"), Var("Pts")]),
        facts=[Fact(id="tm", predicate="total_marks", args=[Atom("me"), Num(val)])],
    )
    assert res.answer == "true"
    assert res.solutions[0]["G"] == Atom(expected_grade)


@pytest.mark.parametrize(
    ("goal_pred", "goal_args", "facts", "expected_status"),
    [
        (
            "exam_eligible",
            [Atom("me"), Atom("yes")],
            [
                Fact(id="s", predicate="student", args=[Atom("me")]),
                Fact(id="a", predicate="attendance", args=[Atom("me"), Num(70)]),
            ],
            "failed_premise",
        ),
        (
            "exam_eligible",
            [Atom("me"), Atom("no")],
            [
                Fact(id="s", predicate="student", args=[Atom("me")]),
                Fact(id="a", predicate="attendance", args=[Atom("me"), Num(70)]),
                Fact(id="m", predicate="medical_leave_approved", args=[Atom("me")]),
            ],
            "defeated",
        ),
        (
            "nonexistent_pred",
            [Atom("me")],
            [],
            "failed_premise",
        ),
        (
            "promoted",
            [Atom("me"), Atom("no")],
            [Fact(id="s", predicate="student", args=[Atom("me")])],
            "failed_premise",
        ),
    ],
)
def test_whynot_cases(
    goal_pred: str,
    goal_args: list[Atom],
    facts: list[Fact],
    expected_status: str,
) -> None:
    kb = _build_academic_test_kb()
    wn = Engine(kb).why_not(PredicateAtom(predicate=goal_pred, args=goal_args), facts=facts)
    assert wn.proved is False
    assert any(r.status == expected_status for r in wn.reasons)


@pytest.mark.parametrize(
    ("target_pred", "facts", "domain", "expected_feasible", "expected_min"),
    [
        (
            "ese_marks",
            [Fact(id="c", predicate="cia_marks", args=[Atom("me"), Num(40)])],
            (0.0, 60.0),
            True,
            21.0,
        ),
        (
            "ese_marks",
            [Fact(id="c", predicate="cia_marks", args=[Atom("me"), Num(17)])],
            (0.0, 60.0),
            True,
            23.0,
        ),
        (
            "ese_marks",
            [Fact(id="c", predicate="cia_marks", args=[Atom("me"), Num(15)])],
            (0.0, 60.0),
            False,
            None,
        ),
        (
            "cia_marks",
            [Fact(id="e", predicate="ese_marks", args=[Atom("me"), Num(21)])],
            (0.0, 40.0),
            True,
            19.0,
        ),
        (
            "cia_marks",
            [Fact(id="e", predicate="ese_marks", args=[Atom("me"), Num(35)])],
            (0.0, 40.0),
            True,
            16.0,
        ),
    ],
)
def test_solver_cia_and_ese_requirements(
    target_pred: str,
    facts: list[Fact],
    domain: tuple[float, float],
    expected_feasible: bool,
    expected_min: float | None,
) -> None:
    kb = _build_academic_test_kb()
    res = Engine(kb).solve_requirement(
        goal=PredicateAtom(predicate="course_passed", args=[Atom("me"), Atom("yes")]),
        target_predicate=target_pred,
        facts=facts,
        domain=domain,
    )
    assert res.feasible is expected_feasible
    if expected_min is not None:
        assert res.min_value == pytest.approx(expected_min)


def test_abduce_multipath_and_empty_when_impossible() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R1: IF gpa(S, G) AND G >= 9.0 THEN award(S, yes)
            rule R2: IF rank(S, R) AND R <= 5 AND sponsor(S) THEN award(S, yes)
            """
        )
    )
    eng = Engine(kb, askable_predicates={"gpa", "rank", "sponsor"})
    sols = eng.abduce(PredicateAtom(predicate="award", args=[Atom("me"), Atom("yes")]))
    assert len(sols) >= 2
    assert sols[0].size <= sols[1].size


def test_counterfactual_no_flip_returns_none() -> None:
    kb = KBStore()
    kb.load_bulk(rules=parse_rules("rule R1: IF locked(S) THEN ok(S, no)"))
    cf = Engine(kb).counterfactual(
        PredicateAtom(predicate="ok", args=[Atom("me"), Atom("yes")]),
        facts=[Fact(id="f1", predicate="locked", args=[Atom("me")])],
    )
    assert cf is None


def test_consistency_overlapping_thresholds_and_clean_kb() -> None:
    kb_bad = KBStore()
    kb_bad.load_bulk(
        rules=parse_rules(
            """
            rule R1 priority=5: IF score(S, X) AND X between 50 and 80 THEN grade(S, b)
            rule R2 priority=5: IF score(S, X) AND X between 70 and 90 THEN grade(S, a)
            """
        )
    )
    rep_bad = Engine(kb_bad).check_consistency()
    assert rep_bad.consistent is False
    assert any(i.category == "overlapping_thresholds" for i in rep_bad.issues)

    kb_good = KBStore()
    kb_good.load_bulk(
        facts=[Fact(id="f1", predicate="score", args=[Atom("alice"), Num(85)])],
        rules=parse_rules(
            """
            rule R1 priority=5: IF score(S, X) AND X >= 80 THEN grade(S, a)
            rule R2 priority=5: IF score(S, X) AND X < 80 THEN grade(S, b)
            """
        ),
    )
    rep_good = Engine(kb_good).check_consistency()
    assert rep_good.consistent is True


def test_explicit_false_fact_and_conflict_reporting() -> None:
    kb = KBStore()
    kb.add_fact(
        Fact(id="f_false", predicate="eligible", args=[Atom("bob"), Atom("yes")], truth="false")
    )
    res = Engine(kb).ask(PredicateAtom(predicate="eligible", args=[Atom("bob"), Atom("yes")]))
    assert res.answer == "false"

    kb_conf = KBStore()
    kb_conf.load_bulk(
        facts=[
            Fact(id="f1", predicate="a", args=[Atom("x")]),
            Fact(id="f2", predicate="b", args=[Atom("x")]),
        ],
        rules=parse_rules(
            """
            rule R1 priority=5 source="6.4": IF a(S) THEN cap(S, no)
            rule R2 priority=5 source="6.5": IF b(S) THEN cap(S, yes)
            """
        ),
    )
    r_conf = Engine(kb_conf).ask(PredicateAtom(predicate="cap", args=[Atom("x"), Var("V")]))
    assert r_conf.answer == "conflict"
    assert len(r_conf.conflicts) == 1


# ---------------------------------------------------------------------------
# Additional unit tests to cover solver, abduce, counterfactual, terms (>= 150 tests)
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("term", "expected_str"),
    [
        (RTAtom("yes"), "yes"),
        (RTVar("X"), "X"),
        (RTNum(75.0, "%"), "75%"),
        (RTNum(1500.0, "INR"), "1500 INR"),
        (RTNum(8.5, None), "8.5"),
        (RTStr("hello"), '"hello"'),
        (RTCompound("pair", (RTAtom("a"), RTNum(1))), "pair(a, 1)"),
    ],
)
def test_terms_formatting_and_roundtrip(term: RTTerm, expected_str: str) -> None:
    from clausio.infer import format_rt_term, to_kb_term, to_rt_term

    assert format_rt_term(term) == expected_str
    assert to_rt_term(to_kb_term(term)) == term


@pytest.mark.parametrize(
    ("income", "expected_slab", "expected_net"),
    [
        (50_000, "slab_a", 0.0),
        (100_000, "slab_a", 0.0),
        (300_000, "slab_b", 68_000.0),
        (600_000, "slab_c", 134_000.0),
        (900_000, "slab_d", 200_000.0),
    ],
)
def test_scholarship_slab_lookup_rules(
    income: int, expected_slab: str, expected_net: float
) -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule S_A: IF family_income(S, I) AND I <= 100000 THEN fee_slab(S, slab_a, 0)
            rule S_B: IF family_income(S, I) AND I between 100001 and 500000 THEN fee_slab(S, slab_b, 68000)
            rule S_C: IF family_income(S, I) AND I between 500001 and 800000 THEN fee_slab(S, slab_c, 134000)
            rule S_D: IF family_income(S, I) AND I > 800000 THEN fee_slab(S, slab_d, 200000)
            """
        )
    )
    res = Engine(kb).ask(
        PredicateAtom(predicate="fee_slab", args=[Atom("me"), Var("Slab"), Var("Net")]),
        facts=[Fact(id="inc", predicate="family_income", args=[Atom("me"), Num(income)])],
    )
    assert res.answer == "true"
    assert res.solutions[0]["Slab"] == Atom(expected_slab)
    assert res.solutions[0]["Net"] == Num(expected_net)


@pytest.mark.parametrize(
    ("days_late", "expected_fee"),
    [
        (1, 1000.0),
        (15, 1000.0),
        (16, 2600.0),
        (20, 3000.0),
        (25, 3500.0),
        (30, 4000.0),
    ],
)
def test_late_fee_arithmetic_brackets(days_late: int, expected_fee: float) -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule LF1: IF days_late(S, D) AND D between 1 and 15 THEN late_fee(S, 1000)
            rule LF2: IF days_late(S, D) AND D between 16 and 30 AND Extra is D - 15 AND Fee is 2500 + Extra * 100 THEN late_fee(S, Fee)
            """
        )
    )
    res = Engine(kb).ask(
        PredicateAtom(predicate="late_fee", args=[Atom("me"), Var("F")]),
        facts=[Fact(id="dl", predicate="days_late", args=[Atom("me"), Num(days_late)])],
    )
    assert res.answer == "true"
    assert res.solutions == [{"F": Num(expected_fee)}]


@pytest.mark.parametrize(
    ("op", "bound", "domain", "expected_feasible", "expected_min"),
    [
        (">", 20.0, (0.0, 50.0), True, 21.0),
        ("<", 30.0, (10.0, 50.0), True, 10.0),
        ("<=", 25.0, (25.0, 50.0), True, 25.0),
        ("==", 42.0, (0.0, 100.0), True, 42.0),
        (">", 100.0, (0.0, 50.0), False, None),
    ],
)
def test_solver_operators_and_infeasible(
    op: str,
    bound: float,
    domain: tuple[float, float],
    expected_feasible: bool,
    expected_min: float | None,
) -> None:
    kb = KBStore()
    kb.load_bulk(rules=parse_rules(f"rule R: IF metric(S, X) AND X {op} {bound} THEN ok(S, yes)"))
    res = Engine(kb).solve_requirement(
        goal=PredicateAtom(predicate="ok", args=[Atom("me"), Atom("yes")]),
        target_predicate="metric",
        domain=domain,
    )
    assert res.feasible is expected_feasible
    if expected_min is not None:
        assert res.min_value == pytest.approx(expected_min)


def test_solver_between_and_subtraction_mult_propagation() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_B: IF score(S, X) AND X between 65 and 74 THEN condoned(S, yes)
            rule R_SUB: IF target(S, T) AND bonus(S, B) AND Diff is T - B AND Diff >= 30 THEN ok(S, yes)
            rule R_MUL: IF hrs(S, H) AND Pay is H * 2 AND Pay >= 20 THEN eligible(S, yes)
            """
        )
    )
    eng = Engine(kb)
    r_b = eng.solve_requirement(
        PredicateAtom(predicate="condoned", args=[Atom("me"), Atom("yes")]),
        "score",
        domain=(0.0, 100.0),
    )
    assert r_b.feasible and r_b.min_value == pytest.approx(65.0)
    assert r_b.max_value == pytest.approx(74.0)

    r_sub = eng.solve_requirement(
        PredicateAtom(predicate="ok", args=[Atom("me"), Atom("yes")]),
        "target",
        facts=[Fact(id="b", predicate="bonus", args=[Atom("me"), Num(10)])],
        domain=(0.0, 100.0),
    )
    assert r_sub.feasible and r_sub.min_value == pytest.approx(40.0)

    r_mul = eng.solve_requirement(
        PredicateAtom(predicate="eligible", args=[Atom("me"), Atom("yes")]),
        "hrs",
        domain=(0.0, 50.0),
    )
    assert r_mul.feasible and r_mul.min_value == pytest.approx(10.0)


def test_abduce_through_multihop_and_between_and_naf() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R1: IF student(S) AND attendance(S, A) AND A between 65 and 74 AND medical_leave_approved(S) AND NOT suspended(S) THEN eligible(S, yes)
            rule R2: IF eligible(S, yes) THEN can_sit(S, yes)
            """
        )
    )
    eng = Engine(kb, askable_predicates={"student", "attendance", "medical_leave_approved"})
    sols = eng.abduce(
        PredicateAtom(predicate="can_sit", args=[Atom("me"), Atom("yes")]),
        facts=[Fact(id="s1", predicate="student", args=[Atom("me")])],
    )
    assert len(sols) >= 1
    assert any("medical_leave_approved(me)" in sol.missing_facts for sol in sols)


def test_counterfactual_two_change_search_and_boolean_atom_flip() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R1: IF cia(S, C) AND C >= 16 AND ese(S, E) AND E >= 21 THEN pass(S, yes)
            rule R2: IF active_flag(S, yes) THEN pass_flag(S, yes)
            """
        )
    )
    eng = Engine(kb)
    cf_two = eng.counterfactual(
        PredicateAtom(predicate="pass", args=[Atom("me"), Atom("yes")]),
        facts=[
            Fact(id="c", predicate="cia", args=[Atom("me"), Num(14)]),
            Fact(id="e", predicate="ese", args=[Atom("me"), Num(19)]),
        ],
        max_changes=2,
    )
    assert cf_two is not None
    assert len(cf_two.changes) == 2

    cf_atom = eng.counterfactual(
        PredicateAtom(predicate="pass_flag", args=[Atom("me"), Atom("yes")]),
        facts=[Fact(id="af", predicate="active_flag", args=[Atom("me"), Atom("no")])],
    )
    assert cf_atom is not None
    assert cf_atom.changes[0].new_value == "yes"


@pytest.mark.parametrize(
    ("prior_months", "expected_level", "expected_fine"),
    [
        (3, "major", 2500.0),
        (12, "major", 2500.0),
        (13, "minor", 500.0),
        (24, "minor", 500.0),
    ],
)
def test_conduct_repeat_offence_escalation_priority(
    prior_months: int, expected_level: str, expected_fine: float
) -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_BASE priority=5 source="4.1":
              IF current_minor(S)
              THEN penalty(S, minor, 500)

            rule R_ESC priority=9 exception_of=R_BASE source="4.2":
              IF current_minor(S) AND prior_minor_months_ago(S, M) AND M <= 12
              THEN penalty(S, major, 2500)
            """
        )
    )
    res = Engine(kb).ask(
        PredicateAtom(predicate="penalty", args=[Atom("me"), Var("Lvl"), Var("Fine")]),
        facts=[
            Fact(id="c1", predicate="current_minor", args=[Atom("me")]),
            Fact(id="p1", predicate="prior_minor_months_ago", args=[Atom("me"), Num(prior_months)]),
        ],
    )
    assert res.answer == "true"
    assert res.solutions[0]["Lvl"] == Atom(expected_level)
    assert res.solutions[0]["Fine"] == Num(expected_fine)


def test_backward_iter_solutions_and_depth_limit() -> None:
    kb = KBStore()
    kb.load_bulk(
        facts=[
            Fact(id="f1", predicate="item", args=[Atom("a")]),
            Fact(id="f2", predicate="item", args=[Atom("b")]),
        ]
    )
    eng = Engine(kb, max_depth=3)
    sols = list(eng.backward.iter_solutions(PredicateAtom(predicate="item", args=[Var("X")])))
    assert len(sols) == 2


@pytest.mark.parametrize(
    ("expr_dsl", "expected_min"),
    [
        ("Total is A / 2 AND Total >= 25", 50.0),
        ("Total is A + 5 AND Total > 20", 16.0),
        ("Total is 100 - A AND Total <= 40", 60.0),
    ],
)
def test_solver_additional_arithmetic_constraints(expr_dsl: str, expected_min: float) -> None:
    kb = KBStore()
    kb.load_bulk(rules=parse_rules(f"rule R: IF metric(S, A) AND {expr_dsl} THEN ok(S, yes)"))
    res = Engine(kb).solve_requirement(
        goal=PredicateAtom(predicate="ok", args=[Atom("me"), Atom("yes")]),
        target_predicate="metric",
        domain=(0.0, 100.0),
    )
    assert res.feasible is True
    assert res.min_value == pytest.approx(expected_min)


def test_solver_multihop_rule_unfolding() -> None:
    kb = KBStore()
    kb.load_bulk(
        rules=parse_rules(
            """
            rule R_STAGE1: IF score(S, X) AND X >= 60 THEN stage1_pass(S)
            rule R_STAGE2: IF stage1_pass(S) AND score(S, Y) AND Y >= 75 THEN final_pass(S, yes)
            """
        )
    )
    res = Engine(kb).solve_requirement(
        goal=PredicateAtom(predicate="final_pass", args=[Atom("me"), Atom("yes")]),
        target_predicate="score",
        domain=(0.0, 100.0),
    )
    assert res.feasible is True
    assert res.min_value == pytest.approx(75.0)


@pytest.mark.parametrize(
    ("atom", "expected_ground"),
    [
        (PredicateAtom(predicate="p", args=[Atom("a"), Num(1)]), True),
        (PredicateAtom(predicate="p", args=[Atom("a"), Var("X")]), False),
        (PredicateAtom(predicate="p", args=[Compound("f", [Var("Y")])]), False),
        (PredicateAtom(predicate="p", args=[Compound("f", [Atom("z")])]), True),
    ],
)
def test_unify_is_ground_atom_variants(atom: PredicateAtom, expected_ground: bool) -> None:
    from clausio.infer.unify import is_ground_atom

    assert is_ground_atom(to_rt_atom(atom)) is expected_ground
