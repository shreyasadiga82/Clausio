"""Unified DOCX, PDF, and TXT document ingestion reader."""

from __future__ import annotations

import re
from collections import Counter
from pathlib import Path
from typing import Any

import pdfplumber
from docx import Document as DocxDocument
from docx.oxml.table import CT_Tbl
from docx.oxml.text.paragraph import CT_P
from docx.table import Table as DocxTable
from docx.text.paragraph import Paragraph as DocxParagraph

from clausio.ingest.structure import Document, IngestWarning, RawBlock, build_clause_tree
from clausio.ingest.tables import (
    Table,
    build_table,
    extract_docx_table,
    extract_markdown_tables,
    normalize_pdf_grid,
)

_PAGE_FOOTER_RE = re.compile(r"^Page\s+\d+(?:\s+of\s+\d+)?$", re.IGNORECASE)
_MD_HEADING_RE = re.compile(r"^(#{1,6})\s+(.*)$")


def _paragraph_has_page_break(para_el: Any) -> bool:
    """Detect explicit page breaks or rendered page breaks inside a DOCX paragraph XML."""
    ns = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
    return any(br.get(f"{ns}type") == "page" for br in para_el.iter(f"{ns}br"))


def _read_docx(path: Path, doc_id: str) -> Document:
    """Read a DOCX file preserving clause/table order and page breaks."""
    docx_doc = DocxDocument(str(path))
    blocks: list[RawBlock] = []
    tables: list[Table] = []
    warnings: list[IngestWarning] = []

    current_page = 1
    title: str | None = None
    last_clause_hint: str | None = None
    table_counter = 0

    for child in docx_doc.element.body:
        if isinstance(child, CT_P):
            if _paragraph_has_page_break(child):
                current_page += 1
            para = DocxParagraph(child, docx_doc)
            text = re.sub(r"\s+", " ", para.text).strip()
            if not text:
                continue

            style_name = para.style.name if para.style is not None else ""
            is_title = style_name.lower() == "title"
            heading_level: int | None = None
            if style_name.lower().startswith("heading"):
                parts = style_name.split()
                heading_level = int(parts[-1]) if len(parts) > 1 and parts[-1].isdigit() else 1

            if (is_title or heading_level == 0) and title is None:
                title = text
                continue
            if title is None and not blocks and heading_level == 1:
                title = text

            is_bold = any(run.bold for run in para.runs if run.text.strip())
            if m := re.match(r"^(\d+(?:\.\d+)*)\b", text):
                last_clause_hint = m.group(1)

            blocks.append(
                RawBlock(
                    text=text,
                    page=current_page,
                    y_top=float(len(blocks)),
                    is_heading_style=(heading_level is not None and heading_level > 0),
                    heading_level=heading_level,
                    is_bold=is_bold,
                )
            )
        elif isinstance(child, CT_Tbl):
            table_counter += 1
            tbl = DocxTable(child, docx_doc)
            extracted = extract_docx_table(
                tbl,
                table_id=f"table_{table_counter}",
                page=current_page,
                clause_id=last_clause_hint,
            )
            if extracted.headers or extracted.rows:
                tables.append(extracted)

    if not blocks and not tables:
        warnings.append(
            IngestWarning(
                page=1,
                code="EMPTY_DOCUMENT",
                message=f"No readable text or tables extracted from {path.name}",
            )
        )

    return build_clause_tree(
        doc_id=doc_id,
        title=title or doc_id,
        source_path=str(path),
        pages=current_page,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
    )


def _group_pdf_words_into_lines(
    words: list[dict[str, Any]],
    table_bboxes: list[tuple[float, float, float, float]],
) -> list[tuple[str, float, float, bool]]:
    """Group non-table PDF words into (text, y_top, max_size, is_bold) lines."""
    filtered: list[dict[str, Any]] = []
    for w in words:
        cx = (float(w["x0"]) + float(w["x1"])) / 2.0
        cy = (float(w["top"]) + float(w["bottom"])) / 2.0
        in_table = any(
            x0 <= cx <= x1 and top <= cy <= bottom for x0, top, x1, bottom in table_bboxes
        )
        if not in_table:
            filtered.append(w)

    if not filtered:
        return []

    filtered.sort(key=lambda w: (round(float(w["top"]), 1), float(w["x0"])))
    lines: list[list[dict[str, Any]]] = []
    for w in filtered:
        if not lines or abs(float(w["top"]) - float(lines[-1][0]["top"])) > 3.5:
            lines.append([w])
        else:
            lines[-1].append(w)

    result: list[tuple[str, float, float, bool]] = []
    for line_words in lines:
        line_words.sort(key=lambda w: float(w["x0"]))
        text = " ".join(str(w["text"]) for w in line_words).strip()
        if not text:
            continue
        y_top = float(line_words[0]["top"])
        max_size = max(float(w.get("size", 10.0)) for w in line_words)
        first_font = str(line_words[0].get("fontname", ""))
        is_bold = "Bold" in first_font or "bold" in first_font
        result.append((text, y_top, max_size, is_bold))
    return result


def _read_pdf(path: Path, doc_id: str) -> Document:
    """Read a PDF file via pdfplumber, extracting clauses, tables, and scanned-page warnings."""
    blocks: list[RawBlock] = []
    tables: list[Table] = []
    warnings: list[IngestWarning] = []
    page_lines_raw: list[tuple[int, list[tuple[str, float, float, bool]]]] = []

    with pdfplumber.open(str(path)) as pdf:
        total_pages = len(pdf.pages)
        table_counter = 0

        for page_idx, page in enumerate(pdf.pages, start=1):
            found_tables = page.find_tables() or []
            table_bboxes: list[tuple[float, float, float, float]] = [
                (float(t.bbox[0]), float(t.bbox[1]), float(t.bbox[2]), float(t.bbox[3]))
                for t in found_tables
            ]
            for t in found_tables:
                raw_grid = normalize_pdf_grid(t.extract())
                table_counter += 1
                tbl = build_table(
                    table_id=f"table_{table_counter}",
                    raw_grid=raw_grid,
                    page=page_idx,
                    y_top=float(t.bbox[1]),
                )
                if tbl.headers or tbl.rows:
                    tables.append(tbl)

            words = page.extract_words(extra_attrs=["size", "fontname"]) or []
            lines = _group_pdf_words_into_lines(words, table_bboxes)

            if not words and not found_tables:
                has_images = bool(getattr(page, "images", []))
                msg = f"Page {page_idx} has no selectable text" + (
                    " (likely scanned image)" if has_images else " (empty page)"
                )
                warnings.append(
                    IngestWarning(page=page_idx, code="SCANNED_OR_EMPTY_PAGE", message=msg)
                )
            page_lines_raw.append((page_idx, lines))

    # Detect repeating footers/headers across multi-page PDFs (top/bottom line occurring on >= 2 pages)
    edge_line_counts: Counter[str] = Counter()
    for _, lines in page_lines_raw:
        if lines:
            edge_line_counts[lines[0][0]] += 1
            edge_line_counts[lines[-1][0]] += 1

    title: str | None = None
    skip_meta_cont = False
    for page_idx, lines in page_lines_raw:
        for idx, (text, y_top, font_size, is_bold) in enumerate(lines):
            if _PAGE_FOOTER_RE.match(text):
                continue
            if (
                total_pages > 1
                and (idx == 0 or idx == len(lines) - 1)
                and edge_line_counts[text] >= 2
            ):
                continue
            # Filter footer lines like "... | Page 2"
            if re.search(r"\bPage\s+\d+\s*$", text) and "|" in text:
                continue

            if title is None and font_size >= 14.0:
                title = text
                continue
            if title is None and page_idx == 1 and idx == 0:
                title = text
                continue
            # Skip italic/metadata subtitle (and wrapped continuation) right under title on page 1
            if page_idx == 1 and not blocks and ("Document ID:" in text or "Effective:" in text):
                skip_meta_cont = True
                continue
            if (
                skip_meta_cont
                and page_idx == 1
                and not blocks
                and not re.match(r"^\d", text)
                and font_size < 12.0
            ):
                skip_meta_cont = False
                continue
            skip_meta_cont = False

            is_heading = (font_size >= 12.0) or (is_bold and bool(re.match(r"^\d+\.\s+", text)))
            blocks.append(
                RawBlock(
                    text=text,
                    page=page_idx,
                    y_top=y_top,
                    is_heading_style=is_heading,
                    heading_level=1 if font_size >= 12.0 else None,
                    font_size=font_size,
                    is_bold=is_bold,
                )
            )

    return build_clause_tree(
        doc_id=doc_id,
        title=title or doc_id,
        source_path=str(path),
        pages=max(total_pages, 1),
        blocks=blocks,
        tables=tables,
        warnings=warnings,
    )


def _read_txt(path: Path, doc_id: str) -> Document:
    """Read a plain-text or Markdown policy file into a structured Document."""
    raw = path.read_text(encoding="utf-8")
    lines = raw.splitlines()
    tables = extract_markdown_tables(lines)
    blocks: list[RawBlock] = []
    warnings: list[IngestWarning] = []
    title: str | None = None

    in_table = False
    for line_idx, line in enumerate(lines):
        stripped = line.strip()
        if stripped.startswith("|") and stripped.endswith("|"):
            in_table = True
            continue
        in_table = False
        if not stripped:
            continue

        if m := _MD_HEADING_RE.match(stripped):
            lvl = len(m.group(1))
            htext = m.group(2).strip()
            if lvl == 1 and title is None:
                title = htext
                continue
            blocks.append(
                RawBlock(
                    text=htext,
                    page=1,
                    y_top=float(line_idx),
                    is_heading_style=True,
                    heading_level=lvl,
                    is_bold=True,
                )
            )
            continue

        if title is None and line_idx == 0 and not re.match(r"^\d", stripped):
            title = stripped
            continue

        blocks.append(
            RawBlock(
                text=stripped,
                page=1,
                y_top=float(line_idx),
            )
        )

    if not blocks and not tables and not in_table:
        warnings.append(
            IngestWarning(page=1, code="EMPTY_DOCUMENT", message=f"File {path.name} is empty")
        )

    return build_clause_tree(
        doc_id=doc_id,
        title=title or doc_id,
        source_path=str(path),
        pages=1,
        blocks=blocks,
        tables=tables,
        warnings=warnings,
    )


def ingest_file(path: str | Path, doc_id: str | None = None) -> Document:
    """Ingest a DOCX, PDF, or TXT document into a unified structured Document."""
    file_path = Path(path)
    if not file_path.is_file():
        raise FileNotFoundError(f"Document not found: {file_path}")

    resolved_id = doc_id or file_path.stem
    suffix = file_path.suffix.lower()
    if suffix == ".docx":
        return _read_docx(file_path, resolved_id)
    if suffix == ".pdf":
        return _read_pdf(file_path, resolved_id)
    if suffix in {".txt", ".md"}:
        return _read_txt(file_path, resolved_id)

    raise ValueError(f"Unsupported document extension '{suffix}' for {file_path.name}")
