"""Core Knowledge Representation data models (Section 1.5b)."""

from __future__ import annotations

from typing import Annotated, Literal

from pydantic import BaseModel, Field


class Provenance(BaseModel):
    """Source location metadata attached to every fact, rule, and answer."""

    doc_id: str = ""
    page: int = 1
    clause_id: str = ""
    span_text: str = ""


class Concept(BaseModel):
    """Ontology concept node with is-a inheritance, synonyms, and optional unit."""

    id: str
    label: str
    synonyms: list[str] = Field(default_factory=list)
    parents: list[str] = Field(default_factory=list)
    unit: str | None = None
    value_type: Literal[
        "entity",
        "numeric",
        "boolean",
        "string",
        "enum",
        "duration",
        "currency",
    ] = "entity"
    predicate: str | None = None
    askable: bool = False
    description: str = ""


class AtomTerm(BaseModel):
    """Symbolic constant atom term (e.g. yes, no, minor, cs_dept)."""

    term_type: Literal["atom"] = "atom"
    value: str


class VarTerm(BaseModel):
    """Logical variable term (uppercase identifier, e.g. S, A, _)."""

    term_type: Literal["var"] = "var"
    name: str


class NumTerm(BaseModel):
    """Numeric term with optional unit (e.g. 75%, 1000 INR)."""

    term_type: Literal["num"] = "num"
    value: float
    unit: str | None = None


class StrTerm(BaseModel):
    """Quoted string literal term."""

    term_type: Literal["str"] = "str"
    value: str


class CompoundTerm(BaseModel):
    """Compound structured term functor(arg1, ..., argN)."""

    term_type: Literal["compound"] = "compound"
    functor: str
    args: list[Term] = Field(default_factory=list)


Term = Annotated[
    AtomTerm | VarTerm | NumTerm | StrTerm | CompoundTerm,
    Field(discriminator="term_type"),
]

CompoundTerm.model_rebuild()


def Atom(value: str) -> AtomTerm:
    """Construct an AtomTerm."""
    return AtomTerm(value=value)


def Var(name: str) -> VarTerm:
    """Construct a VarTerm."""
    return VarTerm(name=name)


def Num(value: float | int, unit: str | None = None) -> NumTerm:
    """Construct a NumTerm."""
    return NumTerm(value=float(value), unit=unit)


def Str(value: str) -> StrTerm:
    """Construct a StrTerm."""
    return StrTerm(value=value)


def Compound(functor: str, args: list[Term]) -> CompoundTerm:
    """Construct a CompoundTerm."""
    return CompoundTerm(functor=functor, args=args)


class PredicateAtom(BaseModel):
    """Logical predicate application p(t1, ..., tk)."""

    predicate: str
    args: list[Term] = Field(default_factory=list)


class ExprVar(BaseModel):
    """Variable node inside an arithmetic expression."""

    expr_type: Literal["var"] = "var"
    name: str


class ExprNum(BaseModel):
    """Numeric constant node inside an arithmetic expression."""

    expr_type: Literal["num"] = "num"
    value: float


class ExprBinOp(BaseModel):
    """Binary arithmetic expression (+, -, *, /)."""

    expr_type: Literal["binop"] = "binop"
    op: Literal["+", "-", "*", "/"]
    left: Expr
    right: Expr


Expr = Annotated[
    ExprVar | ExprNum | ExprBinOp,
    Field(discriminator="expr_type"),
]
ExprBinOp.model_rebuild()


CompareOp = Literal["<", "<=", ">", ">=", "==", "!="]
AggregateFunc = Literal["count", "sum", "min", "max", "avg"]


class PosLiteral(BaseModel):
    """Positive predicate atom literal in a rule body."""

    lit_type: Literal["pos"] = "pos"
    atom: PredicateAtom


class NegLiteral(BaseModel):
    """Negation-as-failure literal (NOT atom) in a rule body."""

    lit_type: Literal["neg"] = "neg"
    atom: PredicateAtom


class CompareLiteral(BaseModel):
    """Comparison literal (left op right)."""

    lit_type: Literal["compare"] = "compare"
    op: CompareOp
    left: Term
    right: Term


class ArithmeticLiteral(BaseModel):
    """Arithmetic evaluation literal (target is expr)."""

    lit_type: Literal["arith"] = "arith"
    target: VarTerm
    expr: Expr


class AggregateLiteral(BaseModel):
    """Aggregate literal (count, sum, min, max, avg) over a sub-goal list."""

    lit_type: Literal["agg"] = "agg"
    func: AggregateFunc
    template: Term
    goal: list[PosLiteral | NegLiteral | CompareLiteral]
    result: Term


class BetweenLiteral(BaseModel):
    """Range check literal (low <= value <= high)."""

    lit_type: Literal["between"] = "between"
    value: Term
    low: Term
    high: Term


BodyLiteral = Annotated[
    PosLiteral
    | NegLiteral
    | CompareLiteral
    | ArithmeticLiteral
    | AggregateLiteral
    | BetweenLiteral,
    Field(discriminator="lit_type"),
]


class Fact(BaseModel):
    """Ground or partially ground KB fact with truth value, confidence, and provenance."""

    id: str
    predicate: str
    args: list[Term] = Field(default_factory=list)
    truth: Literal["true", "false", "unknown"] = "true"
    source: Provenance = Field(default_factory=Provenance)
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    askable: bool = False
    origin: Literal["extracted", "manual", "user", "inferred"] = "extracted"


class Rule(BaseModel):
    """Strict or defeasible Horn-like rule with priority and optional exception link."""

    id: str
    head: PredicateAtom
    body: list[BodyLiteral] = Field(default_factory=list)
    priority: int = 1
    exception_of: str | None = None
    source: Provenance = Field(default_factory=Provenance)
    kind: Literal["strict", "defeasible"] = "defeasible"
    origin: Literal["extracted", "manual"] = "extracted"
