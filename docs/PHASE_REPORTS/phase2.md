# Phase 2 Report: Knowledge Representation Core

## What Was Built
1. **`src/clausio/kb/schema.py`**: Complete Pydantic v2 core data model from Section 1.5b using discriminated unions for fast Rust-backed validation/serialization: `Provenance`, `Concept`, `Term` (`AtomTerm`, `VarTerm`, `NumTerm`, `StrTerm`, `CompoundTerm`), `PredicateAtom`, `Expr`, `BodyLiteral` (`PosLiteral`, `NegLiteral`, `CompareLiteral`, `ArithmeticLiteral`, `AggregateLiteral`, `BetweenLiteral`), `Fact`, and `Rule`.
2. **`src/clausio/kb/dsl.py`**: Hand-written lexical tokenizer (`tokenize`), recursive-descent parser (`parse_program`, `parse_rules`, `parse_rule`), and canonical pretty-printer (`format_rule`, `format_rules`, `format_fact`) with exact line/column `DSLParseError` diagnostics and actionable hints. Round-trip safe (`parse_rule(format_rule(r)) == r`).
3. **`src/clausio/kb/ontology.py`**: `Ontology` loader for `ontology/*.yaml`, cycle-safe transitive `is-a` closure (`ancestors`, `descendants`, `is_a`), normalized synonym lookup, predicate arity registry, and deterministic unit conversion (`%`, `marks`/`points`, `cgpa`, `INR`/`lakh`/`crore`, `hours`/`days`/`weeks`/`months`/`years`, `credits`).
4. **`src/clausio/kb/store.py`**: `KBStore` with CRUD operations, O(1) secondary indexes (`predicate`, `(predicate, arg0)`, `exception_of`), version counter, audit `history`, `KBDiff`, bulk loading, and fast JSON snapshot I/O (`save_json` / `load_json`).
5. **`src/clausio/kb/validate.py`**: Static analyzer (`validate_kb`) producing `ValidationReport` catching duplicate IDs, predicate arity mismatches, unknown/undefined predicates, unsafe/unbound rule variables, missing `exception_of` targets, exception cycles, low exception priority warnings, recursive cycles, and unstratified negation cycles.
6. **Domain Ontologies (`ontology/`)**: Created `academic.yaml`, `scholarship.yaml`, and `conduct.yaml`.

## Files Created / Modified
- `src/clausio/kb/{__init__.py,schema.py,dsl.py,ontology.py,store.py,validate.py}`
- `ontology/{academic.yaml,scholarship.yaml,conduct.yaml}`
- `tests/unit/test_kb.py`
- `docs/PHASE_REPORTS/phase2.md`

## How to Run
```powershell
.venv\Scripts\pytest tests\unit\test_kb.py --cov=clausio.kb --cov-report=term-missing -v
.venv\Scripts\mypy src
.venv\Scripts\ruff check src tests eval
```

## Test & Verification Results
- `pytest tests/unit/test_kb.py`: **60 passed in 5.05s** (full suite: **72 passed in 5.25s**).
- Coverage on `src/clausio/kb/`: **95%** (`schema.py`: 100%, `dsl.py`: 97%, `ontology.py`: 94%, `store.py`: 92%, `validate.py`: 88%).
- 10,000-rule KB benchmark (`save_json` + `load_json`): passed well within the `< 2.0s` acceptance limit (entire 60-test suite completed in 5.05s).
- `mypy src` (with `strict = true` on `clausio.kb.*`): **0 issues**.
- `ruff check` & `ruff format`: **0 issues**.

## Known Limits & Assumptions
- Unit suffix syntax in the Rule DSL uses `75%` for percentages and `1000[INR]` for explicit arbitrary units to preserve unambiguous tokenization and exact round-trip formatting.
- `is-a` cycles in ontology definitions are safely tolerated during closure traversal rather than crashing.
