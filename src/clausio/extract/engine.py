"""Domain-agnostic extraction engine converting ingested Documents into KB Facts and Rules."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from clausio.extract.coverage import CoverageReport, compute_coverage
from clausio.extract.numeric import extract_numbers, extract_ranges
from clausio.extract.patterns import (
    CompiledPattern,
    PatternMatch,
    PatternSpec,
    TablePatternSpec,
    build_body_literals,
    build_predicate_atom,
    resolve_template_str,
)
from clausio.ingest.structure import Clause, Document
from clausio.ingest.tables import Table
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    Atom,
    AtomTerm,
    BetweenLiteral,
    Concept,
    Fact,
    Num,
    NumTerm,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    Str,
    StrTerm,
    Var,
)
from clausio.kb.store import KBStore


class ExtractedItem(BaseModel):
    """A candidate Fact or Rule extracted from a clause or table."""

    id: str
    item_type: Literal["fact", "rule"]
    fact: Fact | None = None
    rule: Rule | None = None
    pattern_id: str
    clause_id: str
    confidence: float
    status: Literal["pending", "accepted", "rejected", "edited"] = "pending"
    suggested_dsl: str | None = None


class ExtractionReport(BaseModel):
    """Full summary of document-to-KB extraction."""

    doc_id: str
    total_clauses: int
    matched_clauses: int
    table_items_count: int
    facts_count: int
    rules_count: int
    items: list[ExtractedItem] = Field(default_factory=list)
    coverage: CoverageReport
    warnings: list[str] = Field(default_factory=list)


def _resolve_span_overlaps(
    matches: list[tuple[CompiledPattern, PatternMatch]],
) -> list[tuple[CompiledPattern, PatternMatch]]:
    """Keep highest-priority / longest matches when spans heavily overlap (>60%)."""
    ranked = sorted(
        matches,
        key=lambda pair: (-pair[1].priority, -(pair[1].end - pair[1].start), pair[1].start),
    )
    kept: list[tuple[CompiledPattern, PatternMatch]] = []
    for cp, m in ranked:
        m_len = max(1, m.end - m.start)
        subsumed = False
        for _, km in kept:
            inter = max(0, min(m.end, km.end) - max(m.start, km.start))
            if inter / m_len > 0.6 and km.priority >= m.priority:
                subsumed = True
                break
        if not subsumed:
            kept.append((cp, m))
    kept.sort(key=lambda pair: pair[1].start)
    return kept


def _table_matches_spec(table: Table, spec: TablePatternSpec) -> bool:
    """Return True if all header_keywords appear across the table headers."""
    joined = " | ".join(h.lower() for h in table.headers)
    return all(kw.lower() in joined for kw in spec.header_keywords)


def _extract_from_table(
    doc_id: str,
    table: Table,
    table_specs: Sequence[TablePatternSpec],
    ontology: Ontology | None,
    counter_start: int,
) -> list[ExtractedItem]:
    """Run declarative TablePatternSpecs across each row of an ingested Table."""
    items: list[ExtractedItem] = []
    seq = counter_start
    for spec in table_specs:
        if not _table_matches_spec(table, spec):
            continue
        for row_idx, row in enumerate(table.rows):
            skip = False
            for col_key, forbidden_val in spec.skip_if_cell_equals.items():
                if col_key.isdigit():
                    idx = int(col_key)
                    if idx < len(row) and row[idx].strip().lower() == forbidden_val.strip().lower():
                        skip = True
                        break
            if skip:
                continue

            captures: dict[str, str] = {f"col{i}": val for i, val in enumerate(row)}
            for i, hdr in enumerate(table.headers):
                key = re.sub(r"[^a-zA-Z0-9]+", "_", hdr.strip().lower()).strip("_")
                if key and i < len(row):
                    captures[key] = row[i]

            seq += 1
            prov = Provenance(
                doc_id=doc_id,
                page=table.page,
                clause_id=table.clause_id or table.id,
                span_text=" | ".join(row),
            )
            emit = spec.emit
            head_atom = build_predicate_atom(emit.head, captures, ontology)
            if emit.kind == "fact":
                fact_id = f"F_{doc_id}_{table.id}_r{row_idx}_{seq}"
                fact = Fact(
                    id=fact_id,
                    predicate=head_atom.predicate,
                    args=head_atom.args,
                    truth=emit.truth,
                    source=prov,
                    confidence=emit.confidence,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fact_id,
                        item_type="fact",
                        fact=fact,
                        pattern_id=spec.id,
                        clause_id=prov.clause_id,
                        confidence=emit.confidence,
                    )
                )
            else:
                body_lits = build_body_literals(emit.body, captures, ontology)
                rule_id = f"R_{doc_id}_{table.id}_r{row_idx}_{seq}"
                rule = Rule(
                    id=rule_id,
                    head=head_atom,
                    body=body_lits,
                    priority=emit.priority,
                    kind=emit.rule_kind,
                    source=prov,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=rule_id,
                        item_type="rule",
                        rule=rule,
                        pattern_id=spec.id,
                        clause_id=prov.clause_id,
                        confidence=emit.confidence,
                    )
                )
    return items


def _link_clause_exceptions(items: list[ExtractedItem], doc: Document) -> None:
    """Resolve exception_of_clause placeholders and cross-ref exception hints between extracted rules."""
    rules_by_clause: dict[str, list[Rule]] = {}
    for item in items:
        if item.rule is not None:
            rules_by_clause.setdefault(item.clause_id, []).append(item.rule)

    # 1. Resolve explicit exception_of links encoded via temporary marker or cross_refs
    clause_map: dict[str, Clause] = {c.id: c for c in doc.clauses}
    for item in items:
        rule = item.rule
        if rule is None:
            continue
        if rule.exception_of and rule.exception_of.startswith("__clause__:"):
            target_cid = rule.exception_of.split(":", 1)[1]
            targets = rules_by_clause.get(target_cid, [])
            if targets:
                rule.exception_of = targets[0].id
                if rule.head.predicate in {"policy_outcome", "apply", "apply_eligible"}:
                    rule.head = PredicateAtom(
                        predicate=targets[0].head.predicate,
                        args=rule.head.args,
                    )
                if rule.priority <= targets[0].priority:
                    rule.priority = targets[0].priority + 4
            else:
                rule.exception_of = None
            continue

        # Infer exception link when clause explicitly has a "notwithstanding" cross-ref to a rule with same head predicate
        clause = clause_map.get(item.clause_id)
        if clause is not None and rule.exception_of is None:
            for xref in clause.cross_refs:
                if xref.relation_hint == "notwithstanding" and xref.resolved:
                    for target_rule in rules_by_clause.get(xref.target_clause_id, []):
                        if target_rule.head.predicate == rule.head.predicate:
                            rule.exception_of = target_rule.id
                            if rule.priority <= target_rule.priority:
                                rule.priority = target_rule.priority + 4
                            break


_KV_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 /\-&()]{1,48}):\s+(.+)$")
_LIMIT_RE = re.compile(
    r"(?i)^(?:the\s+)?(?P<subj>[A-Za-z][A-Za-z0-9\s/\-]{1,42}?)\s+"
    r"(?:is|are|consists\s+of|shall\s+be|must\s+be)\s+"
    r"(?:(?:strictly|not)\s+)?(?:(?P<cmp>at\s+least|at\s+most|minimum\s+of|maximum\s+of|not\s+more\s+than|not\s+less\s+than|below|above|under|over|exactly)\s+)?"
    r"(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>%|marks?|questions?|pages?|days?|hours?|credits?|years?|months?|inr|rs\.?)?\b",
)
_RESTRICT_LIMIT_RE = re.compile(
    r"(?i)restrict\s+(?:your\s+)?(?P<subj>[A-Za-z][A-Za-z0-9\s/\-]{1,36}?)\s+to\s+"
    r"(?:a\s+)?(?:(?P<cmp>maximum|minimum)\s+of\s+)?(?P<num>\d[\d,]*(?:\.\d+)?)\s*(?P<unit>pages?|words?|hours?|days?|marks?)?\b"
)
_PROHIBITION_RE = re.compile(
    r"(?i)^(?P<subj>.{3,95}?)\s+(?:shall\s+not|should\s+not|must\s+not|may\s+not|cannot|can\s+not|is\s+not\s+permitted|are\s+not\s+permitted|is\s+prohibited|are\s+prohibited|is\s+forbidden)\b(?P<rest>.*)$"
)
_OBLIGATION_RE = re.compile(
    r"(?i)^(?P<subj>.{3,85}?)\s+(?:must\s+be|shall\s+be|has\s+to\s+be|have\s+to\s+be|is\s+required\s+to|are\s+required\s+to|must\s+submit)\b(?P<rest>.*)$"
)
_IF_THEN_RE = re.compile(r"(?i)^if\s+(?P<cond>.{5,120}?)\s+then\s+(?P<effect>.{5,120})\.?$")


def _slug(text: str, *, max_words: int = 7) -> str:
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    stops = {"the", "a", "an", "of", "for", "your", "their", "in", "to"}
    filtered = [t for t in tokens if t not in stops] or tokens
    return "_".join(filtered[:max_words]) or "item"


def _parse_numeric_token(raw: str) -> float | None:
    try:
        return float(raw.replace(",", "").strip())
    except ValueError:
        return None


def _extract_generic_clause_items(
    doc_id: str,
    clause: Clause,
    seq_start: int,
) -> tuple[list[ExtractedItem], bool]:
    """Extract universal key-value, numeric limit, prohibition, obligation, or statement items (zero NLP)."""
    text = clause.text.strip()
    if len(text) < 4:
        return [], False

    items: list[ExtractedItem] = []
    seq = seq_start
    safe_cid = re.sub(r"[^A-Za-z0-9_]", "_", clause.id)
    prov = Provenance(
        doc_id=doc_id,
        page=clause.page,
        clause_id=clause.id,
        span_text=text,
    )
    structured_match = False
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 4] or [
        text
    ]

    for sent in sentences:
        sent_prov = Provenance(
            doc_id=doc_id,
            page=clause.page,
            clause_id=clause.id,
            span_text=sent,
        )
        sent_matched = False

        # 1. Explicit Key: Value pairs (e.g., "Submission Date: 20th Nov 2026")
        if m_kv := _KV_RE.match(sent):
            key_raw, val_raw = m_kv.group(1).strip(), m_kv.group(2).strip().rstrip(".")
            if len(key_raw.split()) <= 7 and 0 < len(val_raw) <= 120:
                seq += 1
                fid = f"FG_{doc_id}_{safe_cid}_{seq}"
                key_slug = _slug(key_raw)
                fact = Fact(
                    id=fid,
                    predicate="document_property",
                    args=[Atom(key_slug), Str(val_raw)],
                    truth="true",
                    source=sent_prov,
                    confidence=0.92,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fid,
                        item_type="fact",
                        fact=fact,
                        pattern_id="gen_universal_key_value",
                        clause_id=clause.id,
                        confidence=0.92,
                    )
                )
                sent_matched = True

        # 2. Restrict-to / numeric limit statements ("Maximum marks is 15.", "Restrict your report to a maximum of 6 pages.")
        m_lim = _RESTRICT_LIMIT_RE.search(sent) or _LIMIT_RE.match(sent)
        if m_lim:
            subj = _slug(m_lim.group("subj"))
            val = _parse_numeric_token(m_lim.group("num"))
            unit = (m_lim.group("unit") or "").strip().lower() or None
            cmp_raw = (m_lim.group("cmp") or "").lower()
            op = (
                "<="
                if any(
                    w in cmp_raw or w in sent.lower()
                    for w in ("maximum", "at most", "restrict", "not more than")
                )
                else ">="
                if any(
                    w in cmp_raw or w in sent.lower()
                    for w in ("minimum", "at least", "not less than")
                )
                else "=="
            )
            if val is not None and subj != "item":
                seq += 1
                fid = f"FG_{doc_id}_{safe_cid}_{seq}"
                fact = Fact(
                    id=fid,
                    predicate="numeric_limit",
                    args=[Atom(subj), Atom(op), Num(val, unit)],
                    truth="true",
                    source=sent_prov,
                    confidence=0.90,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fid,
                        item_type="fact",
                        fact=fact,
                        pattern_id="gen_universal_numeric_limit",
                        clause_id=clause.id,
                        confidence=0.90,
                    )
                )
                sent_matched = True

        # 3. Prohibitions ("NLP and RAG techniques should not be used.", "Submission after the due date is not permitted.")
        if m_pro := _PROHIBITION_RE.match(sent):
            subj_slug = _slug(m_pro.group("subj"))
            seq += 1
            fid = f"F_{doc_id}_{safe_cid}_{seq}"
            fact = Fact(
                id=fid,
                predicate="prohibited_action",
                args=[Atom(subj_slug), Str(sent)],
                truth="true",
                source=sent_prov,
                confidence=0.90,
                origin="extracted",
            )
            items.append(
                ExtractedItem(
                    id=fid,
                    item_type="fact",
                    fact=fact,
                    pattern_id="gen_universal_prohibition",
                    clause_id=clause.id,
                    confidence=0.90,
                )
            )
            sent_matched = True

        # 4. General IF ... THEN / conditional rule or Obligation
        if m_cond := _IF_THEN_RE.match(sent):
            cond_slug = _slug(m_cond.group("cond"), max_words=5)
            eff_slug = _slug(m_cond.group("effect"), max_words=5)
            if cond_slug != eff_slug:
                seq += 1
                rid = f"RG_{doc_id}_{safe_cid}_{seq}"
                rule = Rule(
                    id=rid,
                    head=PredicateAtom(predicate=eff_slug, args=[Atom("applicable"), Atom("yes")]),
                    body=[
                        PosLiteral(
                            atom=PredicateAtom(predicate=cond_slug, args=[Atom("applicable")])
                        )
                    ],
                    priority=5,
                    kind="defeasible",
                    source=sent_prov,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=rid,
                        item_type="rule",
                        rule=rule,
                        pattern_id="gen_universal_conditional",
                        clause_id=clause.id,
                        confidence=0.84,
                    )
                )
                sent_matched = True
        elif (m_obl := _OBLIGATION_RE.match(sent)) and not sent_matched:
            subj_slug = _slug(m_obl.group("subj"))
            seq += 1
            fid = f"F_{doc_id}_{safe_cid}_{seq}"
            fact = Fact(
                id=fid,
                predicate="mandatory_rule",
                args=[Atom(subj_slug), Str(sent)],
                truth="true",
                source=sent_prov,
                confidence=0.86,
                origin="extracted",
            )
            items.append(
                ExtractedItem(
                    id=fid,
                    item_type="fact",
                    fact=fact,
                    pattern_id="gen_universal_obligation",
                    clause_id=clause.id,
                    confidence=0.86,
                )
            )
            sent_matched = True

        if sent_matched:
            structured_match = True

    # 5. Substantive narrative fallback so every uploaded clause is deterministically queryable via KB
    if not structured_match and len(text) >= 18:
        seq += 1
        fid = f"F_{doc_id}_{safe_cid}_{seq}"
        topic_slug = _slug(text, max_words=5)
        fact = Fact(
            id=fid,
            predicate="clause_statement",
            args=[Atom(topic_slug), Str(text)],
            truth="true",
            source=prov,
            confidence=0.82,
            origin="extracted",
        )
        items.append(
            ExtractedItem(
                id=fid,
                item_type="fact",
                fact=fact,
                pattern_id="gen_clause_statement",
                clause_id=clause.id,
                confidence=0.82,
            )
        )

    return items, structured_match


def _looks_like_kv_row(cells: list[str], hdrs: list[str]) -> bool:
    """Return True if a 2-col or 4-col header row itself holds Key-Value metadata rather than column names."""
    non_empty = [c for c in cells if c]
    if len(non_empty) == 2 and not any(
        w in non_empty[0].lower() for w in ("column", "header", "section", "metric", "item", "sl")
    ):
        return True
    if len(cells) == 4 and all(cells):
        # e.g. ['Course Code', 'AID201A', 'Course Title', 'Artificial Intelligence']
        # vs column headers like ['Section', 'Component', 'Max Marks', 'Weight']
        c1 = cells[1]
        if any(ch.isdigit() for ch in c1) or c1.isupper() or len(c1) >= 18:
            return True
    return len(non_empty) == 2 and hdrs == cells


def _extract_generic_table_items(
    doc_id: str,
    table: Table,
    counter_start: int,
    *,
    clause_texts: dict[str, str] | None = None,
) -> list[ExtractedItem]:
    """Extract facts and bracket rules from arbitrary tables when no domain TablePatternSpec matched."""
    items: list[ExtractedItem] = []
    seq = counter_start
    seen_pairs: set[tuple[str, str]] = set()
    hdrs = [h.strip() for h in table.headers]
    non_empty_hdrs = [h for h in hdrs if h]

    use_row_cids = True
    if table.clause_id and clause_texts is not None:
        ct = clause_texts.get(table.clause_id, "").lower()
        if "table" in ct or "tier" in ct or "schedule" in ct or "slab" in ct or "grade" in ct:
            use_row_cids = False

    candidate_rows: list[list[str]] = []
    if non_empty_hdrs and _looks_like_kv_row(hdrs, hdrs):
        candidate_rows.append(hdrs)
    candidate_rows.extend(table.rows)

    for r_idx, row in enumerate(candidate_rows):
        cells = [c.strip() for c in row]
        non_empty = [c for c in cells if c]
        if len(non_empty) < 2:
            continue
        row_cid = f"{table.id}_r{r_idx}" if (use_row_cids or not table.clause_id) else table.clause_id
        prov = Provenance(
            doc_id=doc_id,
            page=table.page,
            clause_id=row_cid,
            span_text=" | ".join(non_empty),
        )

        # Case A: Clean 4-col key-value row (e.g., two adjacent Field -> Value pairs)
        # or 2-col Key -> Value row
        is_key_val_shape = len(non_empty) == 2 or (
            len(cells) == 4
            and len(non_empty) == 4
            and _parse_numeric_token(cells[0]) is None
            and _parse_numeric_token(cells[2]) is None
            and len(cells[0]) > 2
        )
        if is_key_val_shape and (len(non_empty_hdrs) <= 1 or len(cells) >= 4):
            # Look at raw adjacent non-empty pairs or 0->1, 2->3 when 4 cells
            pairs: list[tuple[str, str]] = []
            if len(cells) == 4 and cells[0] and cells[1] and not cells[2] and not cells[3]:
                pairs.append((cells[0], cells[1]))
            elif len(cells) == 4 and cells[0] and cells[1] and cells[2] and cells[3]:
                pairs.append((cells[0], cells[1]))
                pairs.append((cells[2], cells[3]))
            elif len(non_empty) == 2:
                pairs.append((non_empty[0], non_empty[1]))

            emitted_kv = False
            for k_raw, v_raw in pairs:
                if len(k_raw) > 65 or k_raw.lower() in {"sections", "marking scheme", "remarks"}:
                    continue
                k_slug = _slug(k_raw)
                if (k_slug, v_raw) in seen_pairs:
                    continue
                seen_pairs.add((k_slug, v_raw))
                seq += 1
                fid = f"FG_{doc_id}_{table.id}_kv{r_idx}_{seq}"
                fact = Fact(
                    id=fid,
                    predicate="document_property",
                    args=[Atom(k_slug), Str(v_raw)],
                    truth="true",
                    source=prov,
                    confidence=0.90,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fid,
                        item_type="fact",
                        fact=fact,
                        pattern_id="gen_table_kv",
                        clause_id=prov.clause_id,
                        confidence=0.90,
                    )
                )
                emitted_kv = True
            if emitted_kv:
                continue

        # Case B: Numeric range bracket rows (e.g., ['90-100', 'A', '10'] or ['100,001 - 500,000', ...])
        first_ranges = extract_ranges(cells[0]) if cells else []
        if first_ranges and len(non_empty) >= 2 and non_empty_hdrs:
            r0 = first_ranges[0]
            cond_hdr_clean = re.sub(r"\([^)]*\)", "", non_empty_hdrs[0]).strip()
            cond_pred = _slug(cond_hdr_clean or non_empty_hdrs[0], max_words=4)
            emitted_b = False
            for out_col_idx in range(1, len(cells)):
                out_val = cells[out_col_idx]
                if not out_val:
                    continue
                head_hdr = (
                    hdrs[out_col_idx]
                    if out_col_idx < len(hdrs) and hdrs[out_col_idx]
                    else (
                        non_empty_hdrs[out_col_idx]
                        if out_col_idx < len(non_empty_hdrs)
                        else f"bracket_value_{out_col_idx}"
                    )
                )
                head_pred = _slug(head_hdr, max_words=4)
                out_nums = [n for n in extract_numbers(out_val) if not n.is_ordinal]
                head_arg: AtomTerm | NumTerm | StrTerm
                if len(out_nums) == 1 and re.fullmatch(
                    r"(?:INR|Rs\.?)?\s*-?\d[\d,]*(?:\.\d+)?\s*(?:%|percent|days?|months?|years?|hours?|marks?|credits?|inr|rs\.?)?",
                    out_val.strip(),
                    re.I,
                ):
                    head_arg = Num(out_nums[0].value, out_nums[0].unit)
                else:
                    out_num = _parse_numeric_token(out_val)
                    head_arg = Num(out_num) if out_num is not None else Str(out_val)
                seq += 1
                rid = f"RG_{doc_id}_{table.id}_rng{r_idx}_c{out_col_idx}_{seq}"
                rule = Rule(
                    id=rid,
                    head=PredicateAtom(predicate=head_pred, args=[Var("S"), head_arg]),
                    body=[
                        PosLiteral(atom=PredicateAtom(predicate=cond_pred, args=[Var("S"), Var("V")])),
                        BetweenLiteral(
                            value=Var("V"),
                            low=Num(r0.low, r0.unit),
                            high=Num(r0.high, r0.unit),
                        ),
                    ],
                    priority=5,
                    kind="defeasible",
                    source=prov,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=rid,
                        item_type="rule",
                        rule=rule,
                        pattern_id="gen_table_range_rule",
                        clause_id=prov.clause_id,
                        confidence=0.90,
                    )
                )
                emitted_b = True
            if emitted_b:
                continue

        # Case C: Multi-column tabular/rubric rows (e.g., ['A', 'Description', '3'])
        row_label = max(non_empty, key=len)
        numeric_vals = [
            c for c in non_empty if c != row_label and _parse_numeric_token(c) is not None
        ]
        if numeric_vals:
            val_num = _parse_numeric_token(numeric_vals[0])
            assert val_num is not None
            k_slug = _slug(row_label, max_words=8)
            if (k_slug, numeric_vals[0]) not in seen_pairs:
                seen_pairs.add((k_slug, numeric_vals[0]))
                seq += 1
                fid = f"FG_{doc_id}_{table.id}_row{r_idx}_{seq}"
                tbl_slug = _slug(
                    table.title or non_empty_hdrs[0] if non_empty_hdrs else "table", max_words=4
                )
                fact = Fact(
                    id=fid,
                    predicate="table_fact",
                    args=[Atom(tbl_slug), Atom(k_slug), Num(val_num)],
                    truth="true",
                    source=prov,
                    confidence=0.89,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fid,
                        item_type="fact",
                        fact=fact,
                        pattern_id="gen_table_row",
                        clause_id=prov.clause_id,
                        confidence=0.89,
                    )
                )

    return items


def extract_document(
    doc: Document,
    patterns: Sequence[PatternSpec],
    ontology: Ontology | None = None,
    table_patterns: Sequence[TablePatternSpec] = (),
    *,
    use_universal: bool = True,
) -> ExtractionReport:
    """Extract facts and rules with provenance from an ingested Document using declarative patterns."""
    compiled = [CompiledPattern(spec) for spec in patterns]
    items: list[ExtractedItem] = []
    matched_clause_ids: set[str] = set()
    warnings: list[str] = []
    seq = 0
    gen_seq = 0

    for clause in doc.clauses:
        if clause.kind == "heading":
            continue
        raw_hits: list[tuple[CompiledPattern, PatternMatch]] = []
        for cp in compiled:
            for m in cp.match_all(clause.text):
                raw_hits.append((cp, m))
        resolved_hits = _resolve_span_overlaps(raw_hits)
        if resolved_hits:
            matched_clause_ids.add(clause.id)

        for cp, m in resolved_hits:
            seq += 1
            emit = cp.spec.emit
            span_text = clause.text[m.start : m.end].strip()
            prov = Provenance(
                doc_id=doc.id,
                page=clause.page,
                clause_id=clause.id,
                span_text=span_text,
            )
            head_atom = build_predicate_atom(emit.head, m.captures, ontology)
            safe_cid = re.sub(r"[^A-Za-z0-9_]", "_", clause.id)

            if emit.kind == "fact":
                fid = f"F_{doc.id}_{safe_cid}_{seq}"
                fact = Fact(
                    id=fid,
                    predicate=head_atom.predicate,
                    args=head_atom.args,
                    truth=emit.truth,
                    source=prov,
                    confidence=emit.confidence,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=fid,
                        item_type="fact",
                        fact=fact,
                        pattern_id=cp.spec.id,
                        clause_id=clause.id,
                        confidence=emit.confidence,
                    )
                )
            else:
                body_lits = build_body_literals(emit.body, m.captures, ontology)
                exc_target: str | None = None
                if emit.exception_of_clause:
                    target_cid = resolve_template_str(
                        emit.exception_of_clause, m.captures, ontology
                    )
                    if target_cid:
                        exc_target = f"__clause__:{target_cid}"
                rid = f"R_{doc.id}_{safe_cid}_{seq}"
                rule = Rule(
                    id=rid,
                    head=head_atom,
                    body=body_lits,
                    priority=emit.priority,
                    exception_of=exc_target,
                    kind=emit.rule_kind,
                    source=prov,
                    origin="extracted",
                )
                items.append(
                    ExtractedItem(
                        id=rid,
                        item_type="rule",
                        rule=rule,
                        pattern_id=cp.spec.id,
                        clause_id=clause.id,
                        confidence=emit.confidence,
                    )
                )

        if not resolved_hits and use_universal:
            from clausio.extract.universal import compile_universal_clause

            u_draft = compile_universal_clause(doc.id, clause, gen_seq, ontology)
            u_emitted = False
            for f in u_draft.facts:
                gen_seq += 1
                items.append(
                    ExtractedItem(
                        id=f.id,
                        item_type="fact",
                        fact=f,
                        pattern_id=u_draft.pattern_id or "universal_fact",
                        clause_id=clause.id,
                        confidence=f.confidence,
                    )
                )
                u_emitted = True
            for r in u_draft.rules:
                gen_seq += 1
                items.append(
                    ExtractedItem(
                        id=r.id,
                        item_type="rule",
                        rule=r,
                        pattern_id=u_draft.pattern_id or "universal_rule",
                        clause_id=clause.id,
                        confidence=u_draft.confidence,
                    )
                )
                u_emitted = True
            if u_draft.rules or any(f.predicate != "clause_statement" for f in u_draft.facts):
                matched_clause_ids.add(clause.id)

            if not u_emitted:
                g_items, g_structured = _extract_generic_clause_items(doc.id, clause, gen_seq)
                if g_items:
                    gen_seq += len(g_items)
                    items.extend(g_items)
                    if g_structured:
                        matched_clause_ids.add(clause.id)

    clause_text_map = {c.id: c.text for c in doc.clauses}
    table_items_count = 0
    for tbl in doc.tables:
        t_items = _extract_from_table(doc.id, tbl, table_patterns, ontology, seq)
        is_generic_tbl = False
        if not t_items and use_universal:
            t_items = _extract_generic_table_items(
                doc.id, tbl, gen_seq, clause_texts=clause_text_map
            )
            is_generic_tbl = bool(t_items)
        if t_items:
            if is_generic_tbl:
                gen_seq += len(t_items)
            else:
                seq += len(t_items)
            table_items_count += len(t_items)
            items.extend(t_items)
            if tbl.clause_id:
                matched_clause_ids.add(tbl.clause_id)

    _link_clause_exceptions(items, doc)

    coverage = compute_coverage(doc, matched_clause_ids)
    facts_count = sum(1 for it in items if it.item_type == "fact")
    rules_count = sum(1 for it in items if it.item_type == "rule")

    return ExtractionReport(
        doc_id=doc.id,
        total_clauses=len(doc.clauses),
        matched_clauses=len(matched_clause_ids),
        table_items_count=table_items_count,
        facts_count=facts_count,
        rules_count=rules_count,
        items=items,
        coverage=coverage,
        warnings=warnings,
    )


def populate_kb_from_items(store: KBStore, items: Sequence[ExtractedItem]) -> None:
    """Load non-rejected, non-draft ExtractedItems into a KBStore and register dynamic Concept metadata."""
    facts: list[Fact] = []
    rules: list[Rule] = []
    for item in items:
        if item.status == "rejected":
            continue
        if item.pattern_id == "universal_draft" and item.status == "pending":
            continue
        if item.fact is not None:
            facts.append(item.fact)
        elif item.rule is not None:
            rules.append(item.rule)
    store.load_bulk(facts=facts, rules=rules, actor="extractor")

    # Dynamically register concepts for extracted predicates/topics (strictly derived from document)
    for f in facts:
        topic_id = f.predicate
        if (
            f.predicate
            in {
                "document_property",
                "numeric_limit",
                "table_fact",
                "prohibited_action",
                "mandatory_rule",
            }
            and f.args
            and isinstance(f.args[0], AtomTerm)
        ):
            topic_id = f.args[0].value
        elif f.predicate == "clause_statement":
            continue
        if topic_id and topic_id not in store.concepts:
            vtype: Literal["numeric", "string"] = (
                "numeric" if any(isinstance(a, NumTerm) for a in f.args) else "string"
            )
            store.concepts[topic_id] = Concept(
                id=topic_id,
                label=topic_id.replace("_", " ").title(),
                predicate=f.predicate,
                value_type=vtype,
                askable=(
                    vtype == "numeric" or f.predicate in {"prohibited_action", "mandatory_rule"}
                ),
            )
    for r in rules:
        pred = r.head.predicate
        if pred and pred not in store.concepts:
            store.concepts[pred] = Concept(
                id=pred,
                label=pred.replace("_", " ").title(),
                predicate=pred,
                value_type="string",
                askable=False,
            )
