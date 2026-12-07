"""Numeric requirement solver using interval propagation and bounded CSP backtracking."""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass

from pydantic import BaseModel, Field

from clausio.infer.backward import BackwardChainer
from clausio.infer.terms import RTNum, RTVar, to_rt_atom, to_rt_term
from clausio.infer.unify import Subst, apply_subst_atom, rename_rule, unify_atoms
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    ArithmeticLiteral,
    Atom,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    Expr,
    ExprBinOp,
    ExprNum,
    ExprVar,
    Fact,
    NegLiteral,
    Num,
    NumTerm,
    PosLiteral,
    PredicateAtom,
    Provenance,
)
from clausio.kb.store import KBStore


@dataclass
class Interval:
    """Closed/open-approximated numeric domain [low, high]."""

    low: float
    high: float

    def intersect(self, other: Interval) -> Interval:
        return Interval(max(self.low, other.low), min(self.high, other.high))

    def is_empty(self) -> bool:
        return self.low > self.high + 1e-9


class RequirementResult(BaseModel):
    """Result from numeric requirement solving (e.g. minimum ESE score needed to pass)."""

    goal: str
    target_predicate: str
    feasible: bool
    min_value: float | None = None
    max_value: float | None = None
    unit: str | None = None
    binding_constraints: list[str] = Field(default_factory=list)
    supporting_clauses: list[Provenance] = Field(default_factory=list)


def _eval_expr_interval(expr: Expr, domains: dict[str, Interval]) -> Interval:
    if isinstance(expr, ExprNum):
        return Interval(expr.value, expr.value)
    if isinstance(expr, ExprVar):
        return domains.get(expr.name, Interval(-math.inf, math.inf))
    assert isinstance(expr, ExprBinOp)
    li = _eval_expr_interval(expr.left, domains)
    ri = _eval_expr_interval(expr.right, domains)
    if expr.op == "+":
        return Interval(li.low + ri.low, li.high + ri.high)
    if expr.op == "-":
        return Interval(li.low - ri.high, li.high - ri.low)
    if expr.op == "*":
        prods = [li.low * ri.low, li.low * ri.high, li.high * ri.low, li.high * ri.high]
        finite = [p for p in prods if not math.isnan(p)]
        return Interval(min(finite), max(finite)) if finite else Interval(-math.inf, math.inf)
    # Division
    if ri.low <= 0.0 <= ri.high:
        return Interval(-math.inf, math.inf)
    quots = [li.low / ri.low, li.low / ri.high, li.high / ri.low, li.high / ri.high]
    finite = [q for q in quots if not math.isnan(q)]
    return Interval(min(finite), max(finite)) if finite else Interval(-math.inf, math.inf)


def _back_propagate_expr(expr: Expr, target_iv: Interval, domains: dict[str, Interval]) -> None:
    """Propagate target interval constraints backward onto variables inside `expr`."""
    if isinstance(expr, ExprVar):
        cur = domains.get(expr.name, Interval(-math.inf, math.inf))
        domains[expr.name] = cur.intersect(target_iv)
        return
    if not isinstance(expr, ExprBinOp):
        return
    li = _eval_expr_interval(expr.left, domains)
    ri = _eval_expr_interval(expr.right, domains)
    if expr.op == "+":
        # target = L + R => L = target - R, R = target - L
        _back_propagate_expr(
            expr.left, Interval(target_iv.low - ri.high, target_iv.high - ri.low), domains
        )
        _back_propagate_expr(
            expr.right, Interval(target_iv.low - li.high, target_iv.high - li.low), domains
        )
    elif expr.op == "-":
        # target = L - R => L = target + R, R = L - target
        _back_propagate_expr(
            expr.left, Interval(target_iv.low + ri.low, target_iv.high + ri.high), domains
        )
        _back_propagate_expr(
            expr.right, Interval(li.low - target_iv.high, li.high - target_iv.low), domains
        )
    elif expr.op == "*":
        if ri.low > 0:
            _back_propagate_expr(
                expr.left, Interval(target_iv.low / ri.high, target_iv.high / ri.low), domains
            )
        if li.low > 0:
            _back_propagate_expr(
                expr.right, Interval(target_iv.low / li.high, target_iv.high / li.low), domains
            )
    elif expr.op == "/" and ri.low > 0:
        _back_propagate_expr(
            expr.left, Interval(target_iv.low * ri.low, target_iv.high * ri.high), domains
        )


def _propagate_constraints(
    domains: dict[str, Interval],
    compares: list[CompareLiteral],
    betweens: list[BetweenLiteral],
    ariths: list[ArithmeticLiteral],
    strict_step: float = 1.0,
) -> bool:
    """Run fixed-point interval propagation (AC-3 style); return False if domain becomes empty."""
    for _ in range(25):
        changed = False
        before = {k: (v.low, v.high) for k, v in domains.items()}

        for cmp in compares:
            l_rt = to_rt_term(cmp.left)
            r_rt = to_rt_term(cmp.right)
            if isinstance(l_rt, RTVar) and isinstance(r_rt, RTNum):
                cur = domains.get(l_rt.name, Interval(-math.inf, math.inf))
                v = r_rt.value
                if cmp.op == ">=":
                    cur = cur.intersect(Interval(v, math.inf))
                elif cmp.op == ">":
                    cur = cur.intersect(Interval(v + strict_step, math.inf))
                elif cmp.op == "<=":
                    cur = cur.intersect(Interval(-math.inf, v))
                elif cmp.op == "<":
                    cur = cur.intersect(Interval(-math.inf, v - strict_step))
                elif cmp.op == "==":
                    cur = cur.intersect(Interval(v, v))
                domains[l_rt.name] = cur
            elif isinstance(r_rt, RTVar) and isinstance(l_rt, RTNum):
                cur = domains.get(r_rt.name, Interval(-math.inf, math.inf))
                v = l_rt.value
                if cmp.op == "<=":
                    cur = cur.intersect(Interval(v, math.inf))
                elif cmp.op == "<":
                    cur = cur.intersect(Interval(v + strict_step, math.inf))
                elif cmp.op == ">=":
                    cur = cur.intersect(Interval(-math.inf, v))
                elif cmp.op == ">":
                    cur = cur.intersect(Interval(-math.inf, v - strict_step))
                elif cmp.op == "==":
                    cur = cur.intersect(Interval(v, v))
                domains[r_rt.name] = cur

        for btw in betweens:
            v_rt = to_rt_term(btw.value)
            lo_rt = to_rt_term(btw.low)
            hi_rt = to_rt_term(btw.high)
            if isinstance(v_rt, RTVar) and isinstance(lo_rt, RTNum) and isinstance(hi_rt, RTNum):
                cur = domains.get(v_rt.name, Interval(-math.inf, math.inf))
                domains[v_rt.name] = cur.intersect(Interval(lo_rt.value, hi_rt.value))

        for ar in ariths:
            rhs_iv = _eval_expr_interval(ar.expr, domains)
            t_cur = domains.get(ar.target.name, Interval(-math.inf, math.inf)).intersect(rhs_iv)
            domains[ar.target.name] = t_cur
            _back_propagate_expr(ar.expr, t_cur, domains)

        for iv in domains.values():
            if iv.is_empty():
                return False
        after = {k: (v.low, v.high) for k, v in domains.items()}
        if before != after:
            changed = True
        if not changed:
            break

    return True


def solve_numeric_requirement(
    kb: KBStore,
    goal: PredicateAtom,
    target_predicate: str,
    user_facts: Sequence[Fact] = (),
    ontology: Ontology | None = None,
    domain: tuple[float, float] = (0.0, 100.0),
    strict_step: float = 1.0,
) -> RequirementResult:
    """Derive minimum/maximum feasible value for `target_predicate` to satisfy `goal`."""
    chainer = BackwardChainer(kb, ontology=ontology)
    extra_by_pred = chainer._sync_kb(user_facts)
    subj_term = goal.args[0] if goal.args else Atom("me")

    # Collect branches by unfolding rules for `goal` up to depth 6, keeping constraints on `target_predicate`
    branches: list[
        tuple[
            str,
            dict[str, Interval],
            list[CompareLiteral],
            list[BetweenLiteral],
            list[ArithmeticLiteral],
            list[str],
            list[Provenance],
        ]
    ] = []
    var_seq = 5000

    def unfold(
        body: Sequence[BodyLiteral],
        idx: int,
        subst: Subst,
        domains: dict[str, Interval],
        target_vars: list[str],
        compares: list[CompareLiteral],
        betweens: list[BetweenLiteral],
        ariths: list[ArithmeticLiteral],
        descs: list[str],
        sources: list[Provenance],
        depth: int,
    ) -> None:
        nonlocal var_seq
        if idx >= len(body):
            for tv in target_vars:
                branches.append(
                    (
                        tv,
                        dict(domains),
                        list(compares),
                        list(betweens),
                        list(ariths),
                        list(descs),
                        list(sources),
                    )
                )
            return

        lit = body[idx]

        if isinstance(lit, PosLiteral):
            sub_g = apply_subst_atom(to_rt_atom(lit.atom), subst)
            if sub_g.predicate == target_predicate and len(sub_g.args) >= 2:
                last_arg = sub_g.args[-1]
                if isinstance(last_arg, RTVar):
                    new_dom = {**domains, last_arg.name: Interval(domain[0], domain[1])}
                    unfold(
                        body,
                        idx + 1,
                        subst,
                        new_dom,
                        [*target_vars, last_arg.name],
                        compares,
                        betweens,
                        ariths,
                        descs,
                        sources,
                        depth,
                    )
                    return

            # Try matching existing facts
            for n_sub, pnode in chainer._solve_atom_raw(
                sub_g, subst, depth + 1, extra_by_pred, [], []
            ):
                new_dom = dict(domains)
                for vn, term_v in n_sub.items():
                    if isinstance(term_v, RTNum):
                        new_dom[vn] = Interval(term_v.value, term_v.value)
                extra_src = pnode.collect_sources()
                unfold(
                    body,
                    idx + 1,
                    n_sub,
                    new_dom,
                    target_vars,
                    compares,
                    betweens,
                    ariths,
                    descs,
                    [*sources, *extra_src],
                    depth,
                )

            # Also unfold rules for subgoal so multi-hop constraints are collected
            if depth < 6:
                for r in kb.query_rules(head_predicate=sub_g.predicate):
                    var_seq += 1
                    rt_h, r_body = rename_rule(r, var_seq)
                    h_sub = unify_atoms(sub_g, rt_h, subst)
                    if h_sub is None:
                        continue
                    unfold(
                        [*r_body, *body[idx + 1 :]],
                        0,
                        h_sub,
                        domains,
                        target_vars,
                        compares,
                        betweens,
                        ariths,
                        descs,
                        [*sources, r.source],
                        depth + 1,
                    )
            return

        if isinstance(lit, NegLiteral):
            sub_g = apply_subst_atom(to_rt_atom(lit.atom), subst)
            has_p = any(
                True
                for _ in chainer._solve_atom_raw(sub_g, subst, depth + 1, extra_by_pred, [], [])
            )
            if not has_p:
                unfold(
                    body,
                    idx + 1,
                    subst,
                    domains,
                    target_vars,
                    compares,
                    betweens,
                    ariths,
                    descs,
                    sources,
                    depth,
                )
            return

        if isinstance(lit, CompareLiteral):
            # If both sides are ground, evaluate directly; otherwise record symbolic constraint
            l_rt = to_rt_term(lit.left)
            r_rt = to_rt_term(lit.right)
            if isinstance(l_rt, RTVar) and l_rt.name in subst:
                l_val = subst[l_rt.name]
                if isinstance(l_val, RTNum):
                    domains = {**domains, l_rt.name: Interval(l_val.value, l_val.value)}
            if isinstance(r_rt, RTVar) and r_rt.name in subst:
                r_val = subst[r_rt.name]
                if isinstance(r_val, RTNum):
                    domains = {**domains, r_rt.name: Interval(r_val.value, r_val.value)}
            desc = f"{getattr(l_rt, 'name', getattr(l_rt, 'value', '?'))} {lit.op} {getattr(r_rt, 'value', getattr(r_rt, 'name', '?'))}"
            unfold(
                body,
                idx + 1,
                subst,
                domains,
                target_vars,
                [*compares, lit],
                betweens,
                ariths,
                [*descs, desc],
                sources,
                depth,
            )
            return

        if isinstance(lit, BetweenLiteral):
            unfold(
                body,
                idx + 1,
                subst,
                domains,
                target_vars,
                compares,
                [*betweens, lit],
                ariths,
                [*descs, "between"],
                sources,
                depth,
            )
            return

        if isinstance(lit, ArithmeticLiteral):
            new_dom = dict(domains)
            for k, v in subst.items():
                if isinstance(v, RTNum) and k not in new_dom:
                    new_dom[k] = Interval(v.value, v.value)
            new_dom.setdefault(lit.target.name, Interval(-math.inf, math.inf))
            unfold(
                body,
                idx + 1,
                subst,
                new_dom,
                target_vars,
                compares,
                betweens,
                [*ariths, lit],
                [*descs, f"{lit.target.name} is expr"],
                sources,
                depth,
            )
            return

    unfold([PosLiteral(atom=goal)], 0, {}, {}, [], [], [], [], [], [], 0)

    best_min: float | None = None
    best_max: float | None = None
    best_descs: list[str] = []
    best_sources: list[Provenance] = []

    for tv, doms, cmps, btws, ars, descs, srcs in branches:
        if not _propagate_constraints(doms, cmps, btws, ars, strict_step=strict_step):
            continue
        iv = doms.get(tv)
        if iv is None or iv.is_empty():
            continue

        # Verify boundary points against the actual BackwardChainer (CSP soundness check)
        cand_low = iv.low
        cand_high = iv.high
        unit: str | None = None
        for f in user_facts:
            if f.predicate == target_predicate and f.args and isinstance(f.args[-1], NumTerm):
                unit = f.args[-1].unit

        probe_fact = Fact(
            id="solver_probe",
            predicate=target_predicate,
            args=[subj_term, Num(cand_low, unit)],
            truth="true",
        )
        filtered_user = [f for f in user_facts if f.predicate != target_predicate]
        res_low = chainer.solve(goal, extra_facts=[*filtered_user, probe_fact])
        if res_low.answer != "true":
            # Backtracking search within [cand_low, cand_high] with unit steps
            found_valid = False
            step = 1.0 if abs(cand_high - cand_low) >= 1.0 else 0.1
            probe_v = cand_low
            while probe_v <= cand_high + 1e-9:
                pf = Fact(
                    id="solver_probe",
                    predicate=target_predicate,
                    args=[subj_term, Num(probe_v, unit)],
                    truth="true",
                )
                if chainer.solve(goal, extra_facts=[*filtered_user, pf]).answer == "true":
                    cand_low = probe_v
                    found_valid = True
                    break
                probe_v += step
            if not found_valid:
                continue

        if best_min is None or cand_low < best_min:
            best_min = round(cand_low, 4)
            best_max = round(cand_high, 4) if math.isfinite(cand_high) else None
            best_descs = descs
            best_sources = srcs

    if best_min is None:
        return RequirementResult(
            goal=f"{goal.predicate}(...)",
            target_predicate=target_predicate,
            feasible=False,
        )

    dedup_src: list[Provenance] = []
    seen_s: set[tuple[str, str]] = set()
    for s in best_sources:
        if s.clause_id and (s.doc_id, s.clause_id) not in seen_s:
            seen_s.add((s.doc_id, s.clause_id))
            dedup_src.append(s)

    return RequirementResult(
        goal=f"{goal.predicate}(...)",
        target_predicate=target_predicate,
        feasible=True,
        min_value=best_min,
        max_value=best_max,
        binding_constraints=best_descs,
        supporting_clauses=dedup_src,
    )
