"""Tokenizer, recursive-descent parser, and round-trip pretty-printer for the Rule DSL."""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, cast

from clausio.kb.schema import (
    AggregateFunc,
    AggregateLiteral,
    ArithmeticLiteral,
    AtomTerm,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    CompareOp,
    CompoundTerm,
    Expr,
    ExprBinOp,
    ExprNum,
    ExprVar,
    Fact,
    NegLiteral,
    NumTerm,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    StrTerm,
    Term,
    VarTerm,
)

_AGG_FUNCS: set[str] = {"count", "sum", "min", "max", "avg"}
_CMP_OPS: set[str] = {"<", "<=", ">", ">=", "==", "!="}


class DSLParseError(ValueError):
    """Syntax error raised by the Rule DSL parser with line, column, and hint."""

    def __init__(
        self,
        message: str,
        line: int,
        column: int,
        suggestion: str | None = None,
    ) -> None:
        self.line = line
        self.column = column
        self.raw_message = message
        self.suggestion = suggestion
        full = f"Line {line}, col {column}: {message}"
        if suggestion:
            full += f" Hint: {suggestion}"
        super().__init__(full)


@dataclass(frozen=True)
class Token:
    """Lexical token with exact 1-based line and column coordinates."""

    kind: Literal["IDENT", "NUMBER", "STRING", "OP", "PUNCT", "EOF"]
    value: str
    line: int
    column: int


def tokenize(text: str) -> list[Token]:
    """Tokenize Rule DSL text into Tokens with line/column locations."""
    tokens: list[Token] = []
    i = 0
    n = len(text)
    line = 1
    col = 1

    def advance(count: int = 1) -> None:
        nonlocal i, line, col
        for _ in range(count):
            if text[i] == "\n":
                line += 1
                col = 1
            else:
                col += 1
            i += 1

    while i < n:
        ch = text[i]
        if ch in " \t\r\n":
            advance()
            continue

        # Comments (# or //)
        if ch == "#" or (ch == "/" and i + 1 < n and text[i + 1] == "/"):
            while i < n and text[i] != "\n":
                advance()
            continue

        start_line, start_col = line, col

        # Quoted strings
        if ch == '"':
            advance()
            chars: list[str] = []
            closed = False
            while i < n:
                cur = text[i]
                if cur == "\\" and i + 1 < n:
                    nxt = text[i + 1]
                    if nxt == "n":
                        chars.append("\n")
                    elif nxt == "t":
                        chars.append("\t")
                    else:
                        chars.append(nxt)
                    advance(2)
                    continue
                if cur == '"':
                    advance()
                    closed = True
                    break
                chars.append(cur)
                advance()
            if not closed:
                raise DSLParseError(
                    "Unterminated string literal",
                    start_line,
                    start_col,
                    'Add a closing double quote (").',
                )
            tokens.append(Token("STRING", "".join(chars), start_line, start_col))
            continue

        # Two-character comparison operators
        if i + 1 < n and text[i : i + 2] in {"<=", ">=", "==", "!="}:
            tokens.append(Token("OP", text[i : i + 2], start_line, start_col))
            advance(2)
            continue

        # Single-character operators
        if ch in {"<", ">", "=", "+", "-", "*", "/", "%"}:
            # Unary minus attached to number literal (when at start or after operator/punct)
            if (
                ch == "-"
                and i + 1 < n
                and text[i + 1].isdigit()
                and (
                    not tokens
                    or tokens[-1].kind in {"OP", "PUNCT"}
                    or tokens[-1].value in {"IF", "AND", "is", "between", "and"}
                )
            ):
                advance()
                num_chars = ["-"]
                seen_dot = False
                while i < n and (
                    text[i].isdigit()
                    or (text[i] == "." and not seen_dot and i + 1 < n and text[i + 1].isdigit())
                ):
                    if text[i] == ".":
                        seen_dot = True
                    num_chars.append(text[i])
                    advance()
                tokens.append(Token("NUMBER", "".join(num_chars), start_line, start_col))
                continue
            tokens.append(Token("OP", ch, start_line, start_col))
            advance()
            continue

        if ch in {":", ",", "(", ")", "[", "]", "."}:
            tokens.append(Token("PUNCT", ch, start_line, start_col))
            advance()
            continue

        # Numbers
        if ch.isdigit():
            num_chars = []
            seen_dot = False
            while i < n and (
                text[i].isdigit()
                or (text[i] == "." and not seen_dot and i + 1 < n and text[i + 1].isdigit())
            ):
                if text[i] == ".":
                    seen_dot = True
                num_chars.append(text[i])
                advance()
            tokens.append(Token("NUMBER", "".join(num_chars), start_line, start_col))
            continue

        # Identifiers / variables / keywords
        if ch.isalpha() or ch == "_":
            ident_chars = []
            while i < n and (text[i].isalnum() or text[i] == "_"):
                ident_chars.append(text[i])
                advance()
            tokens.append(Token("IDENT", "".join(ident_chars), start_line, start_col))
            continue

        raise DSLParseError(
            f"Unexpected character '{ch}'",
            start_line,
            start_col,
            "Remove invalid character or wrap literal text in double quotes.",
        )

    tokens.append(Token("EOF", "", line, col))
    return tokens


class _Parser:
    """Recursive-descent parser for Clausio Rule DSL."""

    def __init__(self, tokens: list[Token]) -> None:
        self.tokens = tokens
        self.pos = 0

    def peek(self, offset: int = 0) -> Token:
        idx = self.pos + offset
        if idx >= len(self.tokens):
            return self.tokens[-1]
        return self.tokens[idx]

    def advance(self) -> Token:
        tok = self.peek()
        if self.pos < len(self.tokens) - 1:
            self.pos += 1
        return tok

    def expect_value(self, value: str, suggestion: str | None = None) -> Token:
        tok = self.peek()
        if tok.value != value:
            raise DSLParseError(
                f"Expected '{value}', got '{tok.value or 'EOF'}'",
                tok.line,
                tok.column,
                suggestion,
            )
        return self.advance()

    def expect_kind(
        self,
        kind: Literal["IDENT", "NUMBER", "STRING", "OP", "PUNCT"],
        suggestion: str | None = None,
    ) -> Token:
        tok = self.peek()
        if tok.kind != kind:
            raise DSLParseError(
                f"Expected {kind}, got {tok.kind} ('{tok.value}')",
                tok.line,
                tok.column,
                suggestion,
            )
        return self.advance()

    def parse_program(self) -> tuple[list[Rule], list[Fact]]:
        rules: list[Rule] = []
        facts: list[Fact] = []
        while self.peek().kind != "EOF":
            tok = self.peek()
            if tok.kind == "IDENT" and tok.value == "rule":
                rules.append(self.parse_rule())
            elif tok.kind == "IDENT" and tok.value == "fact":
                facts.append(self.parse_fact())
            else:
                raise DSLParseError(
                    f"Expected 'rule' or 'fact', got '{tok.value}'",
                    tok.line,
                    tok.column,
                    "Every top-level block must start with 'rule <ID>' or 'fact <ID>'.",
                )
        return rules, facts

    def parse_fact(self) -> Fact:
        self.expect_value("fact")
        id_tok = self.expect_kind("IDENT", "Provide a fact identifier after 'fact'.")
        truth: Literal["true", "false", "unknown"] = "true"
        confidence = 1.0
        source = Provenance()
        askable = False

        while self.peek().value != ":":
            attr_tok = self.expect_kind("IDENT", "Expected attribute or ':' before fact atom.")
            self.expect_value("=", "Use '=' for fact metadata attributes.")
            val_tok = self.peek()
            if attr_tok.value == "truth":
                self.advance()
                if val_tok.value not in {"true", "false", "unknown"}:
                    raise DSLParseError(
                        f"Invalid truth value '{val_tok.value}'",
                        val_tok.line,
                        val_tok.column,
                        "Use true, false, or unknown.",
                    )
                truth = cast(Literal["true", "false", "unknown"], val_tok.value)
            elif attr_tok.value == "confidence":
                num_tok = self.expect_kind("NUMBER")
                confidence = float(num_tok.value)
            elif attr_tok.value == "source":
                source.clause_id = self.expect_kind("STRING").value
            elif attr_tok.value == "doc":
                source.doc_id = self.expect_kind("STRING").value
            elif attr_tok.value == "page":
                source.page = int(float(self.expect_kind("NUMBER").value))
            elif attr_tok.value == "askable":
                ask_tok = self.expect_kind("IDENT")
                askable = ask_tok.value.lower() == "true"
            else:
                raise DSLParseError(
                    f"Unknown fact attribute '{attr_tok.value}'",
                    attr_tok.line,
                    attr_tok.column,
                    "Allowed attributes: truth, confidence, source, doc, page, askable.",
                )

        self.expect_value(":")
        atom = self.parse_predicate_atom()
        if self.peek().value == ".":
            self.advance()
        return Fact(
            id=id_tok.value,
            predicate=atom.predicate,
            args=atom.args,
            truth=truth,
            source=source,
            confidence=confidence,
            askable=askable,
            origin="manual",
        )

    def parse_rule(self) -> Rule:
        self.expect_value("rule", "Start rule definition with 'rule <ID>'.")
        id_tok = self.expect_kind("IDENT", "Provide a rule ID such as R12.")

        priority = 1
        exception_of: str | None = None
        kind: Literal["strict", "defeasible"] = "defeasible"
        source = Provenance()

        while self.peek().value != ":":
            tok = self.peek()
            if tok.kind == "EOF" or tok.value in {"IF", "THEN"}:
                raise DSLParseError(
                    "Missing ':' after rule header",
                    tok.line,
                    tok.column,
                    "Add ':' at the end of the 'rule ...' header line.",
                )
            attr = self.expect_kind("IDENT", "Expected rule attribute or ':'.")
            self.expect_value("=", "Use '=' to assign header attributes (e.g. priority=5).")
            if attr.value == "priority":
                num_tok = self.expect_kind("NUMBER", "priority must be an integer.")
                priority = int(float(num_tok.value))
            elif attr.value == "exception_of":
                target_tok = self.expect_kind("IDENT", "exception_of must reference a rule ID.")
                exception_of = target_tok.value
            elif attr.value == "source":
                source.clause_id = self.expect_kind(
                    "STRING", 'Quote source clause ID, e.g. source="4.2".'
                ).value
            elif attr.value == "doc":
                source.doc_id = self.expect_kind("STRING").value
            elif attr.value == "page":
                source.page = int(float(self.expect_kind("NUMBER").value))
            elif attr.value == "kind":
                k_tok = self.expect_kind("IDENT")
                if k_tok.value not in {"strict", "defeasible"}:
                    raise DSLParseError(
                        f"Invalid rule kind '{k_tok.value}'",
                        k_tok.line,
                        k_tok.column,
                        "Use 'strict' or 'defeasible'.",
                    )
                kind = cast(Literal["strict", "defeasible"], k_tok.value)
            else:
                raise DSLParseError(
                    f"Unknown rule header attribute '{attr.value}'",
                    attr.line,
                    attr.column,
                    "Allowed attributes: priority, exception_of, source, doc, page, kind.",
                )

        self.expect_value(":", "Add ':' after rule header.")

        body: list[BodyLiteral] = []
        if self.peek().value == "IF":
            self.advance()
            body.append(self.parse_body_literal())
            while True:
                cur = self.peek()
                if cur.value == "AND":
                    self.advance()
                    body.append(self.parse_body_literal())
                elif cur.value == "and":
                    raise DSLParseError(
                        "Lowercase 'and' cannot join rule body literals",
                        cur.line,
                        cur.column,
                        "Use uppercase 'AND' to join body literals.",
                    )
                else:
                    break

        self.expect_value("THEN", "Expected 'THEN' before rule conclusion head.")
        head = self.parse_predicate_atom()
        if self.peek().value == ".":
            self.advance()

        return Rule(
            id=id_tok.value,
            head=head,
            body=body,
            priority=priority,
            exception_of=exception_of,
            source=source,
            kind=kind,
            origin="manual",
        )

    def parse_body_literal(self) -> BodyLiteral:
        tok = self.peek()

        # Negation as failure
        if tok.kind == "IDENT" and tok.value == "NOT":
            self.advance()
            atom = self.parse_predicate_atom()
            return NegLiteral(atom=atom)

        # Aggregates: count(Template, (Lit1 AND Lit2), Result) or count(Template, Lit, Result)
        if tok.kind == "IDENT" and tok.value in _AGG_FUNCS and self.peek(1).value == "(":
            func_tok = self.advance()
            self.expect_value("(")
            template = self.parse_term()
            self.expect_value(",", "Expected ',' after aggregate template term.")
            goal_lits: list[PosLiteral | NegLiteral | CompareLiteral] = []
            if self.peek().value == "(":
                self.advance()
                while True:
                    lit = self.parse_body_literal()
                    if not isinstance(lit, (PosLiteral, NegLiteral, CompareLiteral)):
                        raise DSLParseError(
                            "Aggregate subgoal only supports positive, NOT, or comparison literals",
                            tok.line,
                            tok.column,
                        )
                    goal_lits.append(lit)
                    if self.peek().value == "AND":
                        self.advance()
                    else:
                        break
                self.expect_value(")")
            else:
                lit = self.parse_body_literal()
                if not isinstance(lit, (PosLiteral, NegLiteral, CompareLiteral)):
                    raise DSLParseError(
                        "Aggregate subgoal only supports positive, NOT, or comparison literals",
                        tok.line,
                        tok.column,
                    )
                goal_lits.append(lit)
            self.expect_value(",", "Expected ',' before aggregate result term.")
            result = self.parse_term()
            self.expect_value(")")
            return AggregateLiteral(
                func=cast(AggregateFunc, func_tok.value),
                template=template,
                goal=goal_lits,
                result=result,
            )

        # Prefix between(Value, Low, High)
        if tok.kind == "IDENT" and tok.value == "between" and self.peek(1).value == "(":
            self.advance()
            self.expect_value("(")
            val = self.parse_term()
            self.expect_value(",")
            low = self.parse_term()
            self.expect_value(",")
            high = self.parse_term()
            self.expect_value(")")
            return BetweenLiteral(value=val, low=low, high=high)

        # Predicate atom: pred(...)
        if tok.kind == "IDENT" and self.peek(1).value == "(":
            return PosLiteral(atom=self.parse_predicate_atom())

        # Otherwise parse term and look for infix: `is`, `between`, or comparison op
        left = self.parse_term()
        nxt = self.peek()

        if nxt.kind == "IDENT" and nxt.value == "is":
            if not isinstance(left, VarTerm):
                raise DSLParseError(
                    "Left-hand side of 'is' must be a variable",
                    tok.line,
                    tok.column,
                    "Use an uppercase variable name like X is A + 10.",
                )
            self.advance()
            expr = self.parse_expr()
            return ArithmeticLiteral(target=left, expr=expr)

        if nxt.kind == "IDENT" and nxt.value == "between":
            self.advance()
            low = self.parse_term()
            self.expect_value("and", "Use 'and' in 'X between Low and High'.")
            high = self.parse_term()
            return BetweenLiteral(value=left, low=low, high=high)

        if nxt.kind == "OP" and nxt.value in _CMP_OPS:
            op_tok = self.advance()
            right = self.parse_term()
            return CompareLiteral(op=cast(CompareOp, op_tok.value), left=left, right=right)

        if nxt.kind == "OP" and nxt.value == "=":
            raise DSLParseError(
                "Invalid single '=' in rule body",
                nxt.line,
                nxt.column,
                "Use '==' for equality comparison or 'is' for arithmetic assignment.",
            )

        # 0-arity atom fallback
        if isinstance(left, AtomTerm):
            return PosLiteral(atom=PredicateAtom(predicate=left.value, args=[]))

        raise DSLParseError(
            f"Unexpected literal starting with '{tok.value}'",
            tok.line,
            tok.column,
            "Expected a predicate p(...), NOT p(...), comparison, 'is', or 'between'.",
        )

    def parse_predicate_atom(self) -> PredicateAtom:
        tok = self.expect_kind("IDENT", "Expected predicate name.")
        if tok.value[0].isupper() or tok.value[0] == "_":
            raise DSLParseError(
                f"Predicate name '{tok.value}' must start with a lowercase letter",
                tok.line,
                tok.column,
                f"Rename predicate to '{tok.value.lower()}' (uppercase names are variables).",
            )
        args: list[Term] = []
        if self.peek().value == "(":
            self.advance()
            if self.peek().value != ")":
                args.append(self.parse_term())
                while self.peek().value == ",":
                    self.advance()
                    args.append(self.parse_term())
            self.expect_value(")", "Add closing ')' for predicate arguments.")
        return PredicateAtom(predicate=tok.value, args=args)

    def parse_term(self) -> Term:
        tok = self.peek()
        if tok.kind == "NUMBER":
            self.advance()
            val = float(tok.value)
            unit: str | None = None
            if self.peek().kind == "OP" and self.peek().value == "%":
                self.advance()
                unit = "%"
            elif self.peek().value == "[":
                self.advance()
                u_tok = self.expect_kind("IDENT", "Expected unit identifier inside [...].")
                self.expect_value("]")
                unit = u_tok.value
            return NumTerm(value=val, unit=unit)

        if tok.kind == "STRING":
            self.advance()
            return StrTerm(value=tok.value)

        if tok.kind == "IDENT":
            self.advance()
            if self.peek().value == "(":
                self.advance()
                c_args: list[Term] = []
                if self.peek().value != ")":
                    c_args.append(self.parse_term())
                    while self.peek().value == ",":
                        self.advance()
                        c_args.append(self.parse_term())
                self.expect_value(")")
                return CompoundTerm(functor=tok.value, args=c_args)
            if tok.value[0].isupper() or tok.value[0] == "_":
                return VarTerm(name=tok.value)
            return AtomTerm(value=tok.value)

        raise DSLParseError(
            f"Expected term, got '{tok.value or 'EOF'}'",
            tok.line,
            tok.column,
            "A term must be a Variable, atom, number, string, or functor(...).",
        )

    def parse_expr(self) -> Expr:
        left = self.parse_mul_expr()
        while self.peek().kind == "OP" and self.peek().value in {"+", "-"}:
            op = cast(Literal["+", "-"], self.advance().value)
            right = self.parse_mul_expr()
            left = ExprBinOp(op=op, left=left, right=right)
        return left

    def parse_mul_expr(self) -> Expr:
        left = self.parse_primary_expr()
        while self.peek().kind == "OP" and self.peek().value in {"*", "/"}:
            op = cast(Literal["*", "/"], self.advance().value)
            right = self.parse_primary_expr()
            left = ExprBinOp(op=op, left=left, right=right)
        return left

    def parse_primary_expr(self) -> Expr:
        tok = self.peek()
        if tok.value == "(":
            self.advance()
            inner = self.parse_expr()
            self.expect_value(")")
            return inner
        if tok.kind == "NUMBER":
            self.advance()
            return ExprNum(value=float(tok.value))
        if tok.kind == "IDENT" and (tok.value[0].isupper() or tok.value[0] == "_"):
            self.advance()
            return ExprVar(name=tok.value)
        raise DSLParseError(
            f"Invalid token '{tok.value}' in arithmetic expression",
            tok.line,
            tok.column,
            "Arithmetic expressions allow Variables, numbers, parentheses, and + - * /.",
        )


def parse_program(text: str) -> tuple[list[Rule], list[Fact]]:
    """Parse a Rule DSL document into (rules, facts)."""
    tokens = tokenize(text)
    return _Parser(tokens).parse_program()


def parse_rules(text: str) -> list[Rule]:
    """Parse one or more rules written in the Clausio Rule DSL."""
    rules, facts = parse_program(text)
    if facts:
        raise DSLParseError("Unexpected 'fact' declaration in parse_rules", 1, 1)
    return rules


def parse_rule(text: str) -> Rule:
    """Parse exactly one rule from DSL text."""
    rules = parse_rules(text)
    if len(rules) != 1:
        raise DSLParseError(f"Expected 1 rule, found {len(rules)}", 1, 1)
    return rules[0]


def format_term(term: Term) -> str:
    """Format a Term back into canonical DSL syntax."""
    if isinstance(term, AtomTerm):
        return term.value
    if isinstance(term, VarTerm):
        return term.name
    if isinstance(term, NumTerm):
        num_str = str(int(term.value)) if term.value.is_integer() else repr(term.value)
        if term.unit == "%":
            return f"{num_str}%"
        if term.unit:
            return f"{num_str}[{term.unit}]"
        return num_str
    if isinstance(term, StrTerm):
        escaped = term.value.replace("\\", "\\\\").replace('"', '\\"')
        return f'"{escaped}"'
    # CompoundTerm
    args_str = ", ".join(format_term(a) for a in term.args)
    return f"{term.functor}({args_str})"


def format_atom(atom: PredicateAtom) -> str:
    """Format a PredicateAtom into canonical DSL syntax."""
    if not atom.args:
        return atom.predicate
    args_str = ", ".join(format_term(a) for a in atom.args)
    return f"{atom.predicate}({args_str})"


def format_expr(expr: Expr, parent_prec: int = 0) -> str:
    """Format an arithmetic Expr with minimal parentheses."""
    if isinstance(expr, ExprVar):
        return expr.name
    if isinstance(expr, ExprNum):
        return str(int(expr.value)) if expr.value.is_integer() else repr(expr.value)
    prec = 1 if expr.op in {"+", "-"} else 2
    left_s = format_expr(expr.left, prec)
    right_s = format_expr(expr.right, prec + 1)
    text = f"{left_s} {expr.op} {right_s}"
    return f"({text})" if prec < parent_prec else text


def format_literal(lit: BodyLiteral) -> str:
    """Format a BodyLiteral into canonical DSL syntax."""
    if isinstance(lit, PosLiteral):
        return format_atom(lit.atom)
    if isinstance(lit, NegLiteral):
        return f"NOT {format_atom(lit.atom)}"
    if isinstance(lit, CompareLiteral):
        return f"{format_term(lit.left)} {lit.op} {format_term(lit.right)}"
    if isinstance(lit, ArithmeticLiteral):
        return f"{lit.target.name} is {format_expr(lit.expr)}"
    if isinstance(lit, BetweenLiteral):
        return (
            f"{format_term(lit.value)} between {format_term(lit.low)} and {format_term(lit.high)}"
        )
    # AggregateLiteral
    inner = " AND ".join(format_literal(g) for g in lit.goal)
    goal_str = f"({inner})" if len(lit.goal) > 1 else inner
    return f"{lit.func}({format_term(lit.template)}, {goal_str}, {format_term(lit.result)})"


def _escape_attr(val: str) -> str:
    return val.replace("\\", "\\\\").replace('"', '\\"')


def format_rule(rule: Rule) -> str:
    """Pretty-print a Rule in canonical round-trip-safe Rule DSL syntax."""
    attrs: list[str] = [f"priority={rule.priority}"]
    if rule.exception_of is not None:
        attrs.append(f"exception_of={rule.exception_of}")
    if rule.kind != "defeasible":
        attrs.append(f"kind={rule.kind}")
    if rule.source.clause_id:
        attrs.append(f'source="{_escape_attr(rule.source.clause_id)}"')
    if rule.source.doc_id:
        attrs.append(f'doc="{_escape_attr(rule.source.doc_id)}"')
    if rule.source.page != 1:
        attrs.append(f"page={rule.source.page}")

    header = f"rule {rule.id} " + " ".join(attrs) + ":"
    if rule.body:
        body_str = " AND ".join(format_literal(b) for b in rule.body)
        return f"{header}\n  IF {body_str}\n  THEN {format_atom(rule.head)}"
    return f"{header}\n  THEN {format_atom(rule.head)}"


def format_rules(rules: Sequence[Rule]) -> str:
    """Pretty-print a sequence of Rules separated by blank lines."""
    return "\n\n".join(format_rule(r) for r in rules)


def format_fact(fact: Fact) -> str:
    """Pretty-print a Fact in canonical DSL syntax."""
    attrs: list[str] = []
    if fact.truth != "true":
        attrs.append(f"truth={fact.truth}")
    if fact.confidence != 1.0:
        attrs.append(f"confidence={fact.confidence}")
    if fact.askable:
        attrs.append("askable=true")
    if fact.source.clause_id:
        attrs.append(f'source="{_escape_attr(fact.source.clause_id)}"')
    if fact.source.doc_id:
        attrs.append(f'doc="{_escape_attr(fact.source.doc_id)}"')
    if fact.source.page != 1:
        attrs.append(f"page={fact.source.page}")
    attr_part = (" " + " ".join(attrs)) if attrs else ""
    atom = PredicateAtom(predicate=fact.predicate, args=fact.args)
    return f"fact {fact.id}{attr_part}: {format_atom(atom)}."
