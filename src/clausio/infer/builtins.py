"""Inference builtins: comparisons, arithmetic, aggregates, membership, dates, and durations."""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import date, timedelta

from clausio.infer.terms import (
    RTAtom,
    RTCompound,
    RTNum,
    RTStr,
    RTTerm,
    RTVar,
    to_rt_term,
)
from clausio.infer.unify import Subst, apply_subst, walk
from clausio.kb.ontology import UnitConversionError, are_compatible_units, convert_unit
from clausio.kb.schema import (
    AggregateFunc,
    CompareOp,
    Expr,
    ExprBinOp,
    ExprNum,
    ExprVar,
)


def _extract_numeric_pair(left: RTTerm, right: RTTerm) -> tuple[float, float] | None:
    """Convert two terms to comparable floats, applying unit conversion if compatible."""
    if not (isinstance(left, RTNum) and isinstance(right, RTNum)):
        return None
    if left.unit is None or right.unit is None or left.unit == right.unit:
        return left.value, right.value
    if are_compatible_units(left.unit, right.unit):
        try:
            converted = convert_unit(left.value, left.unit, right.unit)
            return converted, right.value
        except UnitConversionError:
            return None
    return None


def eval_compare(op: CompareOp, left_t: RTTerm, right_t: RTTerm, subst: Subst) -> bool:
    """Evaluate a comparison literal (<, <=, >, >=, ==, !=) under subst."""
    l_val = apply_subst(left_t, subst)
    r_val = apply_subst(right_t, subst)
    if isinstance(l_val, RTVar) or isinstance(r_val, RTVar):
        return False

    num_pair = _extract_numeric_pair(l_val, r_val)
    if num_pair is not None:
        lv, rv = num_pair
        if op == "<":
            return lv < rv - 1e-12
        if op == "<=":
            return lv <= rv + 1e-12
        if op == ">":
            return lv > rv + 1e-12
        if op == ">=":
            return lv >= rv - 1e-12
        if op == "==":
            return abs(lv - rv) <= 1e-9
        return abs(lv - rv) > 1e-9

    # Equality/inequality on non-numeric ground terms (atoms, strings, compounds)
    if op == "==":
        return l_val == r_val
    if op == "!=":
        return l_val != r_val

    # Lexicographical comparison for strings/atoms if requested
    if isinstance(l_val, (RTAtom, RTStr)) and isinstance(r_val, (RTAtom, RTStr)):
        ls, rs = l_val.value, r_val.value
        if op == "<":
            return ls < rs
        if op == "<=":
            return ls <= rs
        if op == ">":
            return ls > rs
        if op == ">=":
            return ls >= rs
    return False


def eval_between(val_t: RTTerm, low_t: RTTerm, high_t: RTTerm, subst: Subst) -> bool:
    """Evaluate inclusive range check low <= value <= high with unit conversion."""
    return eval_compare(">=", val_t, low_t, subst) and eval_compare("<=", val_t, high_t, subst)


def eval_expr(expr: Expr, subst: Subst) -> float | None:
    """Evaluate an arithmetic expression (+, -, *, /) under subst."""
    if isinstance(expr, ExprNum):
        return expr.value
    if isinstance(expr, ExprVar):
        bound = walk(RTVar(expr.name), subst)
        if isinstance(bound, RTNum):
            return bound.value
        return None
    assert isinstance(expr, ExprBinOp)
    lv = eval_expr(expr.left, subst)
    rv = eval_expr(expr.right, subst)
    if lv is None or rv is None:
        return None
    if expr.op == "+":
        return lv + rv
    if expr.op == "-":
        return lv - rv
    if expr.op == "*":
        return lv * rv
    if abs(rv) <= 1e-12:
        return None
    return lv / rv


def eval_aggregate(
    func: AggregateFunc,
    template_term: RTTerm,
    goal_solutions: Iterable[Subst],
) -> RTNum | None:
    """Compute an aggregate (count, sum, min, max, avg) over a sub-goal's solutions."""
    values: list[RTTerm] = []
    for sol in goal_solutions:
        values.append(apply_subst(template_term, sol))

    if func == "count":
        return RTNum(float(len(values)))

    nums = [v.value for v in values if isinstance(v, RTNum)]
    if not nums:
        return None
    if func == "sum":
        return RTNum(sum(nums))
    if func == "min":
        return RTNum(min(nums))
    if func == "max":
        return RTNum(max(nums))
    return RTNum(sum(nums) / len(nums))


def eval_builtin_predicate(predicate: str, args: Sequence[RTTerm], subst: Subst) -> Subst | None:
    """Evaluate deterministic built-in predicates (member, str_eq, date/time arithmetic)."""
    resolved = [apply_subst(a, subst) for a in args]

    if predicate == "str_eq" and len(resolved) == 2:
        a, b = resolved
        if isinstance(a, (RTAtom, RTStr)) and isinstance(b, (RTAtom, RTStr)):
            return subst if a.value == b.value else None
        return None

    if predicate == "member" and len(resolved) == 2:
        item, container = resolved
        if isinstance(container, RTCompound) and container.functor == "list":
            if item in container.args:
                return subst
            return None
        return None

    if predicate == "date_diff_days" and len(resolved) == 3:
        d1_t, d2_t, out_t = resolved
        if isinstance(d1_t, (RTAtom, RTStr)) and isinstance(d2_t, (RTAtom, RTStr)):
            try:
                d1 = date.fromisoformat(d1_t.value)
                d2 = date.fromisoformat(d2_t.value)
                diff = float((d2 - d1).days)
                if isinstance(out_t, RTVar):
                    return {**subst, out_t.name: RTNum(diff, "days")}
                if isinstance(out_t, RTNum) and abs(out_t.value - diff) <= 1e-9:
                    return subst
            except ValueError:
                return None
        return None

    if predicate == "add_days" and len(resolved) == 3:
        d_t, n_t, out_t = resolved
        if isinstance(d_t, (RTAtom, RTStr)) and isinstance(n_t, RTNum):
            try:
                d = date.fromisoformat(d_t.value)
                res_str = (d + timedelta(days=int(round(n_t.value)))).isoformat()
                if isinstance(out_t, RTVar):
                    return {**subst, out_t.name: RTStr(res_str)}
                if isinstance(out_t, (RTAtom, RTStr)) and out_t.value == res_str:
                    return subst
            except ValueError:
                return None
        return None

    if predicate == "time_to_minutes" and len(resolved) == 2:
        t_t, out_t = resolved
        if isinstance(t_t, (RTAtom, RTStr)):
            mins = _parse_hhmm(t_t.value)
            if mins is None:
                return None
            if isinstance(out_t, RTVar):
                return {**subst, out_t.name: RTNum(float(mins), "minutes")}
            if isinstance(out_t, RTNum) and abs(out_t.value - mins) <= 1e-9:
                return subst
        return None

    if predicate == "within_duration" and len(resolved) == 3:
        actual_t, limit_t, unit_t = resolved
        if (
            isinstance(actual_t, RTNum)
            and isinstance(limit_t, RTNum)
            and isinstance(unit_t, (RTAtom, RTStr))
        ):
            try:
                a_conv = (
                    convert_unit(actual_t.value, actual_t.unit, unit_t.value)
                    if actual_t.unit
                    else actual_t.value
                )
                l_conv = (
                    convert_unit(limit_t.value, limit_t.unit, unit_t.value)
                    if limit_t.unit
                    else limit_t.value
                )
                return subst if a_conv <= l_conv + 1e-9 else None
            except UnitConversionError:
                return None
        return None

    return None


BUILTIN_PREDICATES: set[str] = {
    "str_eq",
    "member",
    "date_diff_days",
    "add_days",
    "time_to_minutes",
    "within_duration",
}


def _parse_hhmm(raw: str) -> int | None:
    cleaned = raw.lower().replace("hours", "").strip()
    if ":" not in cleaned:
        return None
    parts = cleaned.split(":", 1)
    if parts[0].isdigit() and parts[1].isdigit():
        return int(parts[0]) * 60 + int(parts[1])
    return None


__all__ = [
    "BUILTIN_PREDICATES",
    "eval_aggregate",
    "eval_between",
    "eval_builtin_predicate",
    "eval_compare",
    "eval_expr",
    "to_rt_term",
]
