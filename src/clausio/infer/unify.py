"""Unification, substitution application, occurs check, and variable renaming."""

from __future__ import annotations

from clausio.infer.terms import (
    RTAtom,
    RTCompound,
    RTNum,
    RTPredicateAtom,
    RTStr,
    RTTerm,
    RTVar,
    to_rt_atom,
)
from clausio.kb.ontology import are_compatible_units, convert_unit
from clausio.kb.schema import (
    AggregateLiteral,
    ArithmeticLiteral,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    Expr,
    ExprBinOp,
    ExprNum,
    ExprVar,
    NegLiteral,
    PosLiteral,
    Rule,
)

Subst = dict[str, RTTerm]


def walk(term: RTTerm, subst: Subst) -> RTTerm:
    """Follow variable bindings in subst until a non-variable or unbound variable is reached."""
    cur = term
    visited: set[str] = set()
    while isinstance(cur, RTVar) and cur.name in subst and cur.name not in visited:
        visited.add(cur.name)
        cur = subst[cur.name]
    return cur


def apply_subst(term: RTTerm, subst: Subst) -> RTTerm:
    """Deeply apply substitution bindings to a term."""
    cur = walk(term, subst)
    if isinstance(cur, RTCompound):
        return RTCompound(cur.functor, tuple(apply_subst(a, subst) for a in cur.args))
    return cur


def apply_subst_atom(atom: RTPredicateAtom, subst: Subst) -> RTPredicateAtom:
    """Deeply apply substitution bindings to all arguments of a predicate atom."""
    return RTPredicateAtom(atom.predicate, tuple(apply_subst(a, subst) for a in atom.args))


def occurs_in(var_name: str, term: RTTerm, subst: Subst) -> bool:
    """Return True if var_name occurs inside term under subst (occurs-check)."""
    t = walk(term, subst)
    if isinstance(t, RTVar):
        return t.name == var_name
    if isinstance(t, RTCompound):
        return any(occurs_in(var_name, arg, subst) for arg in t.args)
    return False


def _nums_unify(a: RTNum, b: RTNum) -> bool:
    if a.unit is None or b.unit is None or a.unit == b.unit:
        return abs(a.value - b.value) <= 1e-9
    if are_compatible_units(a.unit, b.unit):
        converted = convert_unit(a.value, a.unit, b.unit)
        return abs(converted - b.value) <= 1e-9
    return False


def unify(
    t1: RTTerm,
    t2: RTTerm,
    subst: Subst | None = None,
    *,
    occurs_check: bool = True,
) -> Subst | None:
    """Unify two terms under an initial substitution, returning an extended Subst or None."""
    env: Subst = dict(subst) if subst is not None else {}
    stack: list[tuple[RTTerm, RTTerm]] = [(t1, t2)]

    while stack:
        left, right = stack.pop()
        l_walk = walk(left, env)
        r_walk = walk(right, env)

        if l_walk == r_walk:
            continue

        if isinstance(l_walk, RTVar):
            if l_walk.name == "_":
                continue
            if occurs_check and occurs_in(l_walk.name, r_walk, env):
                return None
            env[l_walk.name] = r_walk
            continue

        if isinstance(r_walk, RTVar):
            if r_walk.name == "_":
                continue
            if occurs_check and occurs_in(r_walk.name, l_walk, env):
                return None
            env[r_walk.name] = l_walk
            continue

        if isinstance(l_walk, RTNum) and isinstance(r_walk, RTNum):
            if not _nums_unify(l_walk, r_walk):
                return None
            continue

        if (
            isinstance(l_walk, RTCompound)
            and isinstance(r_walk, RTCompound)
            and l_walk.functor == r_walk.functor
            and len(l_walk.args) == len(r_walk.args)
        ):
            for a1, a2 in zip(l_walk.args, r_walk.args, strict=True):
                stack.append((a1, a2))
            continue

        # Atom/Str equality fallback only if identical types (already checked by == above)
        return None

    return env


def unify_atoms(
    a1: RTPredicateAtom,
    a2: RTPredicateAtom,
    subst: Subst | None = None,
    *,
    occurs_check: bool = True,
) -> Subst | None:
    """Unify two predicate atoms if predicate names and arities match."""
    if a1.predicate != a2.predicate or len(a1.args) != len(a2.args):
        return None
    env: Subst = dict(subst) if subst is not None else {}
    for arg1, arg2 in zip(a1.args, a2.args, strict=True):
        res = unify(arg1, arg2, env, occurs_check=occurs_check)
        if res is None:
            return None
        env = res
    return env


def _rename_rt_term(term: RTTerm, suffix: str) -> RTTerm:
    if isinstance(term, RTVar):
        if term.name == "_":
            return term
        return RTVar(f"{term.name}_{suffix}")
    if isinstance(term, RTCompound):
        return RTCompound(term.functor, tuple(_rename_rt_term(a, suffix) for a in term.args))
    return term


def _rename_expr(expr: Expr, suffix: str) -> Expr:
    if isinstance(expr, ExprVar):
        return ExprVar(name=f"{expr.name}_{suffix}")
    if isinstance(expr, ExprNum):
        return expr
    return ExprBinOp(
        op=expr.op,
        left=_rename_expr(expr.left, suffix),
        right=_rename_expr(expr.right, suffix),
    )


def _rename_rt_atom(atom: RTPredicateAtom, suffix: str) -> RTPredicateAtom:
    return RTPredicateAtom(atom.predicate, tuple(_rename_rt_term(a, suffix) for a in atom.args))


def rename_rule(rule: Rule, counter: int) -> tuple[RTPredicateAtom, list[BodyLiteral]]:
    """Standardize apart rule variables using a unique counter suffix (returns runtime head + renamed body)."""
    suffix = str(counter)
    rt_head = _rename_rt_atom(to_rt_atom(rule.head), suffix)

    from clausio.infer.terms import to_kb_term, to_rt_term
    from clausio.kb.schema import PredicateAtom

    def _r_atom_kb(a: PredicateAtom) -> PredicateAtom:
        rt = _rename_rt_atom(to_rt_atom(a), suffix)
        return PredicateAtom(predicate=rt.predicate, args=[to_kb_term(x) for x in rt.args])

    renamed_body: list[BodyLiteral] = []
    for lit in rule.body:
        if isinstance(lit, PosLiteral):
            renamed_body.append(PosLiteral(atom=_r_atom_kb(lit.atom)))
        elif isinstance(lit, NegLiteral):
            renamed_body.append(NegLiteral(atom=_r_atom_kb(lit.atom)))
        elif isinstance(lit, CompareLiteral):
            renamed_body.append(
                CompareLiteral(
                    op=lit.op,
                    left=to_kb_term(_rename_rt_term(to_rt_term(lit.left), suffix)),
                    right=to_kb_term(_rename_rt_term(to_rt_term(lit.right), suffix)),
                )
            )
        elif isinstance(lit, ArithmeticLiteral):
            renamed_body.append(
                ArithmeticLiteral(
                    target=lit.target.model_copy(update={"name": f"{lit.target.name}_{suffix}"}),
                    expr=_rename_expr(lit.expr, suffix),
                )
            )
        elif isinstance(lit, BetweenLiteral):
            renamed_body.append(
                BetweenLiteral(
                    value=to_kb_term(_rename_rt_term(to_rt_term(lit.value), suffix)),
                    low=to_kb_term(_rename_rt_term(to_rt_term(lit.low), suffix)),
                    high=to_kb_term(_rename_rt_term(to_rt_term(lit.high), suffix)),
                )
            )
        elif isinstance(lit, AggregateLiteral):
            new_goals: list[PosLiteral | NegLiteral | CompareLiteral] = []
            for g in lit.goal:
                if isinstance(g, PosLiteral):
                    new_goals.append(PosLiteral(atom=_r_atom_kb(g.atom)))
                elif isinstance(g, NegLiteral):
                    new_goals.append(NegLiteral(atom=_r_atom_kb(g.atom)))
                else:
                    new_goals.append(
                        CompareLiteral(
                            op=g.op,
                            left=to_kb_term(_rename_rt_term(to_rt_term(g.left), suffix)),
                            right=to_kb_term(_rename_rt_term(to_rt_term(g.right), suffix)),
                        )
                    )
            renamed_body.append(
                AggregateLiteral(
                    func=lit.func,
                    template=to_kb_term(_rename_rt_term(to_rt_term(lit.template), suffix)),
                    goal=new_goals,
                    result=to_kb_term(_rename_rt_term(to_rt_term(lit.result), suffix)),
                )
            )
    return rt_head, renamed_body


def is_ground(term: RTTerm) -> bool:
    """Return True if term contains no variables."""
    if isinstance(term, RTVar):
        return False
    if isinstance(term, RTCompound):
        return all(is_ground(a) for a in term.args)
    return True


def is_ground_atom(atom: RTPredicateAtom) -> bool:
    """Return True if all arguments of atom are ground."""
    return all(is_ground(a) for a in atom.args)


def collect_vars(term: RTTerm) -> set[str]:
    """Collect variable names present in a term."""
    if isinstance(term, RTVar):
        return {term.name}
    if isinstance(term, RTCompound):
        out: set[str] = set()
        for a in term.args:
            out |= collect_vars(a)
        return out
    return set()


def atom_vars(atom: RTPredicateAtom) -> set[str]:
    """Collect variable names in an atom."""
    out: set[str] = set()
    for a in atom.args:
        out |= collect_vars(a)
    return out


# Re-export RTAtom and RTStr for callers
__all__ = [
    "RTAtom",
    "RTCompound",
    "RTNum",
    "RTPredicateAtom",
    "RTStr",
    "RTTerm",
    "RTVar",
    "Subst",
    "apply_subst",
    "apply_subst_atom",
    "atom_vars",
    "collect_vars",
    "is_ground",
    "is_ground_atom",
    "occurs_in",
    "rename_rule",
    "unify",
    "unify_atoms",
    "walk",
]
