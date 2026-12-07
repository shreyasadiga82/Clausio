"""Static analysis validator for Knowledge Base consistency and structural integrity."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from clausio.kb.schema import (
    AggregateLiteral,
    ArithmeticLiteral,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    CompoundTerm,
    Expr,
    ExprBinOp,
    ExprVar,
    Fact,
    NegLiteral,
    PosLiteral,
    Provenance,
    Rule,
    Term,
    VarTerm,
)
from clausio.kb.store import KBStore


class ValidationIssue(BaseModel):
    """Single error or warning found by static KB analysis."""

    severity: Literal["error", "warning"]
    code: str
    item_id: str
    message: str
    source: Provenance | None = None


class ValidationReport(BaseModel):
    """Aggregated static validation report for a Knowledge Base."""

    valid: bool
    errors: list[ValidationIssue] = Field(default_factory=list)
    warnings: list[ValidationIssue] = Field(default_factory=list)
    stats: dict[str, int] = Field(default_factory=dict)


def _vars_in_term(term: Term) -> set[str]:
    if isinstance(term, VarTerm):
        return {term.name}
    if isinstance(term, CompoundTerm):
        out: set[str] = set()
        for arg in term.args:
            out |= _vars_in_term(arg)
        return out
    return set()


def _vars_in_expr(expr: Expr) -> set[str]:
    if isinstance(expr, ExprVar):
        return {expr.name}
    if isinstance(expr, ExprBinOp):
        return _vars_in_expr(expr.left) | _vars_in_expr(expr.right)
    return set()


def _collect_body_binding_and_used_vars(body: Sequence[BodyLiteral]) -> tuple[set[str], set[str]]:
    """Return (bound_vars, unsafe_check_vars) following standard range restriction."""
    bound: set[str] = set()
    need_binding: set[str] = set()

    for lit in body:
        if isinstance(lit, PosLiteral):
            for arg in lit.atom.args:
                bound |= _vars_in_term(arg)
        elif isinstance(lit, ArithmeticLiteral):
            need_binding |= _vars_in_expr(lit.expr)
            bound.add(lit.target.name)
        elif isinstance(lit, AggregateLiteral):
            # Goal positive atoms bind inside aggregate scope; result gets bound
            inner_bound: set[str] = set(bound)
            for g in lit.goal:
                if isinstance(g, PosLiteral):
                    for arg in g.atom.args:
                        inner_bound |= _vars_in_term(arg)
                elif isinstance(g, NegLiteral):
                    for arg in g.atom.args:
                        need_binding |= _vars_in_term(arg) - inner_bound
                elif isinstance(g, CompareLiteral):
                    need_binding |= (_vars_in_term(g.left) | _vars_in_term(g.right)) - inner_bound
            bound |= _vars_in_term(lit.result)
        elif isinstance(lit, NegLiteral):
            for arg in lit.atom.args:
                need_binding |= _vars_in_term(arg)
        elif isinstance(lit, CompareLiteral):
            need_binding |= _vars_in_term(lit.left) | _vars_in_term(lit.right)
        elif isinstance(lit, BetweenLiteral):
            need_binding |= (
                _vars_in_term(lit.value) | _vars_in_term(lit.low) | _vars_in_term(lit.high)
            )
    return bound, need_binding


def _detect_rule_cycles(rules: Sequence[Rule]) -> tuple[list[list[str]], list[list[str]]]:
    """Detect positive dependency cycles and unstratified negative cycles across predicates."""
    adj: dict[str, list[tuple[str, bool]]] = {}
    for rule in rules:
        h_pred = rule.head.predicate
        edges = adj.setdefault(h_pred, [])
        for lit in rule.body:
            if isinstance(lit, PosLiteral):
                edges.append((lit.atom.predicate, False))
            elif isinstance(lit, NegLiteral):
                edges.append((lit.atom.predicate, True))
            elif isinstance(lit, AggregateLiteral):
                for g in lit.goal:
                    if isinstance(g, PosLiteral):
                        edges.append((g.atom.predicate, False))
                    elif isinstance(g, NegLiteral):
                        edges.append((g.atom.predicate, True))

    pos_cycles: list[list[str]] = []
    neg_cycles: list[list[str]] = []

    state: dict[str, int] = {}  # 0=unvisited, 1=visiting, 2=done
    path: list[str] = []
    neg_stack: list[bool] = []

    def dfs(node: str) -> None:
        state[node] = 1
        path.append(node)
        for nxt, is_neg in adj.get(node, []):
            neg_stack.append(is_neg)
            st = state.get(nxt, 0)
            if st == 1:
                idx = path.index(nxt)
                cyc = path[idx:] + [nxt]
                has_neg = any(neg_stack[idx:])
                if has_neg:
                    neg_cycles.append(cyc)
                else:
                    pos_cycles.append(cyc)
            elif st == 0:
                dfs(nxt)
            neg_stack.pop()
        path.pop()
        state[node] = 2

    for pred in list(adj.keys()):
        if state.get(pred, 0) == 0:
            dfs(pred)

    return pos_cycles, neg_cycles


def validate_kb(
    store: KBStore,
    known_predicates: dict[str, int] | None = None,
    raw_facts: Sequence[Fact] | None = None,
    raw_rules: Sequence[Rule] | None = None,
) -> ValidationReport:
    """Run static validation over a KBStore (or raw unindexed items for duplicate ID detection)."""
    errors: list[ValidationIssue] = []
    warnings: list[ValidationIssue] = []

    facts = list(raw_facts) if raw_facts is not None else list(store.facts.values())
    rules = list(raw_rules) if raw_rules is not None else list(store.rules.values())

    # 1. Duplicate ID checks
    seen_fact_ids: set[str] = set()
    for f in facts:
        if f.id in seen_fact_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_FACT_ID",
                    item_id=f.id,
                    message=f"Duplicate fact ID '{f.id}'",
                    source=f.source,
                )
            )
        seen_fact_ids.add(f.id)

    seen_rule_ids: set[str] = set()
    for r in rules:
        if r.id in seen_rule_ids:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="DUPLICATE_RULE_ID",
                    item_id=r.id,
                    message=f"Duplicate rule ID '{r.id}'",
                    source=r.source,
                )
            )
        seen_rule_ids.add(r.id)

    # 2. Predicate arity consistency & known predicate check
    observed_arities: dict[str, set[int]] = {}
    defined_or_fact_preds: set[str] = set()

    def record_pred(pred: str, arity: int, item_id: str, source: Provenance | None) -> None:
        observed_arities.setdefault(pred, set()).add(arity)
        if known_predicates is not None and pred not in known_predicates:
            warnings.append(
                ValidationIssue(
                    severity="warning",
                    code="UNKNOWN_PREDICATE",
                    item_id=item_id,
                    message=f"Predicate '{pred}/{arity}' is not declared in ontology predicate registry",
                    source=source,
                )
            )
        elif known_predicates is not None and known_predicates[pred] != arity:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="ARITY_MISMATCH",
                    item_id=item_id,
                    message=f"Predicate '{pred}' has arity {arity}, expected {known_predicates[pred]}",
                    source=source,
                )
            )

    for f in facts:
        defined_or_fact_preds.add(f.predicate)
        record_pred(f.predicate, len(f.args), f.id, f.source)

    for r in rules:
        defined_or_fact_preds.add(r.head.predicate)
        record_pred(r.head.predicate, len(r.head.args), r.id, r.source)
        for lit in r.body:
            if isinstance(lit, (PosLiteral, NegLiteral)):
                record_pred(lit.atom.predicate, len(lit.atom.args), r.id, r.source)
            elif isinstance(lit, AggregateLiteral):
                for g in lit.goal:
                    if isinstance(g, (PosLiteral, NegLiteral)):
                        record_pred(g.atom.predicate, len(g.atom.args), r.id, r.source)

    for pred, arities in observed_arities.items():
        if len(arities) > 1:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="ARITY_MISMATCH",
                    item_id=pred,
                    message=f"Predicate '{pred}' appears with inconsistent arities: {sorted(arities)}",
                )
            )

    # 3. Rule-level checks: unsafe variables, exception_of validity, undefined body predicates
    rule_map = {r.id: r for r in rules}
    for r in rules:
        head_vars: set[str] = set()
        for arg in r.head.args:
            head_vars |= _vars_in_term(arg)
        bound_vars, need_binding = _collect_body_binding_and_used_vars(r.body)
        unsafe = (head_vars | need_binding) - bound_vars
        # Ignore anonymous wildcard '_'
        unsafe.discard("_")
        if unsafe:
            errors.append(
                ValidationIssue(
                    severity="error",
                    code="UNSAFE_VARIABLE",
                    item_id=r.id,
                    message=f"Rule '{r.id}' has unbound/unsafe variable(s): {', '.join(sorted(unsafe))}",
                    source=r.source,
                )
            )

        if r.exception_of is not None:
            target = rule_map.get(r.exception_of)
            if target is None:
                errors.append(
                    ValidationIssue(
                        severity="error",
                        code="MISSING_EXCEPTION_TARGET",
                        item_id=r.id,
                        message=f"Rule '{r.id}' declares exception_of='{r.exception_of}', which does not exist",
                        source=r.source,
                    )
                )
            elif r.priority <= target.priority:
                warnings.append(
                    ValidationIssue(
                        severity="warning",
                        code="LOW_EXCEPTION_PRIORITY",
                        item_id=r.id,
                        message=f"Exception rule '{r.id}' (priority={r.priority}) does not outrank target '{target.id}' (priority={target.priority})",
                        source=r.source,
                    )
                )

        for lit in r.body:
            if isinstance(lit, (PosLiteral, NegLiteral)):
                pred = lit.atom.predicate
                if pred not in defined_or_fact_preds and (
                    known_predicates is None or pred not in known_predicates
                ):
                    warnings.append(
                        ValidationIssue(
                            severity="warning",
                            code="UNDEFINED_PREDICATE",
                            item_id=r.id,
                            message=f"Body predicate '{pred}' in rule '{r.id}' has no facts or defining rules",
                            source=r.source,
                        )
                    )

    # 4. Exception graph cycles
    for r in rules:
        visited: set[str] = set()
        cur: Rule | None = r
        while cur is not None and cur.exception_of is not None:
            if cur.id in visited:
                errors.append(
                    ValidationIssue(
                        severity="error",
                        code="EXCEPTION_CYCLE",
                        item_id=r.id,
                        message=f"Cycle detected in exception_of chain involving '{cur.id}'",
                        source=r.source,
                    )
                )
                break
            visited.add(cur.id)
            cur = rule_map.get(cur.exception_of)

    # 5. Predicate dependency cycles (stratification check)
    pos_cycles, neg_cycles = _detect_rule_cycles(rules)
    for cyc in neg_cycles:
        errors.append(
            ValidationIssue(
                severity="error",
                code="UNSTRATIFIED_NEGATION",
                item_id=cyc[0],
                message=f"Unstratified negative cycle detected: {' -> '.join(cyc)}",
            )
        )
    for cyc in pos_cycles:
        warnings.append(
            ValidationIssue(
                severity="warning",
                code="RULE_CYCLE",
                item_id=cyc[0],
                message=f"Recursive predicate cycle detected: {' -> '.join(cyc)}",
            )
        )

    return ValidationReport(
        valid=len(errors) == 0,
        errors=errors,
        warnings=warnings,
        stats={
            "facts": len(facts),
            "rules": len(rules),
            "errors": len(errors),
            "warnings": len(warnings),
        },
    )
