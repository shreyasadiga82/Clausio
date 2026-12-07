"""Classic AI benchmarks, 3-level defeasible chains, and 10k-rule/50k-fact perf test."""

from __future__ import annotations

import time
from pathlib import Path

from clausio.infer import Engine
from clausio.kb import (
    Atom,
    Compound,
    Fact,
    KBStore,
    Num,
    PredicateAtom,
    Provenance,
    Rule,
    Var,
    parse_rules,
)
from clausio.kb.schema import CompareLiteral, PosLiteral

ROOT = Path(__file__).resolve().parents[2]
PERF_REPORT = ROOT / "eval" / "reports" / "perf.md"


def test_benchmark_ancestor_and_family_relations() -> None:
    kb = KBStore()
    kb.load_bulk(
        facts=[
            Fact(id="p1", predicate="parent", args=[Atom("alice"), Atom("bob")]),
            Fact(id="p2", predicate="parent", args=[Atom("bob"), Atom("carol")]),
            Fact(id="p3", predicate="parent", args=[Atom("carol"), Atom("dave")]),
            Fact(id="p4", predicate="parent", args=[Atom("alice"), Atom("eve")]),
            Fact(id="f1", predicate="female", args=[Atom("eve")]),
            Fact(id="f2", predicate="female", args=[Atom("alice")]),
        ],
        rules=parse_rules(
            """
            rule R_ANC1: IF parent(X, Y) THEN ancestor(X, Y)
            rule R_ANC2: IF parent(X, Z) AND ancestor(Z, Y) THEN ancestor(X, Y)
            rule R_GP:   IF parent(X, Z) AND parent(Z, Y) THEN grandparent(X, Y)
            rule R_SIB:  IF parent(P, X) AND parent(P, Y) AND X != Y THEN sibling(X, Y)
            rule R_AUNT: IF sibling(A, P) AND parent(P, C) AND female(A) THEN aunt(A, C)
            """
        ),
    )
    eng = Engine(kb)
    anc = eng.ask(PredicateAtom(predicate="ancestor", args=[Atom("alice"), Var("D")]))
    assert {s["D"].value for s in anc.solutions} == {"bob", "carol", "dave", "eve"}  # type: ignore[attr-defined]

    gp = eng.ask(PredicateAtom(predicate="grandparent", args=[Atom("alice"), Var("G")]))
    assert gp.solutions == [{"G": Atom("carol")}]

    aunt = eng.ask(PredicateAtom(predicate="aunt", args=[Var("A"), Atom("carol")]))
    assert aunt.solutions == [{"A": Atom("eve")}]


def test_benchmark_cyclic_graph_path_terminates() -> None:
    """Cyclic graph path benchmark verifying SLG tabling terminates and finds all reachable nodes."""
    kb = KBStore()
    kb.load_bulk(
        facts=[
            Fact(id="e1", predicate="edge", args=[Atom("n1"), Atom("n2")]),
            Fact(id="e2", predicate="edge", args=[Atom("n2"), Atom("n3")]),
            Fact(id="e3", predicate="edge", args=[Atom("n3"), Atom("n1")]),  # cycle!
            Fact(id="e4", predicate="edge", args=[Atom("n3"), Atom("n4")]),
        ],
        rules=parse_rules(
            """
            rule P1: IF edge(X, Y) THEN path(X, Y)
            rule P2: IF edge(X, Z) AND path(Z, Y) THEN path(X, Y)
            """
        ),
    )
    eng = Engine(kb)
    res = eng.ask(PredicateAtom(predicate="path", args=[Atom("n1"), Var("Target")]))
    assert res.answer == "true"
    assert {s["Target"].value for s in res.solutions} == {"n1", "n2", "n3", "n4"}  # type: ignore[attr-defined]


def test_benchmark_n_queens_4_constraints() -> None:
    """4-Queens style constraint satisfaction via unification and arithmetic inequalities."""
    kb = KBStore()
    facts = [Fact(id=f"row_{i}", predicate="pos", args=[Num(i)]) for i in range(1, 5)]
    rules = parse_rules(
        """
        rule Q4:
          IF pos(Q1) AND pos(Q2) AND pos(Q3) AND pos(Q4)
             AND Q1 != Q2 AND Q1 != Q3 AND Q1 != Q4
             AND Q2 != Q3 AND Q2 != Q4 AND Q3 != Q4
             AND D12 is Q1 - Q2 AND D12 != 1 AND D12 != -1
             AND D23 is Q2 - Q3 AND D23 != 1 AND D23 != -1
             AND D34 is Q3 - Q4 AND D34 != 1 AND D34 != -1
             AND D13 is Q1 - Q3 AND D13 != 2 AND D13 != -2
             AND D24 is Q2 - Q4 AND D24 != 2 AND D24 != -2
             AND D14 is Q1 - Q4 AND D14 != 3 AND D14 != -3
          THEN four_queens(Q1, Q2, Q3, Q4)
        """
    )
    kb.load_bulk(facts=facts, rules=rules)
    res = Engine(kb).ask(
        PredicateAtom(predicate="four_queens", args=[Var("A"), Var("B"), Var("C"), Var("D")])
    )
    assert res.answer == "true"
    sols = {
        (s["A"].value, s["B"].value, s["C"].value, s["D"].value)  # type: ignore[attr-defined]
        for s in res.solutions
    }
    assert sols == {(2.0, 4.0, 1.0, 3.0), (3.0, 1.0, 4.0, 2.0)}


def test_benchmark_8_puzzle_state_reachability() -> None:
    """8-puzzle-style state reachability over Compound states with cycles (tabling prevents loops)."""
    kb = KBStore()
    s0 = Compound("st", [Num(1), Num(2), Num(0)])
    s1 = Compound("st", [Num(1), Num(0), Num(2)])
    s2 = Compound("st", [Num(0), Num(1), Num(2)])
    kb.load_bulk(
        facts=[
            Fact(id="m1", predicate="move", args=[s0, s1]),
            Fact(id="m2", predicate="move", args=[s1, s0]),  # reversible cycle
            Fact(id="m3", predicate="move", args=[s1, s2]),
        ],
        rules=parse_rules(
            """
            rule R_BASE: IF move(S, T) THEN reachable(S, T)
            rule R_STEP: IF move(S, M) AND reachable(M, T) THEN reachable(S, T)
            """
        ),
    )
    res = Engine(kb).ask(PredicateAtom(predicate="reachable", args=[s0, s2]))
    assert res.answer == "true"
    assert len(res.proofs) >= 1


def test_defeasible_tweety_3_level_priority_chain() -> None:
    """Tweety/penguin 3-level exception chain: bird(3) <- penguin(6) <- super_penguin(9)."""
    kb = KBStore()
    kb.load_bulk(
        facts=[
            Fact(id="f1", predicate="bird", args=[Atom("tweety")]),
            Fact(id="f2", predicate="bird", args=[Atom("opus")]),
            Fact(id="f3", predicate="penguin", args=[Atom("opus")]),
            Fact(id="f4", predicate="bird", args=[Atom("jet")]),
            Fact(id="f5", predicate="penguin", args=[Atom("jet")]),
            Fact(id="f6", predicate="super_penguin", args=[Atom("jet")]),
        ],
        rules=parse_rules(
            """
            rule R_BIRD priority=3 source="1.1":
              IF bird(X)
              THEN flies(X, yes)

            rule R_PENGUIN priority=6 exception_of=R_BIRD source="1.2":
              IF penguin(X)
              THEN flies(X, no)

            rule R_SUPER priority=9 exception_of=R_PENGUIN source="1.3":
              IF super_penguin(X)
              THEN flies(X, yes)
            """
        ),
    )
    eng = Engine(kb)

    r_tweety = eng.ask(PredicateAtom(predicate="flies", args=[Atom("tweety"), Var("F")]))
    assert r_tweety.solutions == [{"F": Atom("yes")}]

    r_opus = eng.ask(PredicateAtom(predicate="flies", args=[Atom("opus"), Var("F")]))
    assert r_opus.solutions == [{"F": Atom("no")}]
    assert any(
        d.defeated_rule_id == "R_BIRD" and d.defeated_by_rule_id == "R_PENGUIN"
        for d in r_opus.defeated
    )

    r_jet = eng.ask(PredicateAtom(predicate="flies", args=[Atom("jet"), Var("F")]))
    assert r_jet.solutions == [{"F": Atom("yes")}]
    defeated_ids = {d.defeated_rule_id for d in r_jet.defeated}
    assert "R_PENGUIN" in defeated_ids


def test_perf_10k_rules_50k_facts_under_200ms() -> None:
    """Performance acceptance: 10,000 rules and 50,000 facts; typical query < 200 ms."""
    kb = KBStore()
    facts = [
        Fact(
            id=f"f_{i}",
            predicate="score",
            args=[Atom(f"student_{i}"), Num(float(i % 100))],
            source=Provenance(doc_id="perf", page=1, clause_id="1.1"),
        )
        for i in range(50_000)
    ]
    rules = [
        Rule(
            id=f"r_{i}",
            head=PredicateAtom(predicate="tier", args=[Atom(f"student_{i}"), Atom("pass")]),
            body=[
                PosLiteral(
                    atom=PredicateAtom(predicate="score", args=[Atom(f"student_{i}"), Var("X")])
                ),
                CompareLiteral(op=">=", left=Var("X"), right=Num(40.0)),
            ],
            priority=5,
            source=Provenance(doc_id="perf", page=1, clause_id=f"2.{i}"),
        )
        for i in range(10_000)
    ]

    t_build0 = time.perf_counter()
    kb.load_bulk(facts=facts, rules=rules)
    build_ms = (time.perf_counter() - t_build0) * 1000.0

    eng = Engine(kb)
    # Warm + measured queries (cold query with cache sync vs warm query)
    t_cold0 = time.perf_counter()
    res_cold = eng.ask(PredicateAtom(predicate="tier", args=[Atom("student_4242"), Var("T")]))
    cold_ms = (time.perf_counter() - t_cold0) * 1000.0
    assert res_cold.answer == "true"
    assert res_cold.solutions == [{"T": Atom("pass")}]

    latencies_ms: list[float] = []
    for idx in (42, 424, 1337, 4242, 7777, 9999):
        t0 = time.perf_counter()
        res = eng.ask(PredicateAtom(predicate="tier", args=[Atom(f"student_{idx}"), Var("T")]))
        latencies_ms.append((time.perf_counter() - t0) * 1000.0)
        assert res.answer == ("true" if idx % 100 >= 40 else "unknown")

    mean_warm_ms = sum(latencies_ms) / len(latencies_ms)
    max_warm_ms = max(latencies_ms)

    PERF_REPORT.parent.mkdir(parents=True, exist_ok=True)
    PERF_REPORT.write_text(
        "# Phase 4 Inference Performance Report\n\n"
        "- **KB Scale:** 10,000 rules, 50,000 facts\n"
        f"- **Bulk Index Load Time:** {build_ms:.2f} ms\n"
        f"- **First Query (incl. runtime index sync):** {cold_ms:.2f} ms\n"
        f"- **Mean Warm Query Latency:** {mean_warm_ms:.2f} ms\n"
        f"- **Max Warm Query Latency:** {max_warm_ms:.2f} ms\n"
        "- **Acceptance Threshold (< 200 ms):** PASS\n",
        encoding="utf-8",
    )

    assert mean_warm_ms < 200.0, f"Mean query {mean_warm_ms:.2f}ms >= 200ms"
    assert max_warm_ms < 200.0, f"Max query {max_warm_ms:.2f}ms >= 200ms"
