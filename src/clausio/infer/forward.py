"""Semi-naive forward chaining to fixpoint with priority agenda and derivation tracking."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from clausio.infer.backward import InferenceResult
from clausio.infer.builtins import (
    BUILTIN_PREDICATES,
    eval_aggregate,
    eval_between,
    eval_builtin_predicate,
    eval_compare,
    eval_expr,
)
from clausio.infer.defeasible import Derivation, resolve_defeasible
from clausio.infer.proof import DefeatRecord, ProofNode
from clausio.infer.terms import (
    RTNum,
    RTPredicateAtom,
    RTTerm,
    RTVar,
    format_rt_atom,
    format_rt_term,
    to_kb_term,
    to_rt_atom,
    to_rt_term,
)
from clausio.infer.unify import (
    Subst,
    apply_subst,
    apply_subst_atom,
    collect_vars,
    is_ground_atom,
    unify_atoms,
)
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    AggregateLiteral,
    ArithmeticLiteral,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    Fact,
    NegLiteral,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    Term,
)
from clausio.kb.store import KBStore


@dataclass
class DerivedFactRecord:
    """Internal record of a base or forward-derived fact and its proof."""

    atom: RTPredicateAtom
    proof: ProofNode
    rule: Rule | None
    source: Provenance


@dataclass
class ForwardState:
    """Materialized fixpoint state produced by ForwardChainer."""

    facts_by_pred: dict[str, list[DerivedFactRecord]] = field(default_factory=dict)
    seen_atoms: set[RTPredicateAtom] = field(default_factory=set)
    defeated: list[DefeatRecord] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    iterations: int = 0
    trace: list[str] = field(default_factory=list)


class ForwardChainer:
    """Semi-naive bottom-up forward chainer with priority agenda and defeasible resolution."""

    def __init__(
        self,
        kb: KBStore,
        ontology: Ontology | None = None,
        max_iterations: int = 128,
    ) -> None:
        self.kb = kb
        self.ontology = ontology
        self.max_iterations = max_iterations

    def _seed_initial_facts(self, extra_facts: Sequence[Fact]) -> ForwardState:
        state = ForwardState()
        for f in [*self.kb.facts.values(), *extra_facts]:
            if f.truth != "true":
                continue
            rt = RTPredicateAtom(f.predicate, tuple(to_rt_term(a) for a in f.args))
            if rt in state.seen_atoms:
                continue
            state.seen_atoms.add(rt)
            rec = DerivedFactRecord(
                atom=rt,
                proof=ProofNode(goal=format_rt_atom(rt), status="fact", source=f.source),
                rule=None,
                source=f.source,
            )
            state.facts_by_pred.setdefault(rt.predicate, []).append(rec)

            # Ontology is-a upward closure for unary facts
            if (
                self.ontology is not None
                and len(rt.args) == 1
                and rt.predicate in self.ontology.concepts
            ):
                for anc_id in self.ontology.ancestors(rt.predicate):
                    anc_rt = RTPredicateAtom(anc_id, rt.args)
                    if anc_rt not in state.seen_atoms:
                        state.seen_atoms.add(anc_rt)
                        anc_rec = DerivedFactRecord(
                            atom=anc_rt,
                            proof=ProofNode(
                                goal=format_rt_atom(anc_rt),
                                status="fact",
                                source=f.source,
                                note=f"is-a from {rt.predicate}",
                            ),
                            rule=None,
                            source=f.source,
                        )
                        state.facts_by_pred.setdefault(anc_id, []).append(anc_rec)
        return state

    def _eval_rule_body_on_state(
        self,
        body: Sequence[BodyLiteral],
        idx: int,
        subst: Subst,
        state: ForwardState,
        delta_by_pred: dict[str, list[DerivedFactRecord]] | None,
        delta_lit_idx: int | None,
    ) -> list[tuple[Subst, list[ProofNode]]]:
        if idx >= len(body):
            return [(subst, [])]

        lit = body[idx]
        results: list[tuple[Subst, list[ProofNode]]] = []

        if isinstance(lit, PosLiteral):
            target = apply_subst_atom(to_rt_atom(lit.atom), subst)
            if target.predicate in BUILTIN_PREDICATES:
                b_sub = eval_builtin_predicate(target.predicate, target.args, subst)
                if b_sub is not None:
                    node = ProofNode(
                        goal=format_rt_atom(apply_subst_atom(target, b_sub)), status="builtin"
                    )
                    for r_sub, r_p in self._eval_rule_body_on_state(
                        body, idx + 1, b_sub, state, delta_by_pred, delta_lit_idx
                    ):
                        results.append((r_sub, [node, *r_p]))
                return results

            # Semi-naive optimization: force the designated literal index to match against delta
            pool = (
                delta_by_pred.get(target.predicate, [])
                if (delta_by_pred is not None and idx == delta_lit_idx)
                else state.facts_by_pred.get(target.predicate, [])
            )
            for rec in pool:
                u_sub = unify_atoms(target, rec.atom, subst)
                if u_sub is not None:
                    for r_sub, r_p in self._eval_rule_body_on_state(
                        body, idx + 1, u_sub, state, delta_by_pred, delta_lit_idx
                    ):
                        results.append((r_sub, [rec.proof, *r_p]))
            return results

        if isinstance(lit, NegLiteral):
            target = apply_subst_atom(to_rt_atom(lit.atom), subst)
            pool = state.facts_by_pred.get(target.predicate, [])
            matched = any(unify_atoms(target, rec.atom, subst) is not None for rec in pool)
            if not matched:
                naf_node = ProofNode(goal=f"NOT {format_rt_atom(target)}", status="naf")
                for r_sub, r_p in self._eval_rule_body_on_state(
                    body, idx + 1, subst, state, delta_by_pred, delta_lit_idx
                ):
                    results.append((r_sub, [naf_node, *r_p]))
            return results

        if isinstance(lit, CompareLiteral):
            l_rt = to_rt_term(lit.left)
            r_rt = to_rt_term(lit.right)
            if eval_compare(lit.op, l_rt, r_rt, subst):
                node = ProofNode(
                    goal=f"{format_rt_term(apply_subst(l_rt, subst))} {lit.op} {format_rt_term(apply_subst(r_rt, subst))}",
                    status="builtin",
                )
                for r_sub, r_p in self._eval_rule_body_on_state(
                    body, idx + 1, subst, state, delta_by_pred, delta_lit_idx
                ):
                    results.append((r_sub, [node, *r_p]))
            return results

        if isinstance(lit, ArithmeticLiteral):
            val = eval_expr(lit.expr, subst)
            if val is not None:
                num_t = RTNum(val)
                cur = apply_subst(RTVar(lit.target.name), subst)
                next_sub: Subst | None = None
                if isinstance(cur, RTVar):
                    next_sub = {**subst, lit.target.name: num_t}
                elif isinstance(cur, RTNum) and abs(cur.value - val) <= 1e-9:
                    next_sub = subst
                if next_sub is not None:
                    node = ProofNode(
                        goal=f"{lit.target.name} is {format_rt_term(num_t)}", status="builtin"
                    )
                    for r_sub, r_p in self._eval_rule_body_on_state(
                        body, idx + 1, next_sub, state, delta_by_pred, delta_lit_idx
                    ):
                        results.append((r_sub, [node, *r_p]))
            return results

        if isinstance(lit, BetweenLiteral):
            if eval_between(
                to_rt_term(lit.value), to_rt_term(lit.low), to_rt_term(lit.high), subst
            ):
                node = ProofNode(goal="between(...)", status="builtin")
                for r_sub, r_p in self._eval_rule_body_on_state(
                    body, idx + 1, subst, state, delta_by_pred, delta_lit_idx
                ):
                    results.append((r_sub, [node, *r_p]))
            return results

        if isinstance(lit, AggregateLiteral):
            sub_sols = [
                s for s, _ in self._eval_rule_body_on_state(lit.goal, 0, subst, state, None, None)
            ]
            tmpl_vars = collect_vars(to_rt_term(lit.template))
            goal_vars: set[str] = set()
            for g in lit.goal:
                if isinstance(g, (PosLiteral, NegLiteral)):
                    for arg in g.atom.args:
                        goal_vars |= collect_vars(to_rt_term(arg))
            group_vars = sorted((goal_vars - tmpl_vars) - set(subst.keys()))
            if group_vars and sub_sols:
                grouped: dict[tuple[RTTerm, ...], list[Subst]] = {}
                for s in sub_sols:
                    gkey = tuple(s.get(v, RTVar(v)) for v in group_vars)
                    grouped.setdefault(gkey, []).append(s)
                for gkey, grp_sols in grouped.items():
                    agg_res = eval_aggregate(lit.func, to_rt_term(lit.template), grp_sols)
                    if agg_res is None:
                        continue
                    g_sub = dict(subst)
                    for vn, gv in zip(group_vars, gkey, strict=True):
                        if not isinstance(gv, RTVar):
                            g_sub[vn] = gv
                    res_rt = apply_subst(to_rt_term(lit.result), g_sub)
                    next_sub_grp: Subst | None = None
                    if isinstance(res_rt, RTVar):
                        next_sub_grp = {**g_sub, res_rt.name: agg_res}
                    elif isinstance(res_rt, RTNum) and abs(res_rt.value - agg_res.value) <= 1e-9:
                        next_sub_grp = g_sub
                    if next_sub_grp is not None:
                        node = ProofNode(
                            goal=f"{lit.func}(...) = {format_rt_term(agg_res)}", status="builtin"
                        )
                        for r_sub, r_p in self._eval_rule_body_on_state(
                            body, idx + 1, next_sub_grp, state, delta_by_pred, delta_lit_idx
                        ):
                            results.append((r_sub, [node, *r_p]))
                return results

            agg_res = eval_aggregate(lit.func, to_rt_term(lit.template), sub_sols)
            if agg_res is not None:
                res_rt = apply_subst(to_rt_term(lit.result), subst)
                next_sub_agg: Subst | None = None
                if isinstance(res_rt, RTVar):
                    next_sub_agg = {**subst, res_rt.name: agg_res}
                elif isinstance(res_rt, RTNum) and abs(res_rt.value - agg_res.value) <= 1e-9:
                    next_sub_agg = subst
                if next_sub_agg is not None:
                    node = ProofNode(
                        goal=f"{lit.func}(...) = {format_rt_term(agg_res)}", status="builtin"
                    )
                    for r_sub, r_p in self._eval_rule_body_on_state(
                        body, idx + 1, next_sub_agg, state, delta_by_pred, delta_lit_idx
                    ):
                        results.append((r_sub, [node, *r_p]))
            return results

        return results

    def _run_fixpoint(
        self,
        state: ForwardState,
        initial_delta: dict[str, list[DerivedFactRecord]],
    ) -> ForwardState:
        """Execute semi-naive fixpoint loop from an initial state and delta."""
        # Index rules by positive body predicates for semi-naive triggering
        rules_sorted = sorted(self.kb.rules.values(), key=lambda r: (-r.priority, r.id))
        rules_by_body_pred: dict[str, list[tuple[Rule, int]]] = {}
        zero_body_rules: list[Rule] = []
        for rule in rules_sorted:
            pos_indices = [
                i
                for i, lit in enumerate(rule.body)
                if isinstance(lit, PosLiteral) and lit.atom.predicate not in BUILTIN_PREDICATES
            ]
            if not pos_indices:
                zero_body_rules.append(rule)
            else:
                for p_idx in pos_indices:
                    lit = rule.body[p_idx]
                    assert isinstance(lit, PosLiteral)
                    rules_by_body_pred.setdefault(lit.atom.predicate, []).append((rule, p_idx))

        delta = initial_delta

        # Trigger zero-body / NAF-only rules on iteration 0
        all_candidates: list[DerivedFactRecord] = []
        for rule in zero_body_rules:
            rt_head = to_rt_atom(rule.head)
            for subst, child_proofs in self._eval_rule_body_on_state(
                rule.body, 0, {}, state, None, None
            ):
                inst = apply_subst_atom(rt_head, subst)
                if is_ground_atom(inst):
                    all_candidates.append(
                        DerivedFactRecord(
                            atom=inst,
                            proof=ProofNode(
                                goal=format_rt_atom(inst),
                                status="proved",
                                rule_id=rule.id,
                                rule_priority=rule.priority,
                                source=rule.source,
                                children=child_proofs,
                            ),
                            rule=rule,
                            source=rule.source,
                        )
                    )

        for _ in range(self.max_iterations):
            state.iterations += 1
            # Trigger only rules whose positive body predicate appeared in delta
            triggered: list[tuple[Rule, int]] = []
            seen_rule_idx: set[tuple[str, int]] = set()
            for pred in delta:
                for rule, p_idx in rules_by_body_pred.get(pred, []):
                    key = (rule.id, p_idx)
                    if key not in seen_rule_idx:
                        seen_rule_idx.add(key)
                        triggered.append((rule, p_idx))
            # Agenda conflict resolution: higher priority first
            triggered.sort(key=lambda pair: (-pair[0].priority, pair[0].id, pair[1]))

            raw_new: list[DerivedFactRecord] = list(all_candidates)
            all_candidates.clear()

            for rule, p_idx in triggered:
                rt_head = to_rt_atom(rule.head)
                for subst, child_proofs in self._eval_rule_body_on_state(
                    rule.body, 0, {}, state, delta, p_idx
                ):
                    inst = apply_subst_atom(rt_head, subst)
                    if not is_ground_atom(inst):
                        continue
                    bindings_fmt = {
                        k: format_rt_term(apply_subst(v, subst)) for k, v in subst.items()
                    }
                    raw_new.append(
                        DerivedFactRecord(
                            atom=inst,
                            proof=ProofNode(
                                goal=format_rt_atom(inst),
                                status="proved",
                                rule_id=rule.id,
                                rule_priority=rule.priority,
                                bindings=bindings_fmt,
                                source=rule.source,
                                children=child_proofs,
                            ),
                            rule=rule,
                            source=rule.source,
                        )
                    )

            if not raw_new:
                break

            # Resolve defeasible conflicts among all derived records before materializing delta
            existing_recs = [r for recs in state.facts_by_pred.values() for r in recs]
            combined_derivs = [
                Derivation(atom=r.atom, subst={}, proof=r.proof, rule=r.rule)
                for r in [*existing_recs, *raw_new]
            ]
            surviving, defeat_recs, conflicts = resolve_defeasible(combined_derivs)
            for drec in defeat_recs:
                if drec not in state.defeated:
                    state.defeated.append(drec)
            for cmsg in conflicts:
                if cmsg not in state.conflicts:
                    state.conflicts.append(cmsg)

            surviving_atoms_rules = {(d.atom, d.rule.id if d.rule else None) for d in surviving}
            # Remove any previously materialized facts that were defeated by newly derived higher-priority rules
            for pred, recs in list(state.facts_by_pred.items()):
                kept_recs = [
                    r
                    for r in recs
                    if (r.atom, r.rule.id if r.rule else None) in surviving_atoms_rules
                ]
                if len(kept_recs) != len(recs):
                    for removed in recs:
                        if removed not in kept_recs:
                            state.seen_atoms.discard(removed.atom)
                    state.facts_by_pred[pred] = kept_recs

            next_delta: dict[str, list[DerivedFactRecord]] = {}
            for rec in raw_new:
                sig = (rec.atom, rec.rule.id if rec.rule else None)
                if sig not in surviving_atoms_rules:
                    continue
                if rec.atom in state.seen_atoms:
                    continue
                state.seen_atoms.add(rec.atom)
                state.facts_by_pred.setdefault(rec.atom.predicate, []).append(rec)
                next_delta.setdefault(rec.atom.predicate, []).append(rec)
                state.trace.append(
                    f"Iter {state.iterations}: derived {format_rt_atom(rec.atom)} via {rec.rule.id if rec.rule else 'fact'}"
                )

            if not next_delta:
                break
            delta = next_delta

        return state

    def materialize(self, extra_facts: Sequence[Fact] = ()) -> ForwardState:
        """Compute the full semi-naive fixpoint over KB facts + extra_facts."""
        state = self._seed_initial_facts(extra_facts)
        initial_delta = {pred: list(recs) for pred, recs in state.facts_by_pred.items()}
        return self._run_fixpoint(state, initial_delta)

    def assert_facts(self, state: ForwardState, new_facts: Sequence[Fact]) -> ForwardState:
        """Incrementally assert new facts into an existing ForwardState and propagate delta."""
        delta: dict[str, list[DerivedFactRecord]] = {}
        for f in new_facts:
            if f.truth != "true":
                continue
            rt = RTPredicateAtom(f.predicate, tuple(to_rt_term(a) for a in f.args))
            if rt in state.seen_atoms:
                continue
            state.seen_atoms.add(rt)
            rec = DerivedFactRecord(
                atom=rt,
                proof=ProofNode(goal=format_rt_atom(rt), status="fact", source=f.source),
                rule=None,
                source=f.source,
            )
            state.facts_by_pred.setdefault(rt.predicate, []).append(rec)
            delta.setdefault(rt.predicate, []).append(rec)
        if not delta:
            return state
        return self._run_fixpoint(state, delta)

    def query(
        self,
        goal: PredicateAtom,
        extra_facts: Sequence[Fact] = (),
    ) -> InferenceResult:
        """Run semi-naive forward chaining to fixpoint and query matching conclusions."""
        state = self.materialize(extra_facts)
        rt_goal = to_rt_atom(goal)
        goal_vars = {a.name for a in rt_goal.args if isinstance(a, RTVar)}
        sols: list[dict[str, Term]] = []
        proofs: list[ProofNode] = []

        for rec in state.facts_by_pred.get(rt_goal.predicate, []):
            m_sub = unify_atoms(rt_goal, rec.atom, {})
            if m_sub is not None:
                sol_map = {
                    vn: to_kb_term(apply_subst(RTVar(vn), m_sub)) for vn in sorted(goal_vars)
                }
                sols.append(sol_map)
                proofs.append(rec.proof)

        if state.conflicts and sols:
            ans: str = "conflict"
        elif sols:
            ans = "true"
        else:
            ans = "unknown"

        return InferenceResult(
            answer=ans,  # type: ignore[arg-type]
            solutions=sols,
            proofs=proofs,
            defeated=state.defeated,
            conflicts=state.conflicts,
            trace=state.trace,
            stats={"iterations": state.iterations, "materialized_facts": len(state.seen_atoms)},
        )
