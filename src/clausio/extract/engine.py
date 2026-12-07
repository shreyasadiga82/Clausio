"""Domain-agnostic extraction engine converting ingested Documents into KB Facts and Rules."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Literal

from pydantic import BaseModel, Field

from clausio.extract.coverage import CoverageReport, compute_coverage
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
from clausio.kb.schema import Fact, Provenance, Rule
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


def extract_document(
    doc: Document,
    patterns: Sequence[PatternSpec],
    ontology: Ontology | None = None,
    table_patterns: Sequence[TablePatternSpec] = (),
) -> ExtractionReport:
    """Extract facts and rules with provenance from an ingested Document using declarative patterns."""
    compiled = [CompiledPattern(spec) for spec in patterns]
    items: list[ExtractedItem] = []
    matched_clause_ids: set[str] = set()
    warnings: list[str] = []
    seq = 0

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

    table_items_count = 0
    for tbl in doc.tables:
        t_items = _extract_from_table(doc.id, tbl, table_patterns, ontology, seq)
        if t_items:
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
    """Load non-rejected ExtractedItems into a KBStore."""
    facts: list[Fact] = []
    rules: list[Rule] = []
    for item in items:
        if item.status == "rejected":
            continue
        if item.fact is not None:
            facts.append(item.fact)
        elif item.rule is not None:
            rules.append(item.rule)
    store.load_bulk(facts=facts, rules=rules, actor="extractor")
