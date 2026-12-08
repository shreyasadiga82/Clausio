"""Declarative YAML pattern language compiler and matcher for knowledge extraction."""

from __future__ import annotations

import re
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, Field

from clausio.extract.numeric import (
    extract_numbers,
    extract_ranges,
    parse_comparator_phrase,
    parse_single_number,
)
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    Atom,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    NegLiteral,
    Num,
    PosLiteral,
    PredicateAtom,
    Str,
    Term,
    Var,
)

_PLACEHOLDER_PATTERNS: dict[str, str] = {
    "NUM": r"(?:\d[\d,]*(?:\.\d+)?|(?:zero|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s]+(?:one|two|three|four|five|six|seven|eight|nine))?)",
    "PCT": r"(?:\d[\d,]*(?:\.\d+)?|(?:twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety)(?:[-\s]+(?:one|two|three|four|five|six|seven|eight|nine))?)\s*(?:%|percent(?:age)?(?:\s+points?)?)",
    "MONEY": r"(?:INR|Rs\.?)\s*\d[\d,]*(?:\.\d+)?(?:\s*(?:lakhs?|crores?))?",
    "DURATION": r"(?:\d[\d,]*(?:\.\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|fifteen|twenty|thirty)\s+(?:(?:working|calendar|instructional)\s+)?(?:hours?|hrs?|days?|weeks?|months?|years?|semesters?)",
    "RANGE": r"(?:between\s+|from\s+)?(?:(?:INR|Rs\.?)\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|days?|hours?|months?|years?|lakhs?))?\s+(?:and|to|-|–)\s+(?:(?:INR|Rs\.?)\s*)?\d[\d,]*(?:\.\d+)?(?:\s*(?:%|days?|hours?|months?|years?|lakhs?))?",
    "CMP": r"(?:greater\s+than\s+or\s+equal\s+to|less\s+than\s+or\s+equal\s+to|at\s+least|at\s+most|not\s+exceeding|no\s+more\s+than|not\s+less\s+than|strictly\s+below|below|strictly\s+above|above|more\s+than|less\s+than|fewer\s+than|greater\s+than|exceeding|up\s+to|under|>=|<=|>|<|==)",
    "TIME": r"\d{1,2}:\d{2}(?:\s*hours)?",
    "CLAUSE_REF": r"(?:Clauses?|Sections?|Rules?)\s+\d+(?:\.\d+)*(?:\([a-z0-9]+\))?",
    "WORD": r"[A-Za-z0-9_'\-]+",
    "TERM": r"[A-Za-z0-9_'\-\s/(),.:%]+?",
    "SUBJ": r"[A-Za-z0-9_'\-\s/(),]+?",
    "METRIC": r"[A-Za-z0-9_'\-\s/()]+?",
    "OUTCOME": r"[A-Za-z0-9_'\-\s/(),]+?",
}


class LiteralTemplate(BaseModel):
    """Template describing a rule body literal to emit from regex captures."""

    lit: Literal["pos", "neg", "compare", "between"] = "pos"
    predicate: str = ""
    args: list[str] = Field(default_factory=list)
    op: str = "=="
    left: str = ""
    right: str = ""
    value: str = ""
    low: str = ""
    high: str = ""


class AtomTemplate(BaseModel):
    """Template describing a predicate atom (fact or rule head)."""

    predicate: str
    args: list[str] = Field(default_factory=list)


class EmitTemplate(BaseModel):
    """Output specification for a matched clause pattern."""

    kind: Literal["rule", "fact"] = "rule"
    priority: int = 5
    rule_kind: Literal["strict", "defeasible"] = "defeasible"
    confidence: float = Field(default=0.92, ge=0.0, le=1.0)
    truth: Literal["true", "false", "unknown"] = "true"
    exception_of_clause: str | None = None
    subject_to_clause: str | None = None
    head: AtomTemplate
    body: list[LiteralTemplate] = Field(default_factory=list)


class PatternSpec(BaseModel):
    """Declarative extraction pattern definition loaded from YAML."""

    id: str
    description: str = ""
    pattern: str
    priority: int = 5
    negated: bool = False
    emit: EmitTemplate


class TablePatternSpec(BaseModel):
    """Declarative extraction rule for structured table rows."""

    id: str
    description: str = ""
    header_keywords: list[str]
    skip_if_cell_equals: dict[str, str] = Field(default_factory=dict)
    emit: EmitTemplate


class PatternMatch(BaseModel):
    """A concrete regex match of a PatternSpec against a span of text."""

    pattern_id: str
    start: int
    end: int
    captures: dict[str, str]
    priority: int


def _compile_pattern_fragment(pattern_str: str, seen_names: dict[str, int]) -> str:
    """Compile custom pattern DSL string (with {TYPE:name}, [...], (a|b)) to regex."""
    out: list[str] = []
    i = 0
    n = len(pattern_str)

    while i < n:
        ch = pattern_str[i]
        # Anchors ^ and $
        if ch in {"^", "$"}:
            out.append(ch)
            i += 1
            continue

        # Escaped literal or shorthand (\s, \d, \w, \b, \(, \.)
        if ch == "\\" and i + 1 < n:
            nxt = pattern_str[i + 1]
            if nxt in {"s", "S", "d", "D", "w", "W", "b", "B"}:
                out.append("\\" + nxt)
            else:
                out.append(re.escape(nxt))
            i += 2
            continue

        # Placeholder {TYPE} or {TYPE:name}
        if ch == "{":
            end_idx = pattern_str.find("}", i + 1)
            if end_idx == -1:
                raise ValueError(f"Unclosed '{{' in pattern: {pattern_str}")
            inner = pattern_str[i + 1 : end_idx].strip()
            if ":" in inner:
                ptype, name = [p.strip() for p in inner.split(":", 1)]
            else:
                ptype = inner
                name = ptype.lower()
            ptype_up = ptype.upper()
            if ptype_up not in _PLACEHOLDER_PATTERNS:
                raise ValueError(f"Unknown pattern placeholder type '{ptype}' in: {pattern_str}")
            count = seen_names.get(name, 0) + 1
            seen_names[name] = count
            group_name = name if count == 1 else f"{name}__{count}"
            out.append(f"(?P<{group_name}>{_PLACEHOLDER_PATTERNS[ptype_up]})")
            i = end_idx + 1
            continue

        # Optional group [...]
        if ch == "[":
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if pattern_str[j] == "[":
                    depth += 1
                elif pattern_str[j] == "]":
                    depth -= 1
                j += 1
            if depth != 0:
                raise ValueError(f"Unclosed '[' in pattern: {pattern_str}")
            inner_frag = _compile_pattern_fragment(pattern_str[i + 1 : j - 1], seen_names)
            # Allow optional surrounding whitespace gracefully
            out.append(f"(?:{inner_frag}\\s*)?")
            if j < n and pattern_str[j] == " ":
                j += 1
            i = j
            continue

        # Alternative group (a|b)
        if ch == "(":
            depth = 1
            j = i + 1
            while j < n and depth > 0:
                if pattern_str[j] == "(":
                    depth += 1
                elif pattern_str[j] == ")":
                    depth -= 1
                j += 1
            if depth != 0:
                raise ValueError(f"Unclosed '(' in pattern: {pattern_str}")
            inner_raw = pattern_str[i + 1 : j - 1]
            # Split top-level '|' inside this group
            alts: list[str] = []
            cur_start = 0
            sub_depth = 0
            for k, c in enumerate(inner_raw):
                if c in "([":
                    sub_depth += 1
                elif c in ")]":
                    sub_depth -= 1
                elif c == "|" and sub_depth == 0:
                    alts.append(_compile_pattern_fragment(inner_raw[cur_start:k], seen_names))
                    cur_start = k + 1
            alts.append(_compile_pattern_fragment(inner_raw[cur_start:], seen_names))
            out.append(f"(?:{'|'.join(alts)})")
            i = j
            continue

        # Whitespace collapses to \s+
        if ch.isspace():
            while i < n and pattern_str[i].isspace():
                i += 1
            out.append(r"\s+")
            continue

        out.append(re.escape(ch))
        i += 1

    return "".join(out)


class CompiledPattern:
    """Compiled regex wrapper around a PatternSpec."""

    def __init__(self, spec: PatternSpec) -> None:
        self.spec = spec
        seen_names: dict[str, int] = {}
        regex_str = _compile_pattern_fragment(spec.pattern.strip(), seen_names)
        self.regex = re.compile(regex_str, re.IGNORECASE)

    def match_all(self, text: str) -> list[PatternMatch]:
        """Find all non-overlapping matches of this pattern in text."""
        matches: list[PatternMatch] = []
        for m in self.regex.finditer(text):
            caps: dict[str, str] = {}
            for k, v in m.groupdict().items():
                if v is None:
                    continue
                base_k = k.split("__", 1)[0]
                if base_k not in caps:
                    caps[base_k] = v.strip()
            matches.append(
                PatternMatch(
                    pattern_id=self.spec.id,
                    start=m.start(),
                    end=m.end(),
                    captures=caps,
                    priority=self.spec.priority,
                )
            )
        return matches


def load_pattern_file(path: str | Path) -> tuple[list[PatternSpec], list[TablePatternSpec]]:
    """Load clause patterns and table patterns from a YAML file."""
    raw: Any = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    if not raw:
        return [], []
    if not isinstance(raw, dict):
        raise ValueError(f"Invalid pattern YAML in {path}")
    patterns = [PatternSpec.model_validate(item) for item in raw.get("patterns", [])]
    table_patterns = [
        TablePatternSpec.model_validate(item) for item in raw.get("table_patterns", [])
    ]
    return patterns, table_patterns


def load_patterns_from_directory(
    directory: str | Path,
    *,
    include_examples: bool = False,
) -> tuple[list[PatternSpec], list[TablePatternSpec]]:
    """Load *.yaml and *.yml pattern files in a directory (and optional examples/ pack)."""
    dir_path = Path(directory)
    all_patterns: list[PatternSpec] = []
    all_table_patterns: list[TablePatternSpec] = []
    if not dir_path.is_dir():
        return all_patterns, all_table_patterns
    dirs = [dir_path]
    if include_examples and (dir_path / "examples").is_dir():
        dirs.append(dir_path / "examples")
    for d in dirs:
        for yml in sorted(list(d.glob("*.yaml")) + list(d.glob("*.yml"))):
            p, tp = load_pattern_file(yml)
            all_patterns.extend(p)
            all_table_patterns.extend(tp)
    return all_patterns, all_table_patterns


def to_snake_case(text: str) -> str:
    """Convert arbitrary phrase to a clean lowercase snake_case identifier."""
    s = text.strip().lower().replace("+", "_plus")
    cleaned = re.sub(r"[^a-z0-9]+", "_", s).strip("_")
    return cleaned or "unknown"


def resolve_template_str(
    template: str,
    captures: dict[str, str],
    ontology: Ontology | None = None,
) -> str:
    """Interpolate {name} or {name|filter} placeholders inside a string template."""

    def _replace(m: re.Match[str]) -> str:
        expr = m.group(1).strip()
        if "|" in expr:
            key, flt = [p.strip() for p in expr.split("|", 1)]
        else:
            key, flt = expr, ""
        raw_val = captures.get(key, "")
        if flt == "snake":
            return to_snake_case(raw_val)
        if flt == "concept":
            if ontology is not None:
                cids = ontology.resolve_synonym(raw_val)
                if cids:
                    cid = cids[0]
                    concept = ontology.concepts.get(cid)
                    return concept.predicate or cid if concept else cid
            return to_snake_case(raw_val)
        if flt == "clause_id":
            cm = re.search(r"(\d+(?:\.\d+)*(?:\([a-z0-9]+\))?)", raw_val, re.IGNORECASE)
            return cm.group(1) if cm else raw_val
        if flt == "op":
            return parse_comparator_phrase(raw_val) or "=="
        return raw_val

    return re.sub(r"\{([^}]+)\}", _replace, template)


def resolve_template_term(
    template: str,
    captures: dict[str, str],
    ontology: Ontology | None = None,
) -> Term:
    """Resolve an argument template string into a typed KB Term."""
    s = template.strip()
    if s.startswith("Var:"):
        return Var(s[4:].strip())
    if s.startswith("Atom:"):
        return Atom(s[5:].strip())
    if s.startswith("Str:"):
        return Str(resolve_template_str(s[4:].strip(), captures, ontology))
    if s.startswith("Num:"):
        parts = s[4:].split(":", 1)
        val = float(parts[0].strip())
        unit = parts[1].strip() if len(parts) > 1 and parts[1].strip() else None
        return Num(val, unit)

    # Dynamic placeholder evaluation with filter e.g. "{val|num}" or "{val|range_low}"
    m = re.fullmatch(r"\{([^{}|]+)\|([a-z_]+)\}", s)
    if m:
        key, flt = m.group(1).strip(), m.group(2).strip()
        raw = captures.get(key, "").strip()
        if flt == "num":
            nums = extract_numbers(raw)
            if nums:
                return Num(nums[0].value, nums[0].unit)
            parsed = parse_single_number(raw)
            if parsed is not None:
                return Num(parsed)
            return Num(0.0)
        if flt == "range_low":
            rngs = extract_ranges(raw)
            if rngs:
                return Num(rngs[0].low, rngs[0].unit)
            nums = extract_numbers(raw)
            return Num(nums[0].value, nums[0].unit) if nums else Num(0.0)
        if flt == "range_high":
            rngs = extract_ranges(raw)
            if rngs:
                return Num(rngs[0].high, rngs[0].unit)
            nums = extract_numbers(raw)
            return Num(nums[-1].value, nums[-1].unit) if nums else Num(0.0)
        if flt == "snake":
            return Atom(to_snake_case(raw))
        if flt == "concept":
            return Atom(resolve_template_str(s, captures, ontology))
        if flt == "str":
            return Str(raw)

    resolved = resolve_template_str(s, captures, ontology)
    if (
        resolved
        and resolved[0].isupper()
        and " " not in resolved
        and not resolved.startswith("INR")
    ):
        # Explicit bare Var-like literal? Keep Atom unless prefixed with Var:
        return Atom(to_snake_case(resolved))
    return Atom(to_snake_case(resolved)) if resolved else Atom("unknown")


def build_predicate_atom(
    tmpl: AtomTemplate,
    captures: dict[str, str],
    ontology: Ontology | None = None,
) -> PredicateAtom:
    """Instantiate a PredicateAtom from an AtomTemplate and regex captures."""
    pred = resolve_template_str(tmpl.predicate, captures, ontology)
    pred = to_snake_case(pred)
    args = [resolve_template_term(a, captures, ontology) for a in tmpl.args]
    return PredicateAtom(predicate=pred, args=args)


def build_body_literals(
    templates: Sequence[LiteralTemplate],
    captures: dict[str, str],
    ontology: Ontology | None = None,
) -> list[BodyLiteral]:
    """Instantiate rule body literals from templates and regex captures."""
    out: list[BodyLiteral] = []
    for lt in templates:
        if lt.lit == "pos":
            atom = build_predicate_atom(
                AtomTemplate(predicate=lt.predicate, args=lt.args), captures, ontology
            )
            out.append(PosLiteral(atom=atom))
        elif lt.lit == "neg":
            atom = build_predicate_atom(
                AtomTemplate(predicate=lt.predicate, args=lt.args), captures, ontology
            )
            out.append(NegLiteral(atom=atom))
        elif lt.lit == "compare":
            op_str = resolve_template_str(lt.op, captures, ontology).strip()
            if op_str not in {"<", "<=", ">", ">=", "==", "!="}:
                op_str = parse_comparator_phrase(op_str) or "=="
            left_t = resolve_template_term(lt.left, captures, ontology)
            right_t = resolve_template_term(lt.right, captures, ontology)
            out.append(CompareLiteral(op=op_str, left=left_t, right=right_t))  # type: ignore[arg-type]
        elif lt.lit == "between":
            val_t = resolve_template_term(lt.value, captures, ontology)
            low_t = resolve_template_term(lt.low, captures, ontology)
            high_t = resolve_template_term(lt.high, captures, ontology)
            out.append(BetweenLiteral(value=val_t, low=low_t, high=high_t))
    return out
