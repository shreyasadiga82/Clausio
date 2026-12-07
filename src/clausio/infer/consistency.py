"""Knowledge Base consistency checker: boundary probing, contradictions, overlaps, cycles."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from clausio.infer.backward import BackwardChainer
from clausio.kb.schema import (
    Atom,
    BetweenLiteral,
    CompareLiteral,
    Fact,
    NegLiteral,
    Num,
    NumTerm,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    Term,
    Var,
    VarTerm,
)
from clausio.kb.store import KBStore
from clausio.kb.validate import validate_kb


class ConsistencyIssue(BaseModel):
    """Ranked consistency defect detected in the Knowledge Base."""

    severity: Literal["critical", "high", "medium", "low"]
    category: Literal[
        "contradiction",
        "overlapping_thresholds",
        "unreachable_rule",
        "redundant_rule",
        "cycle",
        "undefined_predicate",
    ]
    rule_ids: list[str] = Field(default_factory=list)
    message: str
    sources: list[Provenance] = Field(default_factory=list)


class ConsistencyReport(BaseModel):
    """Comprehensive ranked consistency audit report for a Knowledge Base."""

    consistent: bool
    issues: list[ConsistencyIssue] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)


def _collect_probe_values(rules: list[Rule]) -> tuple[dict[str, list[float]], set[str]]:
    """Gather numeric boundary probes (-eps, v, +eps) and unary boolean predicates from rules."""
    numeric_probes: dict[str, set[float]] = {}
    unary_preds: set[str] = set()

    for rule in rules:
        var_pred: dict[str, str] = {}
        for lit in rule.body:
            if isinstance(lit, PosLiteral):
                if len(lit.atom.args) == 1:
                    unary_preds.add(lit.atom.predicate)
                elif len(lit.atom.args) >= 2 and isinstance(lit.atom.args[-1], VarTerm):
                    var_pred[lit.atom.args[-1].name] = lit.atom.predicate
        for lit in rule.body:
            if isinstance(lit, CompareLiteral) and isinstance(lit.right, NumTerm):
                vname = getattr(lit.left, "name", None)
                pred = var_pred.get(vname, "") if vname else ""
                if pred:
                    bucket = numeric_probes.setdefault(pred, set())
                    val = lit.right.value
                    bucket.update([max(0.0, val - 1.0), val, val + 1.0])
            elif isinstance(lit, BetweenLiteral):
                vname = getattr(lit.value, "name", None)
                pred = var_pred.get(vname, "") if vname else ""
                if pred:
                    bucket = numeric_probes.setdefault(pred, set())
                    for bound in (lit.low, lit.high):
                        if isinstance(bound, NumTerm):
                            bucket.update(
                                [max(0.0, bound.value - 1.0), bound.value, bound.value + 1.0]
                            )

    return {k: sorted(v) for k, v in numeric_probes.items()}, unary_preds


def _extract_numeric_intervals_per_rule(rule: Rule) -> dict[str, tuple[float, float]]:
    """Extract per-predicate [low, high] numeric bounds implied by a single rule's body."""
    var_pred: dict[str, str] = {}
    for lit in rule.body:
        if (
            isinstance(lit, PosLiteral)
            and len(lit.atom.args) >= 2
            and isinstance(lit.atom.args[-1], VarTerm)
        ):
            var_pred[lit.atom.args[-1].name] = lit.atom.predicate

    bounds: dict[str, tuple[float, float]] = {}
    for lit in rule.body:
        if isinstance(lit, CompareLiteral) and isinstance(lit.right, NumTerm):
            vname = getattr(lit.left, "name", None)
            pred = var_pred.get(vname, "") if vname else ""
            if not pred:
                continue
            lo, hi = bounds.get(pred, (-1e12, 1e12))
            v = lit.right.value
            if lit.op == ">=":
                lo = max(lo, v)
            elif lit.op == ">":
                lo = max(lo, v + 1e-6)
            elif lit.op == "<=":
                hi = min(hi, v)
            elif lit.op == "<":
                hi = min(hi, v - 1e-6)
            elif lit.op == "==":
                lo, hi = max(lo, v), min(hi, v)
            bounds[pred] = (lo, hi)
        elif isinstance(lit, BetweenLiteral):
            vname = getattr(lit.value, "name", None)
            pred = var_pred.get(vname, "") if vname else ""
            if pred and isinstance(lit.low, NumTerm) and isinstance(lit.high, NumTerm):
                lo, hi = bounds.get(pred, (-1e12, 1e12))
                bounds[pred] = (max(lo, lit.low.value), min(hi, lit.high.value))
    return bounds


def check_consistency(kb: KBStore) -> ConsistencyReport:
    """Audit KB for contradictory rules, overlapping thresholds, unreachable/redundant rules, cycles, and undefined predicates."""
    issues: list[ConsistencyIssue] = []
    rules = list(kb.rules.values())
    chainer = BackwardChainer(kb)

    # 1. Static validation warnings/errors (cycles, undefined predicates, missing exception targets)
    val_rep = validate_kb(kb)
    for err in val_rep.errors:
        if err.code == "UNSTRATIFIED_NEGATION":
            issues.append(
                ConsistencyIssue(
                    severity="critical",
                    category="cycle",
                    rule_ids=[err.item_id],
                    message=err.message,
                )
            )
    for warn in val_rep.warnings:
        if warn.code == "RULE_CYCLE":
            issues.append(
                ConsistencyIssue(
                    severity="low",
                    category="cycle",
                    rule_ids=[warn.item_id],
                    message=warn.message,
                )
            )
        elif warn.code == "UNDEFINED_PREDICATE":
            issues.append(
                ConsistencyIssue(
                    severity="medium",
                    category="undefined_predicate",
                    rule_ids=[warn.item_id],
                    message=warn.message,
                    sources=[warn.source] if warn.source else [],
                )
            )

    # 2. Unreachable / impossible threshold rules & exact duplicate/redundant rules
    seen_sigs: dict[tuple[str, str], str] = {}
    for r in rules:
        intervals = _extract_numeric_intervals_per_rule(r)
        for pred, (lo, hi) in intervals.items():
            if lo > hi:
                issues.append(
                    ConsistencyIssue(
                        severity="high",
                        category="unreachable_rule",
                        rule_ids=[r.id],
                        message=f"Rule '{r.id}' has contradictory bounds on '{pred}' ([{lo:g}, {hi:g}])",
                        sources=[r.source],
                    )
                )
        sig = (r.head.model_dump_json(), str([b.model_dump_json() for b in r.body]))
        if sig in seen_sigs:
            issues.append(
                ConsistencyIssue(
                    severity="low",
                    category="redundant_rule",
                    rule_ids=[seen_sigs[sig], r.id],
                    message=f"Rule '{r.id}' duplicates rule '{seen_sigs[sig]}'",
                    sources=[r.source],
                )
            )
        else:
            seen_sigs[sig] = r.id

    # 3. Overlapping thresholds across rules targeting the same head predicate
    rules_by_head: dict[str, list[Rule]] = {}
    for r in rules:
        rules_by_head.setdefault(r.head.predicate, []).append(r)

    for head_pred, grp in rules_by_head.items():
        if len(grp) < 2:
            continue
        for i in range(len(grp)):
            for j in range(i + 1, len(grp)):
                r1, r2 = grp[i], grp[j]
                if r1.exception_of == r2.id or r2.exception_of == r1.id:
                    continue
                b1 = _extract_numeric_intervals_per_rule(r1)
                b2 = _extract_numeric_intervals_per_rule(r2)
                for mpred in set(b1) & set(b2):
                    lo1, hi1 = b1[mpred]
                    lo2, hi2 = b2[mpred]
                    if (
                        max(lo1, lo2) <= min(hi1, hi2)
                        and r1.head.args != r2.head.args
                        and r1.priority == r2.priority
                    ):
                        issues.append(
                            ConsistencyIssue(
                                severity="high",
                                category="overlapping_thresholds",
                                rule_ids=[r1.id, r2.id],
                                message=(
                                    f"Rules '{r1.id}' and '{r2.id}' for '{head_pred}' have overlapping "
                                    f"'{mpred}' intervals at equal priority ({r1.priority})"
                                ),
                                sources=[r1.source, r2.source],
                            )
                        )

    # 4. Systematic boundary-value probing for contradictory conclusions
    numeric_probes, unary_preds = _collect_probe_values(rules)
    probe_subj = Atom("__probe_subj")
    reported_conflicts: set[str] = set()

    for head_pred, grp in rules_by_head.items():
        if len(grp) < 2:
            continue
        # Only probe predicates appearing in rules for this head_pred (plus their transitive subgoals)
        relevant_num_preds: set[str] = set()
        relevant_unary: set[str] = set()
        for r in grp:
            for lit in r.body:
                if isinstance(lit, (PosLiteral, NegLiteral)):
                    p = lit.atom.predicate
                    if p in numeric_probes:
                        relevant_num_preds.add(p)
                    if len(lit.atom.args) == 1:
                        relevant_unary.add(p)

        # Build compact probe scenarios combining boundary values of relevant metrics + unary toggles
        scenarios: list[list[Fact]] = [[]]
        for npred in sorted(relevant_num_preds)[:3]:
            vals = numeric_probes[npred][:5]
            next_scenarios: list[list[Fact]] = []
            for base in scenarios[:12]:
                for v in vals:
                    next_scenarios.append(
                        [
                            *base,
                            Fact(
                                id=f"p_{npred}_{v}",
                                predicate=npred,
                                args=[probe_subj, Num(v)],
                            ),
                        ]
                    )
            scenarios = next_scenarios

        for upred in sorted(relevant_unary)[:3]:
            next_scenarios = []
            for base in scenarios[:16]:
                next_scenarios.append(base)
                next_scenarios.append(
                    [*base, Fact(id=f"p_{upred}", predicate=upred, args=[probe_subj])]
                )
            scenarios = next_scenarios

        # Probe goal head_pred(__probe_subj, X) (or arity-matched vars)
        arity = len(grp[0].head.args)
        goal_args: list[Term]
        if arity >= 2:
            goal_args = [probe_subj, *[Var(f"_V{k}") for k in range(arity - 1)]]
        else:
            goal_args = [probe_subj] if arity == 1 else []
        probe_goal = PredicateAtom(predicate=head_pred, args=goal_args)

        for scen in scenarios[:48]:
            res = chainer.solve(probe_goal, extra_facts=scen)
            if res.answer == "conflict":
                for cmsg in res.conflicts:
                    if cmsg not in reported_conflicts:
                        reported_conflicts.add(cmsg)
                        involved_rules = [p.rule_id for p in res.proofs if p.rule_id]
                        involved_srcs = [p.source for p in res.proofs if p.source is not None]
                        issues.append(
                            ConsistencyIssue(
                                severity="critical",
                                category="contradiction",
                                rule_ids=involved_rules,
                                message=cmsg,
                                sources=involved_srcs,
                            )
                        )

    severity_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}
    issues.sort(key=lambda iss: (severity_rank[iss.severity], iss.category, iss.message))

    return ConsistencyReport(
        consistent=not any(i.severity in {"critical", "high"} for i in issues),
        issues=issues,
        stats={
            "total_issues": len(issues),
            "critical": sum(1 for i in issues if i.severity == "critical"),
            "high": sum(1 for i in issues if i.severity == "high"),
            "medium": sum(1 for i in issues if i.severity == "medium"),
            "low": sum(1 for i in issues if i.severity == "low"),
        },
    )
