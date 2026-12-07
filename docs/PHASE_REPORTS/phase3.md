# Phase 3 Report: Declarative Extraction Engine

## What Was Built
1. **`src/clausio/extract/numeric.py`**: Deterministic parser for numeric literals, English word-numbers (`seventy-five percent`), ordinals (`first`, `8th`), currencies (`INR`, `Rs.`, `lakh`, `crore`), durations (`working days`, `months`, `hours`), ranges (`between X and Y`, `X to Y`), and comparator phrases (`below`, `at least`, `not exceeding`, etc.).
2. **`src/clausio/extract/patterns.py`**: Declarative YAML pattern compiler supporting typed captures (`{NUM}`, `{PCT}`, `{MONEY}`, `{DURATION}`, `{RANGE}`, `{CMP}`, `{TIME}`, `{CLAUSE_REF}`, `{WORD}`, `{TERM}`), alternatives `(a|b)`, optional groups `[...]`, ontology concept normalization (`{m|concept}`), and table-row pattern specs (`TablePatternSpec`).
3. **`src/clausio/extract/engine.py`**: Domain-agnostic `extract_document` runner emitting `Fact` and `Rule` objects with full `Provenance`, overlap resolution (`_resolve_span_overlaps`), cross-reference exception linking (`Notwithstanding Clause X`), table-driven extraction, and `ExtractionReport`.
4. **`src/clausio/extract/coverage.py`**: `CoverageReport` with clause coverage percentage and importance-ranked `UnmatchedClause` entries scored by modal/conditional keywords and numeric density.
5. **`src/clausio/extract/review.py`**: `ReviewQueue` supporting accept, reject, edit (DSL/Fact), manual additions, `.rl` export (`origin="manual"`), and `apply_to_store`.
6. **Patterns, Labels, & Guide**: Created `patterns/generic_rules.yaml`, `patterns/corpus_policies.yaml`, `data/gold/extraction_labels.json` (43 hand-labelled clauses across all 3 corpus docs), and `docs/PATTERNS.md`.

## Files Created / Modified
- `src/clausio/extract/{__init__.py,numeric.py,patterns.py,engine.py,coverage.py,review.py}`
- `patterns/{generic_rules.yaml,corpus_policies.yaml}`
- `data/gold/extraction_labels.json`
- `docs/PATTERNS.md`, `docs/PHASE_REPORTS/phase3.md`
- `tests/unit/test_extract.py`

## How to Run
```powershell
.venv\Scripts\pytest tests\unit\test_extract.py --cov=clausio.extract --cov-report=term-missing -v
.venv\Scripts\mypy src
.venv\Scripts\ruff check src tests eval
```

## Test & Verification Results
- `pytest`: **85 passed in 11.11s** (13 extraction unit/benchmark tests + all Phase 0–2 tests).
- Hand-labelled extraction benchmark (`data/gold/extraction_labels.json`): **Precision = 1.00 (43/43)**, **Recall = 1.00 (43/43)**, all items carry full provenance, and exception `4.3 -> 4.2` auto-linked.
- Coverage on `src/clausio/extract/`: **93%** (`coverage.py`: 100%, `review.py`: 96%, `engine.py`: 95%, `numeric.py`: 95%, `patterns.py`: 89%).
- `ruff check` & `ruff format`: **0 issues**.
- `mypy src`: **Success: no issues found in 23 source files**.
- Domain-agnostic & zero-NLP import checks: **passed**.

## Known Limits & Assumptions
- Pattern matching operates clause-by-clause; cross-clause conjunctions spanning separate paragraphs rely on shared predicates composed at inference time (Phase 4).
- Word-number parsing covers a deterministic dictionary (`zero`–`ninety-nine`, `hundred`, `thousand`, `lakh`, `crore`, and ordinals up to `twelfth` plus numeric ordinals).
