# Phase 1 Report: Ingestion and Structure Parser

## What Was Built
1. **`src/clausio/ingest/tables.py`**: Structured `Table` and `TableCellHint` extraction for DOCX (`python-docx` XML `w:tc` span tracking for horizontally/vertically merged cells), PDF (`pdfplumber` table detection with `None`-cell grid normalization), and plain-text/Markdown pipe tables, plus deterministic numeric, currency (`INR`/`Rs.`/`lakh`), percentage, duration, and range hints.
2. **`src/clausio/ingest/structure.py`**: Hierarchical `Clause` tree builder (`build_clause_tree`) supporting multi-level dotted clauses (`1`, `1.1`, `1.2.3`), parenthesized sub-clauses (`(a)`, `(i)` canonicalized as `3.3(a)`), bullet items, headings, wrapped multi-line continuations, table-to-clause linking, and regex-based internal/external cross-reference extraction & resolution (`resolve_cross_references`).
3. **`src/clausio/ingest/reader.py`**: Unified `ingest_file(path, doc_id)` supporting `.docx`, `.pdf`, and `.txt`/`.md`, with PDF table-bounding-box exclusion (preventing table cells from leaking into clause prose), repeating page header/footer filtering, and non-crashing `SCANNED_OR_EMPTY_PAGE` warnings.
4. **`src/clausio/cli.py`**: Typer + Rich CLI (`clausio ingest <file>`) rendering the clause tree, cross-reference resolution summary, warnings, and formatted tables.

## Files Created / Modified
- `src/clausio/ingest/{__init__.py,reader.py,structure.py,tables.py}`
- `src/clausio/cli.py`
- `tests/unit/test_ingest.py`
- `data/corpus/scholarship_fee_policy.pdf` (wrapped Table 2 header text cleanly via ReportLab `Paragraph` cells so PDF table headers extract without column overflow)
- `docs/PHASE_REPORTS/phase1.md`

## How to Run
```powershell
.venv\Scripts\clausio ingest data\corpus\academic_regulations.docx
.venv\Scripts\clausio ingest data\corpus\scholarship_fee_policy.pdf
.venv\Scripts\clausio ingest data\corpus\lab_hostel_conduct_policy.docx
.venv\Scripts\pytest --cov=clausio.ingest --cov-report=term-missing -v
```

## Test & Verification Results
- `pytest`: **12 passed in 5.23s** (golden-tree checks on all 3 corpus docs, merged DOCX cells, scanned PDF page warning, TXT/Markdown tables, cell hints, CLI `ingest`).
- Coverage on `src/clausio/ingest/`: **93%** (`reader.py`: 95%, `structure.py`: 90%, `tables.py`: 96%).
- Internal cross-reference resolution: **100%** across all 3 corpus documents (`7/7`, `5/5`, `5/5`).
- `ruff check`, `ruff format`: **0 issues**.
- `mypy src`: **Success: no issues found in 13 source files**.

## Known Limits & Assumptions
- Scanned image-only PDFs emit `SCANNED_OR_EMPTY_PAGE` warnings without OCR (per core no-external-model constraint).
- Parenthesized sub-clauses are canonically keyed as `<parent_id><label>` (e.g., `3.3(a)`) to remain globally unique while preserving `label="(a)"`.
