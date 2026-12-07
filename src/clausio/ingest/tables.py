"""Table extraction, merged-cell normalization, and numeric/unit hints."""

from __future__ import annotations

import re
from typing import Any

from pydantic import BaseModel, Field

_WS_RE = re.compile(r"\s+")
_NUM_CLEAN_RE = re.compile(r",")
_RANGE_RE = re.compile(
    r"(?:(?:INR|Rs\.?|USD|\$)\s*)?(\d[\d,]*(?:\.\d+)?)\s*(?:to|-|–)\s*"
    r"(?:(?:INR|Rs\.?|USD|\$)\s*)?(\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_PCT_RE = re.compile(r"(\d[\d,]*(?:\.\d+)?)\s*%")
_CURRENCY_LAKH_RE = re.compile(
    r"(?:INR|Rs\.?)\s*(\d[\d,]*(?:\.\d+)?)\s*lakhs?|\((\d[\d,]*(?:\.\d+)?)\s*lakhs?\)",
    re.IGNORECASE,
)
_CURRENCY_RE = re.compile(r"(?:INR|Rs\.?)\s*(\d[\d,]*(?:\.\d+)?)", re.IGNORECASE)
_DURATION_RE = re.compile(
    r"(\d+(?:\.\d+)?)\s*(days?|hours?|hrs?|months?|years?|weeks?|semesters?)",
    re.IGNORECASE,
)
_PLAIN_NUM_RE = re.compile(r"^-?\d[\d,]*(?:\.\d+)?$")


class TableCellHint(BaseModel):
    """Numeric and unit normalization hints for a table cell."""

    raw: str
    numeric_value: float | None = None
    range_min: float | None = None
    range_max: float | None = None
    unit: str | None = None


class Table(BaseModel):
    """Structured table extracted from a document."""

    id: str
    title: str | None = None
    headers: list[str]
    rows: list[list[str]]
    cell_hints: list[list[TableCellHint]] = Field(default_factory=list)
    page: int = 1
    clause_id: str | None = None
    y_top: float = Field(default=0.0, exclude=True)


def clean_cell_text(value: str | None) -> str:
    """Normalize internal whitespace and newlines in a table cell."""
    if value is None:
        return ""
    return _WS_RE.sub(" ", value).strip()


def _parse_float(raw_num: str) -> float:
    return float(_NUM_CLEAN_RE.sub("", raw_num))


def extract_cell_hint(raw: str) -> TableCellHint:
    """Extract numeric, range, and unit hints from a single table cell string."""
    text = clean_cell_text(raw)
    if not text:
        return TableCellHint(raw=text)

    if "%" in text:
        pct_match = _PCT_RE.search(text)
        if pct_match:
            return TableCellHint(
                raw=text,
                numeric_value=_parse_float(pct_match.group(1)),
                unit="%",
            )

    range_match = _RANGE_RE.search(text)
    if range_match:
        low = _parse_float(range_match.group(1))
        high = _parse_float(range_match.group(2))
        unit: str | None = None
        if re.search(r"\b(?:INR|Rs\.?)\b", text, re.IGNORECASE):
            unit = "INR"
        elif dur_m := _DURATION_RE.search(text):
            unit = dur_m.group(2).lower()
        return TableCellHint(raw=text, range_min=low, range_max=high, unit=unit)

    if lakh_m := _CURRENCY_LAKH_RE.search(text):
        num_str = lakh_m.group(1) or lakh_m.group(2)
        return TableCellHint(raw=text, numeric_value=_parse_float(num_str) * 100_000.0, unit="INR")

    if cur_m := _CURRENCY_RE.search(text):
        return TableCellHint(raw=text, numeric_value=_parse_float(cur_m.group(1)), unit="INR")

    if dur_m := _DURATION_RE.search(text):
        return TableCellHint(
            raw=text,
            numeric_value=_parse_float(dur_m.group(1)),
            unit=dur_m.group(2).lower().rstrip("s"),
        )

    if _PLAIN_NUM_RE.match(text):
        return TableCellHint(raw=text, numeric_value=_parse_float(text))

    return TableCellHint(raw=text)


def build_table(
    table_id: str,
    raw_grid: list[list[str]],
    page: int,
    clause_id: str | None = None,
    title: str | None = None,
    y_top: float = 0.0,
) -> Table:
    """Build a normalized Table with headers, rows, and numeric cell hints."""
    cleaned = [[clean_cell_text(c) for c in row] for row in raw_grid]
    non_empty = [row for row in cleaned if any(cell != "" for cell in row)]
    if not non_empty:
        return Table(
            id=table_id,
            title=title,
            headers=[],
            rows=[],
            cell_hints=[],
            page=page,
            clause_id=clause_id,
            y_top=y_top,
        )

    col_count = max(len(r) for r in non_empty)
    padded = [r + [""] * (col_count - len(r)) for r in non_empty]
    headers = padded[0]
    rows = padded[1:]
    cell_hints = [[extract_cell_hint(cell) for cell in row] for row in rows]
    return Table(
        id=table_id,
        title=title,
        headers=headers,
        rows=rows,
        cell_hints=cell_hints,
        page=page,
        clause_id=clause_id,
        y_top=y_top,
    )


def extract_docx_table(
    docx_table: Any,
    table_id: str,
    page: int = 1,
    clause_id: str | None = None,
    title: str | None = None,
) -> Table:
    """Extract a python-docx table while normalizing horizontally and vertically merged cells."""
    raw_grid: list[list[str]] = []
    seen_tcs_per_row: list[list[Any]] = []

    for row_idx, row in enumerate(docx_table.rows):
        row_vals: list[str] = []
        row_tcs: list[Any] = []
        for col_idx, cell in enumerate(row.cells):
            tc = cell._tc
            text = clean_cell_text(cell.text)
            # Horizontal merge in same row: keep text in leftmost cell, empty in spanned clones
            if col_idx > 0 and tc == row_tcs[col_idx - 1]:
                row_vals.append("")
            # Vertical merge across rows: propagate value if spanned cell shares underlying w:tc
            elif (
                row_idx > 0
                and col_idx < len(seen_tcs_per_row[row_idx - 1])
                and tc == seen_tcs_per_row[row_idx - 1][col_idx]
            ):
                row_vals.append(raw_grid[row_idx - 1][col_idx])
            else:
                row_vals.append(text)
            row_tcs.append(tc)
        raw_grid.append(row_vals)
        seen_tcs_per_row.append(row_tcs)

    return build_table(
        table_id=table_id,
        raw_grid=raw_grid,
        page=page,
        clause_id=clause_id,
        title=title,
    )


def normalize_pdf_grid(raw_cells: list[list[str | None]]) -> list[list[str]]:
    """Normalize pdfplumber extracted table grid, handling None cells from merged spans."""
    if not raw_cells:
        return []
    col_count = max(len(r) for r in raw_cells)
    normalized: list[list[str]] = []
    for row in raw_cells:
        norm_row: list[str] = []
        for c_idx in range(col_count):
            val = row[c_idx] if c_idx < len(row) else None
            norm_row.append("" if val is None else clean_cell_text(val))
        normalized.append(norm_row)
    return normalized


def extract_markdown_tables(lines: list[str], start_index: int = 1) -> list[Table]:
    """Extract pipe-delimited tables from plain-text or Markdown lines."""
    tables: list[Table] = []
    i = 0
    tbl_num = start_index
    while i < len(lines):
        line = lines[i].strip()
        if line.startswith("|") and line.endswith("|") and "|" in line[1:-1]:
            block: list[list[str]] = []
            while i < len(lines):
                cur = lines[i].strip()
                if not (cur.startswith("|") and cur.endswith("|")):
                    break
                cells = [clean_cell_text(c) for c in cur.strip("|").split("|")]
                # Skip Markdown separator rows like | --- | --- |
                if not all(re.fullmatch(r":?-{2,}:?", c) or c == "" for c in cells):
                    block.append(cells)
                i += 1
            if block:
                tables.append(build_table(f"table_{tbl_num}", block, page=1))
                tbl_num += 1
        else:
            i += 1
    return tables
