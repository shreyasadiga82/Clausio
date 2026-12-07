"""Abduction: find minimal sets of missing askable facts needed to prove a goal."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from clausio.infer.backward import BackwardChainer
from clausio.infer.builtins import BUILTIN_PREDICATES, eval_between, eval_compare, eval_expr
from clausio.infer.terms import (
    RTAtom,
    RTNum,
    RTPredicateAtom,
    RTVar,
    format_rt_atom,
    to_rt_atom,
    to_rt_term,
)
from clausio.infer.unify import Subst, apply_subst_atom, rename_rule, unify_atoms
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    ArithmeticLiteral,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    Fact,
    NegLiteral,
    PosLiteral,
    PredicateAtom,
    Provenance,
)
from clausio.kb.store import KBStore


class AbductiveSolution(BaseModel):
    """Minimal set of missing askable hypotheses making the goal true."""

    missing_facts: list[str]
    rule_chain: list[str] = Field(default_factory=list)
    sources: list[Provenance] = Field(default_factory=list)
    size: int


def _collect_askables(
    kb: KBStore, ontology: Ontology | None, explicit: set[str] | None
) -> set[str]:
    askables: set[str] = set(explicit) if explicit else set()
    for f in kb.facts.values():
        if f.askable:
            askables.add(f.predicate)
    if ontology is not None:
        for c in ontology.concepts.values():
            if c.askable:
                askables.add(c.predicate or c.id)
    return askables


def _synthesize_compare_hypothesis(
    lit: CompareLiteral,
    subst: Subst,
    prior_missing: list[RTPredicateAtom],
) -> tuple[Subst, str] | None:
    """If a compare literal involves an unbound variable tied to an askable metric, keep symbolic constraint."""
    l_rt = to_rt_term(lit.left)
    r_rt = to_rt_term(lit.right)
    if isinstance(l_rt, RTVar) and l_rt.name not in subst and isinstance(r_rt, RTNum):
        # Bound variable comes from an abduced metric fact e.g. cgpa(S, C) with C >= 8.5
        _ = prior_missing
        unit_s = f" {r_rt.unit}" if r_rt.unit else ""
        return {**subst, l_rt.name: RTAtom(f"({lit.op} {r_rt.value:g}{unit_s})")}, ""
    return None


def abduce_missing_facts(
    kb: KBStore,
    goal: PredicateAtom,
    extra_facts: Sequence[Fact] = (),
    ontology: Ontology | None = None,
    askable_predicates: set[str] | None = None,
    max_depth: int = 12,
    max_solutions: int = 10,
) -> list[AbductiveSolution]:
    """Return subsumption-minimal sets of missing askable facts that make `goal` provable."""
    chainer = BackwardChainer(kb, ontology=ontology, max_depth=max_depth)
    extra_by_pred = chainer._sync_kb(extra_facts)
    askables = _collect_askables(kb, ontology, askable_predicates)

    raw_solutions: list[tuple[frozenset[str], list[str], list[Provenance]]] = []
    var_counter = 10000

    def search_body(
        body: Sequence[BodyLiteral],
        idx: int,
        subst: Subst,
        depth: int,
        missing: list[str],
        rules_used: list[str],
        sources: list[Provenance],
    ) -> None:
        if len(raw_solutions) >= max_solutions * 4:
            return
        if idx >= len(body):
            raw_solutions.append((frozenset(missing), list(rules_used), list(sources)))
            return

        lit = body[idx]

        if isinstance(lit, PosLiteral):
            sub_g = apply_subst_atom(to_rt_atom(lit.atom), subst)
            # 1. Try proving from existing KB/facts/rules first
            proved_any = False
            for next_sub, _ in chainer._solve_atom_raw(
                sub_g, subst, depth + 1, extra_by_pred, [], []
            ):
                proved_any = True
                search_body(body, idx + 1, next_sub, depth, missing, rules_used, sources)

            # 2. Try decomposing via rules (abduction through rule chains)
            if depth < max_depth:
                nonlocal var_counter
                for r in kb.query_rules(head_predicate=sub_g.predicate):
                    var_counter += 1
                    rt_h, r_body = rename_rule(r, var_counter)
                    h_sub = unify_atoms(sub_g, rt_h, subst)
                    if h_sub is None:
                        continue
                    # Capture subgoal solutions recursively via flattened continuation
                    combined = [*r_body, *body[idx + 1 :]]
                    search_body(
                        combined,
                        0,
                        h_sub,
                        depth + 1,
                        missing,
                        [*rules_used, r.id],
                        [*sources, r.source],
                    )

            # 3. If not proved and predicate is askable (or leaf predicate with no rules), abduce it!
            has_rules = bool(kb.query_rules(head_predicate=sub_g.predicate))
            is_askable = sub_g.predicate in askables or (
                not askables and not has_rules and sub_g.predicate not in BUILTIN_PREDICATES
            )
            if not proved_any and is_askable:
                # If last arg is an unbound variable (numeric threshold coming later), bind symbolic placeholder
                miss_str = format_rt_atom(sub_g)
                search_body(
                    body,
                    idx + 1,
                    subst,
                    depth,
                    [*missing, miss_str],
                    rules_used,
                    sources,
                )
            return

        if isinstance(lit, NegLiteral):
            sub_g = apply_subst_atom(to_rt_atom(lit.atom), subst)
            has_p = any(
                True
                for _ in chainer._solve_atom_raw(sub_g, subst, depth + 1, extra_by_pred, [], [])
            )
            if not has_p:
                search_body(body, idx + 1, subst, depth, missing, rules_used, sources)
            return

        if isinstance(lit, CompareLiteral):
            if eval_compare(lit.op, to_rt_term(lit.left), to_rt_term(lit.right), subst):
                search_body(body, idx + 1, subst, depth, missing, rules_used, sources)
            else:
                syn = _synthesize_compare_hypothesis(lit, subst, [])
                if syn is not None:
                    next_sub, _ = syn
                    l_rt = to_rt_term(lit.left)
                    r_rt = to_rt_term(lit.right)
                    assert isinstance(l_rt, RTVar) and isinstance(r_rt, RTNum)
                    unit_s = f" {r_rt.unit}" if r_rt.unit else ""
                    cond_note = f"{l_rt.name} {lit.op} {r_rt.value:g}{unit_s}"
                    # Annotate the corresponding askable missing fact if present
                    updated_missing = [
                        m.replace(l_rt.name, cond_note) if l_rt.name in m else m for m in missing
                    ]
                    if updated_missing == missing:
                        updated_missing.append(cond_note)
                    search_body(
                        body, idx + 1, next_sub, depth, updated_missing, rules_used, sources
                    )
            return

        if isinstance(lit, BetweenLiteral):
            if eval_between(
                to_rt_term(lit.value), to_rt_term(lit.low), to_rt_term(lit.high), subst
            ):
                search_body(body, idx + 1, subst, depth, missing, rules_used, sources)
            else:
                v_rt = to_rt_term(lit.value)
                lo_rt = to_rt_term(lit.low)
                hi_rt = to_rt_term(lit.high)
                if (
                    isinstance(v_rt, RTVar)
                    and v_rt.name not in subst
                    and isinstance(lo_rt, RTNum)
                    and isinstance(hi_rt, RTNum)
                ):
                    cond_note = f"{v_rt.name} between {lo_rt.value:g} and {hi_rt.value:g}"
                    updated_missing = [
                        m.replace(v_rt.name, cond_note) if v_rt.name in m else m for m in missing
                    ]
                    search_body(body, idx + 1, subst, depth, updated_missing, rules_used, sources)
            return

        if isinstance(lit, ArithmeticLiteral):
            val = eval_expr(lit.expr, subst)
            if val is not None:
                search_body(
                    body,
                    idx + 1,
                    {**subst, lit.target.name: RTNum(val)},
                    depth,
                    missing,
                    rules_used,
                    sources,
                )
            return

    top_lit = PosLiteral(atom=goal)
    search_body([top_lit], 0, {}, 0, [], [], [])

    # Rank by size and remove supersets (subsumption minimization)
    raw_solutions.sort(key=lambda item: (len(item[0]), sorted(item[0])))
    minimal: list[AbductiveSolution] = []
    kept_sets: list[frozenset[str]] = []

    for m_set, r_chain, srcs in raw_solutions:
        if any(prev <= m_set for prev in kept_sets):
            continue
        kept_sets.append(m_set)
        dedup_srcs: list[Provenance] = []
        seen_s: set[tuple[str, str]] = set()
        for s in srcs:
            if s.clause_id and (s.doc_id, s.clause_id) not in seen_s:
                seen_s.add((s.doc_id, s.clause_id))
                dedup_srcs.append(s)
        minimal.append(
            AbductiveSolution(
                missing_facts=sorted(m_set),
                rule_chain=list(dict.fromkeys(r_chain)),
                sources=dedup_srcs,
                size=len(m_set),
            )
        )
        if len(minimal) >= max_solutions:
            break

    return minimal
