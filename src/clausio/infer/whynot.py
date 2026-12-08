"""Why-Not explanation: identify first failing premise or defeating rule for a false/unknown goal."""

from __future__ import annotations

from collections.abc import Sequence

from pydantic import BaseModel, Field

from clausio.infer.backward import BackwardChainer
from clausio.infer.builtins import eval_between, eval_compare, eval_expr
from clausio.infer.defeasible import Derivation, resolve_defeasible
from clausio.infer.terms import (
    RTNum,
    RTPredicateAtom,
    RTVar,
    format_rt_atom,
    format_rt_term,
    to_rt_atom,
    to_rt_term,
)
from clausio.infer.unify import Subst, apply_subst, apply_subst_atom, rename_rule, unify_atoms
from clausio.kb.dsl import format_literal
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    AggregateLiteral,
    ArithmeticLiteral,
    BetweenLiteral,
    CompareLiteral,
    Fact,
    NegLiteral,
    PosLiteral,
    PredicateAtom,
    Provenance,
)
from clausio.kb.store import KBStore


class RuleFailureReason(BaseModel):
    """Reason why a single candidate rule failed or was defeated for the target goal."""

    rule_id: str
    rule_priority: int
    status: str  # "failed_premise" | "defeated" | "conflict"
    failing_premise: str | None = None
    defeated_by: str | None = None
    explanation: str
    source: Provenance | None = None


class WhyNotReport(BaseModel):
    """Structured Why-Not explanation for an unproved or defeated goal."""

    goal: str
    proved: bool
    reasons: list[RuleFailureReason] = Field(default_factory=list)


def explain_why_not(
    kb: KBStore,
    goal: PredicateAtom,
    extra_facts: Sequence[Fact] = (),
    ontology: Ontology | None = None,
) -> WhyNotReport:
    """Explain why `goal` is false or unknown by inspecting candidate rules and defeats."""
    chainer = BackwardChainer(kb, ontology=ontology)
    res = chainer.solve(goal, extra_facts=extra_facts, apply_defeasible=True)
    rt_goal = to_rt_atom(goal)
    goal_str = format_rt_atom(rt_goal)

    if res.answer == "true":
        return WhyNotReport(goal=goal_str, proved=True, reasons=[])

    extra_by_pred = chainer._sync_kb(extra_facts)
    reasons: list[RuleFailureReason] = []

    # Check if goal failed due to a defeasible defeat
    broad_goal = rt_goal
    if len(rt_goal.args) >= 2 and not isinstance(rt_goal.args[-1], RTVar):
        broad_goal = RTPredicateAtom(rt_goal.predicate, (*rt_goal.args[:-1], RTVar("__WHYNOT_OUT")))

    all_derivs: list[Derivation] = []
    for sub, pnode in chainer._solve_atom_raw(broad_goal, {}, 0, extra_by_pred, [], []):
        all_derivs.append(
            Derivation(
                atom=apply_subst_atom(broad_goal, sub),
                subst=sub,
                proof=pnode,
                rule=kb.get_rule(pnode.rule_id) if pnode.rule_id else None,
            )
        )
    _, defeat_recs, _ = resolve_defeasible(all_derivs)
    defeat_map = {d.defeated_rule_id: d for d in defeat_recs}

    # Inspect every candidate rule whose head unifies with goal
    # (or shares predicate + subject when goal asks a polar "yes" outcome like Grace/Probation variants)
    allow_outcome_variants = (
        len(rt_goal.args) >= 2 and getattr(rt_goal.args[-1], "value", None) == "yes"
    )
    rules = kb.query_rules(head_predicate=goal.predicate)
    for rule in rules:
        rt_head, renamed_body = rename_rule(rule, 9999)
        h_sub = unify_atoms(rt_goal, rt_head, {})
        if h_sub is None and allow_outcome_variants and len(rt_head.args) >= 2:
            head_out = str(getattr(rt_head.args[-1], "value", "")).lower()
            if not head_out.startswith("no") and head_out not in {"denied", "false"}:
                h_sub = unify_atoms(broad_goal, rt_head, {})
        if h_sub is None:
            continue

        if rule.id in defeat_map:
            drec = defeat_map[rule.id]
            reasons.append(
                RuleFailureReason(
                    rule_id=rule.id,
                    rule_priority=rule.priority,
                    status="defeated",
                    defeated_by=drec.defeated_by_rule_id,
                    explanation=f"Rule {rule.id} matched, but was overridden: {drec.reason}",
                    source=rule.source,
                )
            )
            continue

        # Walk body literals sequentially and record the deepest partial match's failing premise
        best_fail_idx = 0
        best_fail_desc = ""
        current_states: list[Subst] = [h_sub]

        for idx, lit in enumerate(renamed_body):
            next_states: list[Subst] = []
            for st in current_states:
                if isinstance(lit, PosLiteral):
                    sub_g = apply_subst_atom(to_rt_atom(lit.atom), st)
                    for n_sub, _ in chainer._solve_atom_raw(sub_g, st, 1, extra_by_pred, [], []):
                        next_states.append(n_sub)
                elif isinstance(lit, NegLiteral):
                    sub_g = apply_subst_atom(to_rt_atom(lit.atom), st)
                    has_p = any(
                        True for _ in chainer._solve_atom_raw(sub_g, st, 1, extra_by_pred, [], [])
                    )
                    if not has_p:
                        next_states.append(st)
                elif isinstance(lit, CompareLiteral):
                    if eval_compare(lit.op, to_rt_term(lit.left), to_rt_term(lit.right), st):
                        next_states.append(st)
                elif isinstance(lit, BetweenLiteral):
                    if eval_between(
                        to_rt_term(lit.value), to_rt_term(lit.low), to_rt_term(lit.high), st
                    ):
                        next_states.append(st)
                elif isinstance(lit, ArithmeticLiteral):
                    val = eval_expr(lit.expr, st)
                    if val is not None:
                        next_states.append({**st, lit.target.name: RTNum(val)})
                elif isinstance(lit, AggregateLiteral):
                    # Try solving aggregate subgoal
                    sols = list(chainer._solve_body(lit.goal, 0, st, 1, extra_by_pred, [], []))
                    if sols:
                        next_states.append(st)

            if not next_states:
                best_fail_idx = idx
                if current_states:
                    st0 = current_states[0]
                    if isinstance(lit, PosLiteral):
                        best_fail_desc = format_rt_atom(apply_subst_atom(to_rt_atom(lit.atom), st0))
                    elif isinstance(lit, NegLiteral):
                        best_fail_desc = (
                            f"NOT {format_rt_atom(apply_subst_atom(to_rt_atom(lit.atom), st0))}"
                        )
                    elif isinstance(lit, CompareLiteral):
                        l_s = format_rt_term(apply_subst(to_rt_term(lit.left), st0))
                        r_s = format_rt_term(apply_subst(to_rt_term(lit.right), st0))
                        best_fail_desc = f"{l_s} {lit.op} {r_s}"
                    elif isinstance(lit, BetweenLiteral):
                        v_s = format_rt_term(apply_subst(to_rt_term(lit.value), st0))
                        lo_s = format_rt_term(apply_subst(to_rt_term(lit.low), st0))
                        hi_s = format_rt_term(apply_subst(to_rt_term(lit.high), st0))
                        best_fail_desc = f"{v_s} between {lo_s} and {hi_s}"
                    else:
                        best_fail_desc = format_literal(lit)
                else:
                    best_fail_desc = format_literal(lit)
                break
            current_states = next_states
        else:
            # Body succeeded in raw resolution, so check if defeated by another rule
            if rule.id in defeat_map:
                drec = defeat_map[rule.id]
                reasons.append(
                    RuleFailureReason(
                        rule_id=rule.id,
                        rule_priority=rule.priority,
                        status="defeated",
                        defeated_by=drec.defeated_by_rule_id,
                        explanation=drec.reason,
                        source=rule.source,
                    )
                )
            continue

        reasons.append(
            RuleFailureReason(
                rule_id=rule.id,
                rule_priority=rule.priority,
                status="failed_premise",
                failing_premise=best_fail_desc,
                explanation=(
                    f"Rule {rule.id} (clause {rule.source.clause_id or 'N/A'}) failed at "
                    f"premise #{best_fail_idx + 1}: {best_fail_desc}"
                ),
                source=rule.source,
            )
        )

    if not reasons and not rules:
        reasons.append(
            RuleFailureReason(
                rule_id="none",
                rule_priority=0,
                status="failed_premise",
                failing_premise=goal_str,
                explanation=f"No rules or facts in the Knowledge Base conclude '{goal_str}'.",
            )
        )

    extra_pred_set = {f.predicate for f in extra_facts if f.predicate != "student"}

    def _reason_rank(item: RuleFailureReason) -> tuple[int, int, int]:
        if item.status == "defeated":
            return (0, 0, -item.rule_priority)
        fp = item.failing_premise or ""
        uses_user_op = 1 if any(op in fp for op in ("<", ">", "==", "!=", "between")) else 0
        uses_user_pred = 1 if any(p in fp for p in extra_pred_set) else 0
        # Prefer rules whose failure involves bound scenario comparison or deepest partial match
        depth_hint = 0
        m_idx = item.explanation.find("premise #")
        if m_idx >= 0:
            tail = item.explanation[m_idx + 9 :].split(":", 1)[0].strip()
            if tail.isdigit():
                depth_hint = int(tail)
        return (1, -(uses_user_op * 10 + depth_hint * 8 + uses_user_pred * 3), -item.rule_priority)

    reasons.sort(key=_reason_rank)
    return WhyNotReport(goal=goal_str, proved=False, reasons=reasons)
