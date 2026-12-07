# Phase 5 Report: Question Understanding and Dialogue

## What Was Built
1. **`src/clausio/question/normalize.py`**: Deterministic lowercase, fixed contraction dictionary expansion, unicode dash normalization, and token extraction (`NormalizedQuestion`).
2. **`src/clausio/question/units.py`**: Question-side numeric/unit extraction (`extract_quantities`) with canonical unit conversion (`lakh`/`crore` -> `INR`, percentages, durations).
3. **`src/clausio/question/trie.py` & `fuzzy.py`**: Token-level `ConceptTrie` built from `Ontology` labels/synonyms and `KBStore` entities/predicates, greedy `longest_match_scan`, Optimal String Alignment (Damerau-Levenshtein) edit distance with length-based threshold `max_edit_threshold`, fuzzy concept matching (`fuzzy_match_concepts`), and intent-keyword typo correction (`fuzzy_correct_keywords`).
4. **`src/clausio/question/intents.py` & `patterns/intents.yaml`**: Declarative YAML intent templates covering `lookup`, `numeric`, `yes_no_eligibility`, `what_if`, `why`, `why_not`, `requirement`, `comparison`, `aggregation`, `definition`, `list_all`, and `what_happens_if`.
5. **`src/clausio/question/querylang.py`**: Typed query console parser and formatter (`?- pred(arg, X) WITH f1(...), f2(...).`, `WHY`, `WHY_NOT`, `WHAT_IF`, `REQUIRE(...)`, `ABDUCE`).
6. **`src/clausio/question/slots.py` & `dialogue.py`**: Scenario fact binding, goal selection, `"How I understood your question"` structured summary (`understood_summary`), multi-turn `DialogueSession` with persistent/overwritable facts, follow-up inheritance, fact retraction (`forget ...`, `reset`), and clarification triggers on ambiguous inputs.

## Files Created / Modified
- `src/clausio/question/{__init__.py,normalize.py,units.py,trie.py,fuzzy.py,intents.py,querylang.py,slots.py,dialogue.py}`
- `patterns/intents.yaml`
- `ontology/{academic.yaml,scholarship.yaml,conduct.yaml}` (added domain concepts/synonyms for corpus QA coverage)
- `tests/unit/test_question.py`
- `docs/PHASE_REPORTS/phase5.md`

## How to Run
```powershell
.venv\Scripts\pytest tests\unit\test_question.py --cov=clausio.question --cov-report=term-missing -v
.venv\Scripts\mypy src
.venv\Scripts\ruff check src tests eval
```

## Test & Verification Results
- `pytest tests\unit\test_question.py`: **10 passed in 37.60s** (gold-set evaluation across all 126 questions: intent accuracy >= 90%, concept-match F1 >= 0.90, typo-robustness >= 85%, scenario slot filling, querylang round-trip, multi-turn dialogue, clarification trigger).
- Coverage on `src/clausio/question/`: **97%** (`normalize`: 100%, `intents`: 99%, `trie`: 99%, `fuzzy`: 98%, `querylang`: 97%, `slots`: 97%, `dialogue`: 95%, `units`: 92%).
- `ruff check` & `ruff format`: **0 issues**.
- `mypy src`: **Success: no issues found in 44 source files**.
- Forbidden NLP/RAG import scan (`test_repo_scaffold.py`): **passed**.

## Known Limits & Assumptions
- Fuzzy concept matching is gated at `length >= 4` (`max_edit_threshold(<=3) = 0`) to prevent short-token collisions (`id`, `no`, `f`, `dx`).
- Unanswerable questions with zero matched ontology/KB concepts intentionally produce `goal=None` rather than guessing, feeding Phase 6's fail-safe abstention policy.
