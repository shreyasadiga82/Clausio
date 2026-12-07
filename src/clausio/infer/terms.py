"""Lightweight runtime logical term representations and KB schema converters."""

from __future__ import annotations

from dataclasses import dataclass

from clausio.kb.schema import (
    Atom,
    AtomTerm,
    Compound,
    Num,
    NumTerm,
    PredicateAtom,
    Str,
    StrTerm,
    Term,
    Var,
    VarTerm,
)


@dataclass(frozen=True, slots=True)
class RTAtom:
    """Immutable runtime constant atom."""

    value: str


@dataclass(frozen=True, slots=True)
class RTVar:
    """Immutable runtime logical variable."""

    name: str


@dataclass(frozen=True, slots=True)
class RTNum:
    """Immutable runtime numeric term with optional unit."""

    value: float
    unit: str | None = None

    def __post_init__(self) -> None:
        object.__setattr__(self, "value", float(self.value))


@dataclass(frozen=True, slots=True)
class RTStr:
    """Immutable runtime string term."""

    value: str


@dataclass(frozen=True, slots=True)
class RTCompound:
    """Immutable runtime compound term functor(args...)."""

    functor: str
    args: tuple[RTTerm, ...]


RTTerm = RTAtom | RTVar | RTNum | RTStr | RTCompound


@dataclass(frozen=True, slots=True)
class RTPredicateAtom:
    """Immutable runtime predicate application."""

    predicate: str
    args: tuple[RTTerm, ...]

    def key_arg0(self) -> RTTerm | None:
        """Return first argument if present."""
        return self.args[0] if self.args else None


def to_rt_term(term: Term) -> RTTerm:
    """Convert a Pydantic KB Term into a lightweight runtime RTTerm."""
    if isinstance(term, AtomTerm):
        return RTAtom(term.value)
    if isinstance(term, VarTerm):
        return RTVar(term.name)
    if isinstance(term, NumTerm):
        return RTNum(term.value, term.unit)
    if isinstance(term, StrTerm):
        return RTStr(term.value)
    return RTCompound(term.functor, tuple(to_rt_term(a) for a in term.args))


def to_kb_term(term: RTTerm) -> Term:
    """Convert a runtime RTTerm back into a Pydantic KB Term."""
    if isinstance(term, RTAtom):
        return Atom(term.value)
    if isinstance(term, RTVar):
        return Var(term.name)
    if isinstance(term, RTNum):
        return Num(term.value, term.unit)
    if isinstance(term, RTStr):
        return Str(term.value)
    return Compound(term.functor, [to_kb_term(a) for a in term.args])


def to_rt_atom(atom: PredicateAtom) -> RTPredicateAtom:
    """Convert a Pydantic PredicateAtom to RTPredicateAtom."""
    return RTPredicateAtom(atom.predicate, tuple(to_rt_term(a) for a in atom.args))


def to_kb_atom(atom: RTPredicateAtom) -> PredicateAtom:
    """Convert an RTPredicateAtom back to PredicateAtom."""
    return PredicateAtom(predicate=atom.predicate, args=[to_kb_term(a) for a in atom.args])


def format_rt_term(term: RTTerm) -> str:
    """Format an RTTerm cleanly for proof rendering and trace logs."""
    if isinstance(term, RTAtom):
        return term.value
    if isinstance(term, RTVar):
        return term.name
    if isinstance(term, RTNum):
        num_s = str(int(term.value)) if term.value.is_integer() else f"{term.value:g}"
        if term.unit == "%":
            return f"{num_s}%"
        if term.unit:
            return f"{num_s} {term.unit}"
        return num_s
    if isinstance(term, RTStr):
        return f'"{term.value}"'
    return f"{term.functor}({', '.join(format_rt_term(a) for a in term.args)})"


def format_rt_atom(atom: RTPredicateAtom) -> str:
    """Format an RTPredicateAtom as pred(arg1, ...)."""
    if not atom.args:
        return atom.predicate
    return f"{atom.predicate}({', '.join(format_rt_term(a) for a in atom.args)})"
