"""Goal-directed tabled SLD backward chaining with NAF, builtins, and defeasible resolution."""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from typing import Any, Literal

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
from clausio.infer.tabling import TableCache, canonical_goal_key
from clausio.infer.terms import (
    RTNum,
    RTPredicateAtom,
    RTVar,
    format_rt_atom,
    format_rt_term,
    to_kb_term,
    to_rt_atom,
    to_rt_term,
)
from clausio.infer.unify import Subst, apply_subst, apply_subst_atom, rename_rule, unify_atoms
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
    Rule,
    Term,
)
from clausio.kb.store import KBStore


@dataclass
class InferenceResult:
    """Structured result returned by Engine.ask(...)."""

    answer: Literal["true", "false", "unknown", "conflict"]
    solutions: list[dict[str, Term]] = field(default_factory=list)
    proofs: list[ProofNode] = field(default_factory=list)
    defeated: list[DefeatRecord] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)
    trace: list[str] = field(default_factory=list)
    stats: dict[str, Any] = field(default_factory=dict)


class BackwardChainer:
    """Tabled SLD backward chainer supporting NAF, arithmetic, aggregates, and defeasible rules."""

    def __init__(
        self,
        kb: KBStore,
        ontology: Ontology | None = None,
        max_depth: int = 64,
    ) -> None:
        self.kb = kb
        self.ontology = ontology
        self.max_depth = max_depth
        self.table = TableCache(kb_version=kb.version)
        self._var_counter = 0
        self._steps = 0
        self._rt_fact_cache: dict[str, tuple[RTPredicateAtom, Fact]] = {}
        self._cached_kb_version = -1

    def _sync_kb(
        self, extra_facts: Sequence[Fact]
    ) -> dict[str, list[tuple[RTPredicateAtom, Fact]]]:
        """Prepare runtime fact index (reusing cached KB facts across queries)."""
        self.table.ensure_version(self.kb.version)
        if self._cached_kb_version != self.kb.version:
            self._rt_fact_cache.clear()
            for fid, fact in self.kb.facts.items():
                self._rt_fact_cache[fid] = (
                    RTPredicateAtom(fact.predicate, tuple(to_rt_term(a) for a in fact.args)),
                    fact,
                )
            self._cached_kb_version = self.kb.version

        # Overlay transient scenario facts lazily per predicate only when extra_facts given
        extra_by_pred: dict[str, list[tuple[RTPredicateAtom, Fact]]] = {}
        for f in extra_facts:
            rt = RTPredicateAtom(f.predicate, tuple(to_rt_term(a) for a in f.args))
            extra_by_pred.setdefault(f.predicate, []).append((rt, f))
        return extra_by_pred

    def _candidate_facts(
        self,
        goal: RTPredicateAtom,
        extra_by_pred: dict[str, list[tuple[RTPredicateAtom, Fact]]],
    ) -> list[tuple[RTPredicateAtom, Fact]]:
        """Lookup candidate facts using KBStore's O(1) predicate + arg0 indexes."""
        arg0_kb = (
            to_kb_term(goal.args[0]) if goal.args and not isinstance(goal.args[0], RTVar) else None
        )
        kb_facts = self.kb.query_facts(predicate=goal.predicate, arg0=arg0_kb)
        out: list[tuple[RTPredicateAtom, Fact]] = []
        for f in kb_facts:
            cached = self._rt_fact_cache.get(f.id)
            if cached is not None:
                out.append(cached)
            else:
                out.append((RTPredicateAtom(f.predicate, tuple(to_rt_term(a) for a in f.args)), f))
        if goal.predicate in extra_by_pred:
            out.extend(extra_by_pred[goal.predicate])
        return out

    def _candidate_rules(self, goal: RTPredicateAtom) -> list[Rule]:
        """Lookup candidate rules using KBStore's O(1) head predicate + arg0 indexes."""
        arg0_kb = (
            to_kb_term(goal.args[0]) if goal.args and not isinstance(goal.args[0], RTVar) else None
        )
        return self.kb.query_rules(head_predicate=goal.predicate, arg0=arg0_kb)

    def _next_counter(self) -> int:
        self._var_counter += 1
        return self._var_counter

    def _solve_body(
        self,
        literals: Sequence[BodyLiteral],
        idx: int,
        subst: Subst,
        depth: int,
        extra_by_pred: dict[str, list[tuple[RTPredicateAtom, Fact]]],
        trace: list[str],
        defeats_out: list[DefeatRecord],
        active_stack: frozenset[RTPredicateAtom] = frozenset(),
    ) -> Iterator[tuple[Subst, list[ProofNode]]]:
        if idx >= len(literals):
            yield subst, []
            return

        lit = literals[idx]

        if isinstance(lit, PosLiteral):
            sub_goal = apply_subst_atom(to_rt_atom(lit.atom), subst)
            for next_subst, child_proof in self._solve_atom_raw(
                sub_goal, subst, depth + 1, extra_by_pred, trace, defeats_out, active_stack
            ):
                for rest_subst, rest_proofs in self._solve_body(
                    literals,
                    idx + 1,
                    next_subst,
                    depth,
                    extra_by_pred,
                    trace,
                    defeats_out,
                    active_stack,
                ):
                    yield rest_subst, [child_proof, *rest_proofs]
            return

        if isinstance(lit, NegLiteral):
            sub_goal = apply_subst_atom(to_rt_atom(lit.atom), subst)
            # Check explicit false fact OR absence of proof
            has_proof = False
            for _ in self._solve_atom_raw(
                sub_goal, subst, depth + 1, extra_by_pred, trace, defeats_out, active_stack
            ):
                has_proof = True
                break
            if not has_proof:
                naf_node = ProofNode(
                    goal=f"NOT {format_rt_atom(sub_goal)}",
                    status="naf",
                    note="negation-as-failure succeeded",
                )
                for rest_subst, rest_proofs in self._solve_body(
                    literals,
                    idx + 1,
                    subst,
                    depth,
                    extra_by_pred,
                    trace,
                    defeats_out,
                    active_stack,
                ):
                    yield rest_subst, [naf_node, *rest_proofs]
            return

        if isinstance(lit, CompareLiteral):
            l_rt = to_rt_term(lit.left)
            r_rt = to_rt_term(lit.right)
            if eval_compare(lit.op, l_rt, r_rt, subst):
                l_show = format_rt_term(apply_subst(l_rt, subst))
                r_show = format_rt_term(apply_subst(r_rt, subst))
                node = ProofNode(goal=f"{l_show} {lit.op} {r_show}", status="builtin")
                for rest_subst, rest_proofs in self._solve_body(
                    literals,
                    idx + 1,
                    subst,
                    depth,
                    extra_by_pred,
                    trace,
                    defeats_out,
                    active_stack,
                ):
                    yield rest_subst, [node, *rest_proofs]
            return

        if isinstance(lit, ArithmeticLiteral):
            val = eval_expr(lit.expr, subst)
            if val is None:
                return
            num_term = RTNum(val)
            target_var = RTVar(lit.target.name)
            cur = apply_subst(target_var, subst)
            if isinstance(cur, RTVar):
                next_subst = {**subst, lit.target.name: num_term}
            elif isinstance(cur, RTNum) and abs(cur.value - val) <= 1e-9:
                next_subst = subst
            else:
                return
            node = ProofNode(
                goal=f"{lit.target.name} is {format_rt_term(num_term)}",
                status="builtin",
            )
            for rest_subst, rest_proofs in self._solve_body(
                literals,
                idx + 1,
                next_subst,
                depth,
                extra_by_pred,
                trace,
                defeats_out,
                active_stack,
            ):
                yield rest_subst, [node, *rest_proofs]
            return

        if isinstance(lit, BetweenLiteral):
            v_rt = to_rt_term(lit.value)
            lo_rt = to_rt_term(lit.low)
            hi_rt = to_rt_term(lit.high)
            if eval_between(v_rt, lo_rt, hi_rt, subst):
                v_s = format_rt_term(apply_subst(v_rt, subst))
                lo_s = format_rt_term(apply_subst(lo_rt, subst))
                hi_s = format_rt_term(apply_subst(hi_rt, subst))
                node = ProofNode(goal=f"{v_s} between {lo_s} and {hi_s}", status="builtin")
                for rest_subst, rest_proofs in self._solve_body(
                    literals,
                    idx + 1,
                    subst,
                    depth,
                    extra_by_pred,
                    trace,
                    defeats_out,
                    active_stack,
                ):
                    yield rest_subst, [node, *rest_proofs]
            return

        if isinstance(lit, AggregateLiteral):
            sub_sols = [
                s
                for s, _ in self._solve_body(
                    lit.goal, 0, subst, depth + 1, extra_by_pred, trace, defeats_out, active_stack
                )
            ]
            agg_res = eval_aggregate(lit.func, to_rt_term(lit.template), sub_sols)
            if agg_res is None:
                return
            res_rt = apply_subst(to_rt_term(lit.result), subst)
            if isinstance(res_rt, RTVar):
                next_subst = {**subst, res_rt.name: agg_res}
            elif isinstance(res_rt, RTNum) and abs(res_rt.value - agg_res.value) <= 1e-9:
                next_subst = subst
            else:
                return
            node = ProofNode(
                goal=f"{lit.func}(...) = {format_rt_term(agg_res)}",
                status="builtin",
            )
            for rest_subst, rest_proofs in self._solve_body(
                literals,
                idx + 1,
                next_subst,
                depth,
                extra_by_pred,
                trace,
                defeats_out,
                active_stack,
            ):
                yield rest_subst, [node, *rest_proofs]
            return

    def _solve_atom_raw(
        self,
        goal: RTPredicateAtom,
        subst: Subst,
        depth: int,
        extra_by_pred: dict[str, list[tuple[RTPredicateAtom, Fact]]],
        trace: list[str],
        defeats_out: list[DefeatRecord],
        active_stack: frozenset[RTPredicateAtom] = frozenset(),
    ) -> Iterator[tuple[Subst, ProofNode]]:
        """Resolve an atom against builtins, facts, and rules with tabling and cycle protection."""
        if depth > self.max_depth:
            return
        self._steps += 1

        # 1. Builtin predicates
        if goal.predicate in BUILTIN_PREDICATES:
            b_subst = eval_builtin_predicate(goal.predicate, goal.args, subst)
            if b_subst is not None:
                inst = apply_subst_atom(goal, b_subst)
                yield b_subst, ProofNode(goal=format_rt_atom(inst), status="builtin")
            return

        # 2. Tabling lookup (only when no transient extra_facts alter the KB, or per-query table)
        use_table = not extra_by_pred
        key = canonical_goal_key(goal)
        if use_table:
            _, entry = self.table.get_entry(goal)
            if entry is not None and entry.complete:
                for ans_atom in entry.answers:
                    m_subst = unify_atoms(goal, ans_atom, subst)
                    if m_subst is not None:
                        yield (
                            m_subst,
                            ProofNode(
                                goal=format_rt_atom(apply_subst_atom(goal, m_subst)),
                                status="proved",
                                note="tabled",
                            ),
                        )
                return

        if key in active_stack:
            # Cycle detected: yield any already tabled answers and avoid infinite recursion
            entry = self.table.entries.get(key)
            if entry is not None:
                for ans_atom in list(entry.answers):
                    m_subst = unify_atoms(goal, ans_atom, subst)
                    if m_subst is not None:
                        yield (
                            m_subst,
                            ProofNode(
                                goal=format_rt_atom(apply_subst_atom(goal, m_subst)),
                                status="proved",
                                note="tabled-cycle",
                            ),
                        )
            return

        next_active = active_stack | {key}
        try:
            # 3. Direct Facts (and ontology is-a fallback when unary entity predicate queried)
            for rt_fact, fact_obj in self._candidate_facts(goal, extra_by_pred):
                if fact_obj.truth != "true":
                    continue
                f_subst = unify_atoms(goal, rt_fact, subst)
                if f_subst is not None:
                    inst = apply_subst_atom(goal, f_subst)
                    if use_table:
                        self.table.add_answer(key, inst)
                    yield (
                        f_subst,
                        ProofNode(
                            goal=format_rt_atom(inst),
                            status="fact",
                            source=fact_obj.source,
                        ),
                    )

            # Ontology is-a inheritance for unary concept predicates (e.g., student(alice) from ug_student(alice))
            if (
                self.ontology is not None
                and len(goal.args) == 1
                and goal.predicate in self.ontology.concepts
            ):
                for desc_id in self.ontology.descendants(goal.predicate):
                    sub_goal = RTPredicateAtom(desc_id, goal.args)
                    for rt_fact, fact_obj in self._candidate_facts(sub_goal, extra_by_pred):
                        if fact_obj.truth != "true":
                            continue
                        f_subst = unify_atoms(sub_goal, rt_fact, subst)
                        if f_subst is not None:
                            inst = apply_subst_atom(goal, f_subst)
                            if use_table:
                                self.table.add_answer(key, inst)
                            yield (
                                f_subst,
                                ProofNode(
                                    goal=format_rt_atom(inst),
                                    status="fact",
                                    source=fact_obj.source,
                                    note=f"via is-a ({desc_id} -> {goal.predicate})",
                                ),
                            )

            # 4. Rules
            rules = self._candidate_rules(goal)
            for rule in rules:
                counter = self._next_counter()
                rt_head, renamed_body = rename_rule(rule, counter)
                h_subst = unify_atoms(goal, rt_head, subst)
                if h_subst is None:
                    continue
                trace.append(f"Try rule {rule.id} on {format_rt_atom(goal)}")
                for b_subst, child_proofs in self._solve_body(
                    renamed_body,
                    0,
                    h_subst,
                    depth + 1,
                    extra_by_pred,
                    trace,
                    defeats_out,
                    next_active,
                ):
                    inst = apply_subst_atom(goal, b_subst)
                    bindings_fmt = {
                        k: format_rt_term(apply_subst(v, b_subst))
                        for k, v in b_subst.items()
                        if not k.startswith("_") and "_" not in k
                    }
                    node = ProofNode(
                        goal=format_rt_atom(inst),
                        status="proved",
                        rule_id=rule.id,
                        rule_priority=rule.priority,
                        bindings=bindings_fmt,
                        source=rule.source,
                        children=child_proofs,
                    )
                    if use_table:
                        self.table.add_answer(key, inst)
                    yield b_subst, node
        finally:
            if use_table and depth == 0:
                entry = self.table.get_or_create(key)
                entry.complete = True

    def solve(
        self,
        goal: PredicateAtom,
        extra_facts: Sequence[Fact] = (),
        *,
        apply_defeasible: bool = True,
    ) -> InferenceResult:
        """Solve a goal atom via tabled backward chaining with optional defeasible defeat resolution."""
        self._steps = 0
        extra_by_pred = self._sync_kb(extra_facts)
        # If transient scenario facts are present, use a fresh isolated table so shared cache stays clean
        saved_table = self.table
        if extra_by_pred:
            self.table = TableCache(kb_version=self.kb.version)

        trace: list[str] = []
        defeats_out: list[DefeatRecord] = []
        rt_goal = to_rt_atom(goal)

        try:
            if not apply_defeasible:
                sols: list[dict[str, Term]] = []
                proofs: list[ProofNode] = []
                goal_vars = {arg.name for arg in rt_goal.args if isinstance(arg, RTVar)}
                for subst, pnode in self._solve_atom_raw(
                    rt_goal, {}, 0, extra_by_pred, trace, defeats_out
                ):
                    sol_map = {
                        vn: to_kb_term(apply_subst(RTVar(vn), subst)) for vn in sorted(goal_vars)
                    }
                    sols.append(sol_map)
                    proofs.append(pnode)
                return InferenceResult(
                    answer="true" if sols else "unknown",
                    solutions=sols,
                    proofs=proofs,
                    defeated=defeats_out,
                    trace=trace,
                    stats={"steps": self._steps, "table_hits": self.table.hits},
                )

            # For defeasible resolution, evaluate all outcomes on the goal's predicate/subject
            # by broadening the last argument to a fresh wildcard variable when >= 2 args
            broad_goal = rt_goal
            has_outcome_arg = len(rt_goal.args) >= 2 and not isinstance(rt_goal.args[-1], RTVar)
            if has_outcome_arg:
                broad_goal = RTPredicateAtom(
                    rt_goal.predicate,
                    (*rt_goal.args[:-1], RTVar("__OUTCOME_PROBE")),
                )

            derivations: list[Derivation] = []
            for subst, pnode in self._solve_atom_raw(
                broad_goal, {}, 0, extra_by_pred, trace, defeats_out
            ):
                derived_atom = apply_subst_atom(broad_goal, subst)
                rule_obj = self.kb.get_rule(pnode.rule_id) if pnode.rule_id else None
                derivations.append(
                    Derivation(atom=derived_atom, subst=subst, proof=pnode, rule=rule_obj)
                )

            surviving, defeat_recs, conflicts = resolve_defeasible(derivations)
            defeats_out.extend(defeat_recs)

            # Filter surviving derivations back against the exact requested goal
            matching: list[Derivation] = []
            for d in surviving:
                m_subst = unify_atoms(rt_goal, d.atom, d.subst)
                if m_subst is not None:
                    matching.append(
                        Derivation(atom=d.atom, subst=m_subst, proof=d.proof, rule=d.rule)
                    )

            goal_vars = {arg.name for arg in rt_goal.args if isinstance(arg, RTVar)}
            sols = []
            proofs = []
            seen_sol_keys: set[tuple[tuple[str, str], ...]] = set()
            for d in matching:
                sol_map = {
                    vn: to_kb_term(apply_subst(RTVar(vn), d.subst)) for vn in sorted(goal_vars)
                }
                sig = tuple((k, format_rt_term(to_rt_term(v))) for k, v in sol_map.items())
                if sig not in seen_sol_keys or not goal_vars:
                    seen_sol_keys.add(sig)
                    sols.append(sol_map)
                    proofs.append(d.proof)

            # Determine explicit false vs unknown vs conflict
            if conflicts and (matching or len(surviving) >= 2):
                # Check if surviving conflicts actually match subject of requested goal
                ans: Literal["true", "false", "unknown", "conflict"] = "conflict"
            elif sols:
                ans = "true"
            elif has_outcome_arg and surviving:
                # Another outcome value survived for the same subject (e.g. yes defeated, no survived)
                ans = "false"
                proofs = [d.proof for d in surviving]
            else:
                # Check explicit truth="false" fact in KB
                false_proofs: list[ProofNode] = []
                for rt_f, f in self._candidate_facts(rt_goal, extra_by_pred):
                    if f.truth != "false":
                        continue
                    u_sub = unify_atoms(rt_goal, rt_f, {})
                    if u_sub is not None:
                        inst = apply_subst_atom(rt_goal, u_sub)
                        false_proofs.append(
                            ProofNode(
                                goal=format_rt_atom(inst),
                                status="fact",
                                source=f.source,
                                note="explicitly false in document",
                            )
                        )
                if false_proofs:
                    ans = "false"
                    proofs = false_proofs
                else:
                    ans = "unknown"

            return InferenceResult(
                answer=ans,
                solutions=sols,
                proofs=proofs,
                defeated=defeats_out,
                conflicts=conflicts,
                trace=trace,
                stats={"steps": self._steps, "table_hits": self.table.hits},
            )
        finally:
            self.table = saved_table

    def iter_solutions(
        self,
        goal: PredicateAtom,
        extra_facts: Sequence[Fact] = (),
    ) -> Iterator[tuple[Subst, ProofNode]]:
        """Lazily stream raw (Subst, ProofNode) solutions for a goal."""
        extra_by_pred = self._sync_kb(extra_facts)
        trace: list[str] = []
        defeats_out: list[DefeatRecord] = []
        yield from self._solve_atom_raw(to_rt_atom(goal), {}, 0, extra_by_pred, trace, defeats_out)
