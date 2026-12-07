"""Hierarchical clause tree construction and cross-reference resolution."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from clausio.ingest.tables import Table

_MULTI_NUM_RE = re.compile(r"^(\d+(?:\.\d+)+)\s+(.*)$")
_TOP_NUM_RE = re.compile(r"^(\d+)\.\s+(.*)$")
_PAREN_ALPHA_RE = re.compile(r"^(\([a-z]{1,3}\))\s+(.*)$")
_PAREN_ROMAN_RE = re.compile(r"^(\((?:i|ii|iii|iv|v|vi|vii|viii|ix|x)\))\s+(.*)$", re.IGNORECASE)
_BULLET_RE = re.compile(r"^(?:[-•*]|\u2022)\s+(.*)$")

_XREF_GROUP_RE = re.compile(
    r"(?:(?P<qualifier>(?i:subject\s+to|notwithstanding|pursuant\s+to|under|as\s+defined\s+in|see|per))\s+)?"
    r"(?:(?P<doc_hint>[A-Z][A-Za-z&/-]+(?:\s+(?:of|and|&|for|[A-Z][A-Za-z&/-]+)){0,4}\s+(?i:Policy|Regulations|Handbook|Manual|Act|Code|Rules|Guidelines))\s+)?"
    r"(?P<kind>(?i:Clauses?|Sections?|Rules?|Articles?|Paragraphs?|Para))\s+"
    r"(?P<ids>\d+(?:\.\d+)*(?:\([a-z0-9]+\))?"
    r"(?:\s*(?:,|and|or)\s*\d+(?:\.\d+)*(?:\([a-z0-9]+\))?)*)"
)
_SINGLE_ID_RE = re.compile(r"\d+(?:\.\d+)*(?:\([a-z0-9]+\))?", re.IGNORECASE)


class CrossRef(BaseModel):
    """Cross-reference from one clause to another clause or external document."""

    target_clause_id: str
    raw_text: str
    relation_hint: str = "reference"
    resolved: bool = False
    target_exists: bool = False
    external_doc_hint: str | None = None


class Clause(BaseModel):
    """A single structural clause, heading, or bullet item in a document."""

    id: str
    label: str = ""
    title: str | None = None
    text: str
    raw_text: str
    page: int
    level: int
    parent_id: str | None = None
    children: list[str] = Field(default_factory=list)
    section_title: str | None = None
    kind: Literal["heading", "clause", "bullet", "paragraph"] = "clause"
    cross_refs: list[CrossRef] = Field(default_factory=list)
    table_ids: list[str] = Field(default_factory=list)
    y_top: float = Field(default=0.0, exclude=True)


class IngestWarning(BaseModel):
    """Non-fatal warning emitted during document ingestion."""

    page: int | None = None
    code: str
    message: str


class Document(BaseModel):
    """Unified parsed representation of an ingested regulatory/policy document."""

    id: str
    title: str
    source_path: str
    pages: int
    clauses: list[Clause] = Field(default_factory=list)
    tables: list[Table] = Field(default_factory=list)
    warnings: list[IngestWarning] = Field(default_factory=list)

    def get_clause(self, clause_id: str) -> Clause | None:
        """Return a clause by exact ID, or None if not found."""
        for clause in self.clauses:
            if clause.id == clause_id:
                return clause
        return None

    def cross_ref_stats(self) -> tuple[int, int]:
        """Return (resolved_internal_count, total_internal_count)."""
        total = 0
        resolved = 0
        for clause in self.clauses:
            for xref in clause.cross_refs:
                if xref.external_doc_hint is not None:
                    continue
                total += 1
                if xref.resolved:
                    resolved += 1
        return resolved, total


@dataclass
class RawBlock:
    """Format-neutral raw text block prior to clause tree assembly."""

    text: str
    page: int = 1
    y_top: float = 0.0
    is_heading_style: bool = False
    heading_level: int | None = None
    font_size: float | None = None
    is_bold: bool = False
    indent: float = 0.0
    attached_table_ids: list[str] = field(default_factory=list)


def _normalize_relation_hint(qualifier: str | None) -> str:
    if not qualifier:
        return "reference"
    q = re.sub(r"\s+", "_", qualifier.strip().lower())
    return q


def extract_cross_refs(text: str) -> list[CrossRef]:
    """Extract structured cross-reference mentions from clause text."""
    refs: list[CrossRef] = []
    seen: set[tuple[str, str]] = set()
    for match in _XREF_GROUP_RE.finditer(text):
        qualifier = match.group("qualifier")
        doc_hint_raw = match.group("doc_hint")
        doc_hint: str | None = None
        if doc_hint_raw:
            cleaned_hint = doc_hint_raw.strip()
            # Filter false-positive capitalized prepositions/words immediately preceding "Clause"
            if cleaned_hint.lower() not in {
                "the",
                "a",
                "an",
                "this",
                "that",
                "in",
                "under",
                "to",
                "of",
                "by",
                "from",
                "with",
                "and",
                "or",
                "for",
                "if",
                "when",
                "unless",
                "notwithstanding",
                "pursuant",
                "subject",
                "see",
                "per",
                "defined",
            }:
                doc_hint = cleaned_hint
        relation = _normalize_relation_hint(qualifier)
        ids_str = match.group("ids")
        for id_m in _SINGLE_ID_RE.finditer(ids_str):
            cid = id_m.group(0)
            key = (cid, doc_hint or "")
            if key in seen:
                continue
            seen.add(key)
            refs.append(
                CrossRef(
                    target_clause_id=cid,
                    raw_text=match.group(0).strip(),
                    relation_hint=relation,
                    resolved=False,
                    target_exists=False,
                    external_doc_hint=doc_hint,
                )
            )
    return refs


def resolve_cross_references(clauses: list[Clause]) -> None:
    """Resolve internal cross-references against all clause IDs in the document."""
    known_ids = {c.id for c in clauses}
    # Also map trailing local labels like "(a)" when unique or via parent lookup
    by_label: dict[str, list[str]] = {}
    for c in clauses:
        if c.label:
            by_label.setdefault(c.label, []).append(c.id)

    for clause in clauses:
        for xref in clause.cross_refs:
            if xref.external_doc_hint is not None:
                continue
            target = xref.target_clause_id
            if target in known_ids:
                xref.resolved = True
                xref.target_exists = True
            elif target in by_label and len(by_label[target]) == 1:
                xref.target_clause_id = by_label[target][0]
                xref.resolved = True
                xref.target_exists = True
            else:
                # Fallback: e.g. "4(b)" might match "4.1(b)" if unambiguous? Keep strict unless exact.
                xref.resolved = False
                xref.target_exists = False


def _find_dotted_parent(cid: str, clause_map: dict[str, Clause]) -> str | None:
    parts = cid.split(".")
    for cut in range(len(parts) - 1, 0, -1):
        cand = ".".join(parts[:cut])
        if cand in clause_map:
            return cand
    return None


def build_clause_tree(
    doc_id: str,
    title: str,
    source_path: str,
    pages: int,
    blocks: list[RawBlock],
    tables: list[Table],
    warnings: list[IngestWarning] | None = None,
) -> Document:
    """Build a hierarchical Clause tree from ordered RawBlocks and link Tables."""
    clauses: list[Clause] = []
    clause_map: dict[str, Clause] = {}
    current_section_title: str | None = None
    last_clause: Clause | None = None
    last_non_bullet_clause: Clause | None = None
    last_numbered_clause: Clause | None = None
    synthetic_counter = 0
    bullet_counters: dict[str, int] = {}

    def register_clause(clause: Clause) -> None:
        nonlocal last_clause, last_non_bullet_clause, last_numbered_clause
        clauses.append(clause)
        clause_map[clause.id] = clause
        if clause.parent_id and clause.parent_id in clause_map:
            parent = clause_map[clause.parent_id]
            if clause.id not in parent.children:
                parent.children.append(clause.id)
        last_clause = clause
        if clause.kind != "bullet":
            last_non_bullet_clause = clause
        if clause.kind in {"heading", "clause"} and not clause.id.startswith("p_"):
            last_numbered_clause = clause

    for block in blocks:
        # Strip private-use icon/Wingdings glyphs cleanly before structuring
        cleaned = re.sub(r"[\uf000-\uf8ff]+", " ", block.text)
        text = re.sub(r"\s+", " ", cleaned).strip()
        if not text or not re.search(r"[A-Za-z0-9]", text):
            continue

        # 1. Multi-level dotted numbering: 1.1, 1.2.3, etc.
        if m := _MULTI_NUM_RE.match(text):
            cid = m.group(1)
            body = m.group(2).strip()
            if cid in clause_map:
                # Duplicate ID guard: make unique suffix while keeping clean tree
                synthetic_counter += 1
                cid = f"{cid}_{synthetic_counter}"
            parent_id = _find_dotted_parent(cid, clause_map)
            level = cid.count(".") + 1
            is_heading = block.is_heading_style or (
                block.heading_level is not None and block.heading_level <= 3
            )
            if is_heading:
                current_section_title = body
            clause = Clause(
                id=cid,
                label=cid,
                title=body if is_heading else None,
                text=body,
                raw_text=text,
                page=block.page,
                level=level,
                parent_id=parent_id,
                section_title=current_section_title,
                kind="heading" if is_heading else "clause",
                y_top=block.y_top,
            )
            register_clause(clause)
            continue

        # 2. Top-level numbered heading/clause: "1. Scope and Definitions"
        if m := _TOP_NUM_RE.match(text):
            cid = m.group(1)
            body = m.group(2).strip()
            if cid in clause_map:
                synthetic_counter += 1
                cid = f"{cid}_{synthetic_counter}"
            is_heading = (
                block.is_heading_style
                or block.is_bold
                or (block.font_size is not None and block.font_size >= 11.5)
                or len(body.split()) <= 10
            )
            if is_heading:
                current_section_title = body
            clause = Clause(
                id=cid,
                label=cid,
                title=body if is_heading else None,
                text=body,
                raw_text=text,
                page=block.page,
                level=1,
                parent_id=None,
                section_title=current_section_title,
                kind="heading" if is_heading else "clause",
                y_top=block.y_top,
            )
            register_clause(clause)
            continue

        # 3. Parenthesized sub-clauses: (a), (b), (i), (ii)
        paren_match = _PAREN_ROMAN_RE.match(text) or _PAREN_ALPHA_RE.match(text)
        if paren_match:
            local_lbl = paren_match.group(1).lower()
            body = paren_match.group(2).strip()
            parent = last_numbered_clause
            # Avoid chaining (b) under 3.3(a): attach (b) under 3.3 if parent already ends with (...)
            if parent is not None and parent.id.endswith(")") and parent.parent_id:
                parent_obj = clause_map.get(parent.parent_id)
                if parent_obj is not None:
                    parent = parent_obj
            if parent is not None:
                cid = f"{parent.id}{local_lbl}"
                parent_id = parent.id
                level = parent.level + 1
            else:
                synthetic_counter += 1
                cid = f"sub_{synthetic_counter}{local_lbl}"
                parent_id = None
                level = 2
            clause = Clause(
                id=cid,
                label=local_lbl,
                text=body,
                raw_text=text,
                page=block.page,
                level=level,
                parent_id=parent_id,
                section_title=current_section_title,
                kind="clause",
                y_top=block.y_top,
            )
            register_clause(clause)
            continue

        # 4. Bullet items
        if m := _BULLET_RE.match(text):
            body = m.group(1).strip()
            parent = last_non_bullet_clause
            parent_id = parent.id if parent else None
            key = parent_id or "root"
            bullet_counters[key] = bullet_counters.get(key, 0) + 1
            cid = f"{key}.b{bullet_counters[key]}"
            clause = Clause(
                id=cid,
                label="-",
                text=body,
                raw_text=text,
                page=block.page,
                level=(parent.level + 1) if parent else 1,
                parent_id=parent_id,
                section_title=current_section_title,
                kind="bullet",
                y_top=block.y_top,
            )
            register_clause(clause)
            continue

        # 5. Explicit unnumbered heading (by style or large font)
        if block.is_heading_style or (block.heading_level is not None):
            current_section_title = text
            synthetic_counter += 1
            cid = f"sec_{synthetic_counter}"
            clause = Clause(
                id=cid,
                label=cid,
                title=text,
                text=text,
                raw_text=text,
                page=block.page,
                level=block.heading_level or 1,
                parent_id=None,
                section_title=current_section_title,
                kind="heading",
                y_top=block.y_top,
            )
            register_clause(clause)
            continue

        # 6. Multi-line continuation of the active clause (e.g., wrapped lines in PDF/TXT)
        if last_clause is not None and last_clause.kind in {"clause", "bullet"}:
            last_clause.text = f"{last_clause.text} {text}".strip()
            last_clause.raw_text = f"{last_clause.raw_text} {text}".strip()
            continue

        # 7. Standalone paragraph before any numbered clause
        synthetic_counter += 1
        cid = f"p_{synthetic_counter}"
        clause = Clause(
            id=cid,
            label=cid,
            text=text,
            raw_text=text,
            page=block.page,
            level=1,
            parent_id=None,
            section_title=current_section_title,
            kind="paragraph",
            y_top=block.y_top,
        )
        register_clause(clause)

    # Extract and resolve cross-references after all clause texts are complete
    for clause in clauses:
        clause.cross_refs = extract_cross_refs(clause.text)
    resolve_cross_references(clauses)

    # Link tables to clauses
    for tbl in tables:
        if tbl.clause_id and tbl.clause_id in clause_map:
            c = clause_map[tbl.clause_id]
            if tbl.id not in c.table_ids:
                c.table_ids.append(tbl.id)
        else:
            # Find nearest preceding clause on same or earlier page
            candidate: Clause | None = None
            for c in clauses:
                if c.page < tbl.page or (c.page == tbl.page and c.y_top <= tbl.y_top):
                    candidate = c
            if candidate is None and clauses:
                candidate = clauses[0]
            if candidate is not None:
                tbl.clause_id = candidate.id
                if tbl.id not in candidate.table_ids:
                    candidate.table_ids.append(tbl.id)

    return Document(
        id=doc_id,
        title=title,
        source_path=source_path,
        pages=max(pages, 1),
        clauses=clauses,
        tables=tables,
        warnings=warnings or [],
    )
