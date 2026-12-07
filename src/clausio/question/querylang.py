"""Typed query console language parser and formatter."""

from __future__ import annotations

import re
from typing import Literal

from pydantic import BaseModel, Field

from clausio.kb.dsl import _Parser, format_atom, tokenize
from clausio.kb.schema import Fact, PredicateAtom

QueryMode = Literal[
    "ask",
    "why",
    "why_not",
    "what_if",
    "requirement",
    "abduce",
    "comparison",
    "aggregation",
    "definition",
    "list_all",
]


class ParsedConsoleQuery(BaseModel):
    """Parsed structured query from the power-user query language."""

    mode: QueryMode = "ask"
    goal: PredicateAtom
    facts: list[Fact] = Field(default_factory=list)
    target_predicate: str | None = None


_PREFIX_RE = re.compile(
    r"^\s*(?:(WHY_NOT|WHY|WHAT_IF|ABDUCE)\s+|REQUIRE\(\s*([a-z][a-z0-9_]*)\s*\)\s+)?\?-\s*(.+?)\s*\.?\s*$",
    re.DOTALL,
)


def parse_console_query(text: str) -> ParsedConsoleQuery:
    """Parse a typed console query such as `?- exam_eligible(me, X) WITH attendance(me, 72).`."""
    m = _PREFIX_RE.match(text)
    if not m:
        raise ValueError(
            "Invalid query syntax. Expected `?- pred(arg1, ...)` with optional `WITH f1(...), f2(...)`."
        )
    prefix = m.group(1)
    req_target = m.group(2)
    body = m.group(3).strip()

    mode: QueryMode = "ask"
    if req_target:
        mode = "requirement"
    elif prefix == "WHY":
        mode = "why"
    elif prefix == "WHY_NOT":
        mode = "why_not"
    elif prefix == "WHAT_IF":
        mode = "what_if"
    elif prefix == "ABDUCE":
        mode = "abduce"

    with_split = re.split(r"\bWITH\b", body, maxsplit=1)
    goal_str = with_split[0].strip()
    goal_parser = _Parser(tokenize(goal_str))
    goal_atom = goal_parser.parse_predicate_atom()

    facts: list[Fact] = []
    if len(with_split) == 2:
        facts_str = with_split[1].strip()
        if facts_str:
            f_parser = _Parser(tokenize(facts_str))
            idx = 0
            while f_parser.peek().kind != "EOF":
                idx += 1
                f_atom = f_parser.parse_predicate_atom()
                facts.append(
                    Fact(
                        id=f"qfact_{idx}",
                        predicate=f_atom.predicate,
                        args=f_atom.args,
                        truth="true",
                        origin="user",
                    )
                )
                if f_parser.peek().value == ",":
                    f_parser.advance()
                elif f_parser.peek().kind != "EOF":
                    raise ValueError(
                        f"Expected ',' between WITH facts near '{f_parser.peek().value}'"
                    )

    return ParsedConsoleQuery(
        mode=mode,
        goal=goal_atom,
        facts=facts,
        target_predicate=req_target,
    )


def format_console_query(
    goal: PredicateAtom | None,
    facts: list[Fact],
    mode: QueryMode = "ask",
    target_predicate: str | None = None,
) -> str:
    """Format a goal + scenario facts into canonical query console syntax."""
    if goal is None:
        return "?- <unmapped_query>."
    prefix = ""
    if mode == "why":
        prefix = "WHY "
    elif mode == "why_not":
        prefix = "WHY_NOT "
    elif mode == "what_if":
        prefix = "WHAT_IF "
    elif mode == "abduce":
        prefix = "ABDUCE "
    elif mode == "requirement" and target_predicate:
        prefix = f"REQUIRE({target_predicate}) "

    goal_part = f"{prefix}?- {format_atom(goal)}"
    if facts:
        fact_strs = [
            format_atom(PredicateAtom(predicate=f.predicate, args=f.args))
            for f in facts
            if f.truth == "true"
        ]
        if fact_strs:
            return f"{goal_part} WITH {', '.join(fact_strs)}."
    return f"{goal_part}."
