# Phase 0 Report: Scaffold, Corpus, and Gold Data

## What Was Built
1. **Repository & Tooling Scaffold**: Created the exact directory tree from Section 1.5, initialized Git, `.gitignore`, `pyproject.toml` (Python 3.11+, Pydantic v2, `ruff`, `mypy`, `pytest`/`pytest-cov`, `hypothesis`, `python-docx`, `pdfplumber`, `PyYAML`, `networkx`, `matplotlib`, `rich`, `typer`, `fastapi`, `uvicorn`, `reportlab`, optional `httpx`), `.pre-commit-config.yaml`, `Makefile`, and `.venv`.
2. **Web Scaffold (`web/`)**: Initialized React 18 + Vite + TypeScript + Tailwind CSS v4 + Cytoscape.js + Recharts + `@xyflow/react`. Production build and `tsc --noEmit` verified cleanly.
3. **Sample Corpus (`data/corpus/`)**: Authored three multi-page, rule-heavy documents with hierarchical numbering, definitions, numeric thresholds, tables, cross-references, exceptions, and deliberate traps (conflicting clause pairs, priority exceptions, cross-references, table-driven rules):
   - `academic_regulations.docx` (49 paragraphs, 1 grading table, 3+ pages)
   - `scholarship_fee_policy.pdf` (3 pages, 2 tables)
   - `lab_hostel_conduct_policy.docx` (37 paragraphs, 1 penalty matrix table, 3+ pages)
4. **Gold Question Datasets (`data/gold/`)**: Authored 42 questions per document (126 total), balanced across all 12 required categories (`lookup`, `numeric`, `multi_hop`, `yes_no_eligibility`, `what_if`, `why`, `why_not`, `requirement`, `comparison`, `aggregation`, `unanswerable`, `typo_robustness`), validated against a Pydantic v2 schema.
5. **Documentation**: Created `docs/MASTER_CONTEXT.md`, `docs/ARCHITECTURE.md` skeleton, and `docs/ASSUMPTIONS.md`.

## Files Created
- `pyproject.toml`, `.pre-commit-config.yaml`, `Makefile`, `.gitignore`, `README.md`
- `docs/MASTER_CONTEXT.md`, `docs/ARCHITECTURE.md`, `docs/ASSUMPTIONS.md`, `docs/PHASE_REPORTS/phase0.md`
- `src/clausio/**/__init__.py`, `eval/__init__.py`
- `data/corpus/{academic_regulations.docx,scholarship_fee_policy.pdf,lab_hostel_conduct_policy.docx}`
- `data/gold/{academic_regulations.json,scholarship_fee_policy.json,lab_hostel_conduct_policy.json}`
- `tests/unit/{test_repo_scaffold.py,test_gold_schema.py}`
- `web/{package.json,tsconfig*.json,vite.config.ts,index.html,src/*}`

## How to Run
```powershell
.venv\Scripts\pytest -v
.venv\Scripts\ruff check src tests eval
.venv\Scripts\ruff format --check src tests eval
.venv\Scripts\mypy src
cd web; npx tsc --noEmit; npm run build
```

## Test & Verification Results
- `pytest`: **4 passed in 2.12s** (directory layout, root files, zero forbidden NLP/RAG imports, Pydantic v2 validation of all 126 gold questions + corpus readability/page-count/table/clause-ID cross-checks).
- `ruff check` & `ruff format --check`: **0 issues** (12 files formatted).
- `mypy src`: **Success: no issues found in 9 source files**.
- `web`: `tsc --noEmit` clean; `vite build` succeeded in 1.07s.

## Known Limits & Assumptions
- GNU `make` is not preinstalled in the Windows environment; `Makefile` uses `.venv/Scripts/*` paths and all underlying commands were verified directly.
- Actual `src/clausio/` module code is deferred to Phases 1–7 per phase gating (only `__init__.py` markers exist now).
