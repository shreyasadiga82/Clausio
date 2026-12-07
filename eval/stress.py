"""Stress, noise-robustness, scalability (10^2..10^5 rules), and complex reasoning suites."""

from __future__ import annotations

import json
import random
import time
import tracemalloc
from pathlib import Path
from typing import Any

from clausio.answer import compose_answer
from clausio.infer import Engine
from clausio.ingest.structure import RawBlock, build_clause_tree
from clausio.kb import (
    Atom,
    Fact,
    KBStore,
    Num,
    Ontology,
    PredicateAtom,
    Provenance,
    Rule,
    Var,
    parse_rules,
)
from clausio.kb.schema import CompareLiteral, PosLiteral
from clausio.question import compile_question

ROOT = Path(__file__).resolve().parents[1]


def inject_char_noise(text: str, noise_rate: float, rng: random.Random) -> str:
    """Deterministically inject character-level typos (swap/drop) at `noise_rate`."""
    chars = list(text)
    i = 0
    while i < len(chars) - 1:
        if chars[i].isalpha() and chars[i + 1].isalpha() and rng.random() < noise_rate:
            chars[i], chars[i + 1] = chars[i + 1], chars[i]
            i += 2
        else:
            i += 1
    return "".join(chars)


def run_scalability_suite(
    sizes: tuple[int, ...] = (100, 1_000, 10_000, 100_000),
) -> list[dict[str, Any]]:
    """Measure build time, memory (MB), and warm query latency across 10^2 to 10^5 rules."""
    results: list[dict[str, Any]] = []
    for n in sizes:
        tracemalloc.start()
        kb = KBStore()
        facts = [
            Fact(id=f"sf_{i}", predicate="val", args=[Atom(f"e_{i}"), Num(float(i % 100))])
            for i in range(n)
        ]
        rules = [
            Rule(
                id=f"sr_{i}",
                head=PredicateAtom(predicate="ok", args=[Atom(f"e_{i}"), Atom("yes")]),
                body=[
                    PosLiteral(
                        atom=PredicateAtom(predicate="val", args=[Atom(f"e_{i}"), Var("X")])
                    ),
                    CompareLiteral(op=">=", left=Var("X"), right=Num(50.0)),
                ],
                priority=5,
                source=Provenance(doc_id="scale", clause_id=f"1.{i}"),
            )
            for i in range(n)
        ]
        t0 = time.perf_counter()
        kb.load_bulk(facts=facts, rules=rules)
        build_ms = (time.perf_counter() - t0) * 1000.0

        eng = Engine(kb)
        target_idx = min(n - 1, 75)
        # Warm once
        eng.ask(PredicateAtom(predicate="ok", args=[Atom(f"e_{target_idx}"), Var("Y")]))
        t1 = time.perf_counter()
        res = eng.ask(PredicateAtom(predicate="ok", args=[Atom(f"e_{target_idx}"), Var("Y")]))
        query_ms = (time.perf_counter() - t1) * 1000.0
        _, peak_bytes = tracemalloc.get_traced_memory()
        tracemalloc.stop()

        assert res.answer == ("true" if target_idx % 100 >= 50 else "unknown")
        results.append(
            {
                "rules": n,
                "build_ms": round(build_ms, 2),
                "query_ms": round(query_ms, 3),
                "peak_mb": round(peak_bytes / (1024 * 1024), 2),
            }
        )
    return results


def run_complex_reasoning_suite() -> dict[str, bool]:
    """Verify depth-20 chain, cyclic graph, 3-level exceptions, and 1000-fact aggregation."""
    # 1. Depth-20 chain
    kb20 = KBStore()
    kb20.load_bulk(
        facts=[
            Fact(id=f"f{i}", predicate="link", args=[Atom(f"n{i}"), Atom(f"n{i + 1}")])
            for i in range(20)
        ],
        rules=parse_rules(
            "rule R1: IF link(X, Y) THEN path(X, Y)\nrule R2: IF link(X, Z) AND path(Z, Y) THEN path(X, Y)"
        ),
    )
    ok_chain20 = (
        Engine(kb20).ask(PredicateAtom(predicate="path", args=[Atom("n0"), Atom("n20")])).answer
        == "true"
    )

    # 2. Cyclic rules
    kb_cyc = KBStore()
    kb_cyc.load_bulk(
        facts=[
            Fact(id="c1", predicate="arc", args=[Atom("a"), Atom("b")]),
            Fact(id="c2", predicate="arc", args=[Atom("b"), Atom("a")]),
            Fact(id="c3", predicate="arc", args=[Atom("b"), Atom("c")]),
        ],
        rules=parse_rules(
            "rule C1: IF arc(X, Y) THEN reach(X, Y)\nrule C2: IF arc(X, Z) AND reach(Z, Y) THEN reach(X, Y)"
        ),
    )
    ok_cycle = (
        Engine(kb_cyc).ask(PredicateAtom(predicate="reach", args=[Atom("a"), Atom("c")])).answer
        == "true"
    )

    # 3. 3-level exceptions
    kb_exc = KBStore()
    kb_exc.load_bulk(
        facts=[
            Fact(id="e1", predicate="l1", args=[Atom("x")]),
            Fact(id="e2", predicate="l2", args=[Atom("x")]),
            Fact(id="e3", predicate="l3", args=[Atom("x")]),
        ],
        rules=parse_rules(
            """
            rule R1 priority=1: IF l1(X) THEN permit(X, yes)
            rule R2 priority=5 exception_of=R1: IF l2(X) THEN permit(X, no)
            rule R3 priority=9 exception_of=R2: IF l3(X) THEN permit(X, yes)
            """
        ),
    )
    ok_3lvl = Engine(kb_exc).ask(
        PredicateAtom(predicate="permit", args=[Atom("x"), Var("V")])
    ).solutions == [{"V": Atom("yes")}]

    # 4. Aggregation over 1000 facts
    kb_agg = KBStore()
    kb_agg.load_bulk(
        facts=[Fact(id=f"a{i}", predicate="item", args=[Atom("u"), Num(1.0)]) for i in range(1000)],
        rules=parse_rules("rule RA: IF count(V, item(S, V), N) THEN total_items(S, N)"),
    )
    ok_agg = Engine(kb_agg).ask(
        PredicateAtom(predicate="total_items", args=[Atom("u"), Var("N")])
    ).solutions == [{"N": Num(1000.0)}]

    return {
        "depth_20_chain": ok_chain20,
        "cyclic_rules": ok_cycle,
        "three_level_exceptions": ok_3lvl,
        "agg_1000_facts": ok_agg,
    }


def run_stress_suite(kb: KBStore, ont: Ontology, specs: list[Any]) -> dict[str, Any]:
    """Run noise robustness, paraphrase templates, shuffled clause order, scalability, and complex reasoning."""
    rng = random.Random(42)
    eng = Engine(kb, ontology=ont)

    sample_qs = json.loads(
        (ROOT / "data" / "gold" / "academic_regulations.json").read_text(encoding="utf-8")
    )["questions"][:15]
    noise_results: dict[str, float] = {}
    for rate in (0.05, 0.10, 0.20):
        hits = 0
        for q in sample_qs:
            noisy = inject_char_noise(q["question"], rate, rng)
            cq = compile_question(noisy, ont, specs, kb=kb, use_fuzzy=True)
            if cq.matched_concepts:
                hits += 1
        noise_results[f"{int(rate * 100)}pct"] = round(hits / len(sample_qs), 4)

    # Fixed paraphrase template list
    paraphrases = [
        "Could you tell me the minimum attendance percentage required for the End-Semester Examination?",
        "Tell me the re-evaluation fee per course.",
        "Is a student eligible for the End-Semester Exam with 71% attendance and approved Medical Leave?",
    ]
    para_ok = 0
    for pq in paraphrases:
        cq = compile_question(pq, ont, specs, kb=kb)
        card = compose_answer(cq, eng)
        if not card.abstained and card.citations:
            para_ok += 1

    # Shuffled clause order invariance on structure tree
    blocks = [
        RawBlock(text="1. Section One"),
        RawBlock(text="1.1 First rule."),
        RawBlock(text="1.2 Second rule."),
    ]
    shuffled_blocks = [blocks[2], blocks[0], blocks[1]]
    doc_shuf = build_clause_tree("shuf", "Shuf", "shuf.txt", 1, shuffled_blocks, [])
    shuffle_ok = {c.id for c in doc_shuf.clauses} == {"1", "1.1", "1.2"}

    scalability = run_scalability_suite()
    complex_suite = run_complex_reasoning_suite()

    return {
        "noise_concept_recall": noise_results,
        "paraphrase_accuracy": round(para_ok / len(paraphrases), 4),
        "shuffled_clause_tree_ok": shuffle_ok,
        "scalability": scalability,
        "complex_reasoning": complex_suite,
    }
