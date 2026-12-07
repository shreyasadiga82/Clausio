"""Counterfactual reasoning: smallest change to scenario facts that flips the verdict."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from clausio.infer.backward import BackwardChainer
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    Atom,
    AtomTerm,
    BetweenLiteral,
    CompareLiteral,
    Fact,
    Num,
    NumTerm,
    PredicateAtom,
)
from clausio.kb.store import KBStore


class FactChange(BaseModel):
    """Single atomic modification to an askable fact."""

    fact_id: str
    predicate: str
    old_value: str
    new_value: str
    delta: float | None = None


class CounterfactualResult(BaseModel):
    """Minimal set of fact edits that flips the answer for a goal."""

    goal: str
    original_answer: str
    flipped_answer: str
    changes: list[FactChange] = Field(default_factory=list)
    distance: float


def _collect_threshold_candidates(kb: KBStore) -> dict[str, list[float]]:
    """Extract numeric boundary candidates from rules so counterfactual search tests exact thresholds."""
    candidates: dict[str, list[float]] = {}
    for rule in kb.rules.values():
        var_to_pred: dict[str, str] = {}
        for lit in rule.body:
            if hasattr(lit, "atom"):
                atom = lit.atom  # PosLiteral / NegLiteral
                if len(atom.args) >= 2:
                    last = atom.args[-1]
                    if hasattr(last, "name"):
                        var_to_pred[last.name] = atom.predicate
        for lit in rule.body:
            if isinstance(lit, CompareLiteral) and isinstance(lit.right, NumTerm):
                vname = getattr(lit.left, "name", None)
                pred = var_to_pred.get(vname, "*") if vname else "*"
                val = lit.right.value
                bucket = candidates.setdefault(pred, [])
                for probe in (val - 1.0, val, val + 1.0):
                    if probe not in bucket:
                        bucket.append(probe)
            elif isinstance(lit, BetweenLiteral):
                vname = getattr(lit.value, "name", None)
                pred = var_to_pred.get(vname, "*") if vname else "*"
                bucket = candidates.setdefault(pred, [])
                for bound in (lit.low, lit.high):
                    if isinstance(bound, NumTerm):
                        for probe in (bound.value - 1.0, bound.value, bound.value + 1.0):
                            if probe not in bucket:
                                bucket.append(probe)
    return candidates


def find_minimal_counterfactual(
    kb: KBStore,
    goal: PredicateAtom,
    user_facts: Sequence[Fact],
    ontology: Ontology | None = None,
    max_changes: int = 2,
) -> CounterfactualResult | None:
    """Find the smallest change to askable `user_facts` that flips the answer of `goal`."""
    chainer = BackwardChainer(kb, ontology=ontology)
    orig_res = chainer.solve(goal, extra_facts=user_facts)
    orig_ans = orig_res.answer
    target_want_true = orig_ans != "true"

    thresholds = _collect_threshold_candidates(kb)
    all_thresholds = sorted({v for vals in thresholds.values() for v in vals})

    # Identify candidate single-fact perturbations for each fact in user_facts
    # Each option: (fact_index, replacement_fact, FactChange, cost)
    single_edits: list[tuple[int, Fact, FactChange, float]] = []

    for idx, fact in enumerate(user_facts):
        # 1. Boolean truth flip for unary / boolean facts (e.g. medical_leave_approved)
        if len(fact.args) == 1:
            new_truth = "false" if fact.truth == "true" else "true"
            rep = fact.model_copy(update={"truth": new_truth})
            single_edits.append(
                (
                    idx,
                    rep,
                    FactChange(
                        fact_id=fact.id,
                        predicate=fact.predicate,
                        old_value=fact.truth,
                        new_value=new_truth,
                        delta=1.0,
                    ),
                    1.0,
                )
            )
        # 2. Binary yes/no atom flip
        elif len(fact.args) >= 2 and isinstance(fact.args[-1], AtomTerm):
            old_atom = fact.args[-1].value
            if old_atom in {"yes", "no", "true", "false"}:
                new_atom = {"yes": "no", "no": "yes", "true": "false", "false": "true"}[old_atom]
                new_args = [*fact.args[:-1], Atom(new_atom)]
                rep = fact.model_copy(update={"args": new_args})
                single_edits.append(
                    (
                        idx,
                        rep,
                        FactChange(
                            fact_id=fact.id,
                            predicate=fact.predicate,
                            old_value=old_atom,
                            new_value=new_atom,
                            delta=1.0,
                        ),
                        1.0,
                    )
                )
        # 3. Numeric value perturbation around rule thresholds and small deltas
        elif len(fact.args) >= 2 and isinstance(fact.args[-1], NumTerm):
            old_num = fact.args[-1]
            cand_vals: set[float] = set(thresholds.get(fact.predicate, [])) | set(all_thresholds)
            for d in (-10.0, -5.0, -1.0, 0.0, 1.0, 5.0, 10.0):
                cand_vals.add(old_num.value + d)
            for nv in sorted(cand_vals):
                if abs(nv - old_num.value) < 1e-9 or nv < 0:
                    continue
                new_term = Num(nv, old_num.unit)
                new_args = [*fact.args[:-1], new_term]
                rep = fact.model_copy(update={"args": new_args})
                dist = abs(nv - old_num.value)
                single_edits.append(
                    (
                        idx,
                        rep,
                        FactChange(
                            fact_id=fact.id,
                            predicate=fact.predicate,
                            old_value=format_rt_term(to_rt_term(old_num)),
                            new_value=format_rt_term(to_rt_term(new_term)),
                            delta=nv - old_num.value,
                        ),
                        dist,
                    )
                )

    # Also test adding a missing askable boolean fact from rules (e.g. medical_leave_approved(me))
    existing_preds = {f.predicate for f in user_facts}
    subj_term = goal.args[0] if goal.args else Atom("me")
    extra_askables: list[tuple[Fact, FactChange, float]] = []
    for r in kb.rules.values():
        for lit in r.body:
            if (
                hasattr(lit, "atom")
                and len(lit.atom.args) == 1
                and lit.atom.predicate not in existing_preds
            ):
                cand_fact = Fact(
                    id=f"cf_{lit.atom.predicate}",
                    predicate=lit.atom.predicate,
                    args=[subj_term],
                    truth="true",
                    askable=True,
                    origin="user",
                )
                extra_askables.append(
                    (
                        cand_fact,
                        FactChange(
                            fact_id=cand_fact.id,
                            predicate=cand_fact.predicate,
                            old_value="absent",
                            new_value="true",
                            delta=1.0,
                        ),
                        1.0,
                    )
                )

    def _is_flipped(ans: str) -> bool:
        return (ans == "true") if target_want_true else (ans != "true")

    best: CounterfactualResult | None = None

    def _consider(changes: list[FactChange], ans: str, cost: float) -> None:
        nonlocal best
        if best is None or (len(changes), cost) < (len(best.changes), best.distance):
            best = CounterfactualResult(
                goal=f"{goal.predicate}(...)",
                original_answer=orig_ans,
                flipped_answer=ans,
                changes=changes,
                distance=round(cost, 4),
            )

    # 1-change search
    single_edits.sort(key=lambda item: item[3])
    for idx, rep_fact, chg, cost in single_edits:
        trial = list(user_facts)
        trial[idx] = rep_fact
        res_1 = chainer.solve(goal, extra_facts=trial)
        if _is_flipped(res_1.answer):
            _consider([chg], res_1.answer, cost)

    for add_fact, chg, cost in extra_askables:
        trial = [*user_facts, add_fact]
        res_add = chainer.solve(goal, extra_facts=trial)
        if _is_flipped(res_add.answer):
            _consider([chg], res_add.answer, cost)

    if best is not None or max_changes < 2:
        return best

    # 2-change bounded search over top single edits
    top_edits = single_edits[:20]
    for a_i in range(len(top_edits)):
        idx1, rep1, chg1, c1 = top_edits[a_i]
        for b_i in range(a_i + 1, len(top_edits)):
            idx2, rep2, chg2, c2 = top_edits[b_i]
            if idx1 == idx2:
                continue
            trial = list(user_facts)
            trial[idx1] = rep1
            trial[idx2] = rep2
            res_2 = chainer.solve(goal, extra_facts=trial)
            if _is_flipped(res_2.answer):
                _consider([chg1, chg2], res_2.answer, c1 + c2)

    return best
