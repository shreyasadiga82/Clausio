# Phase 6 Report: Answer Generation, Confidence, Abstention, and Optional LLM Plug-in

## What Was Built
1. **`src/clausio/answer/confidence.py` & `docs/CONFIDENCE.md`**: Transparent, deterministic confidence formula combining concept match quality, proof-tree source confidence, depth penalty, assumptions penalty, defeasible override adjustment, and conflict penalty, outputting `ConfidenceScore{score, band: High|Medium|Low, breakdown}`.
2. **`src/clausio/answer/templates.py`**: Deterministic per-intent answer templates (`yes_no_eligibility`, `what_if`, `why`, `why_not`, `requirement`, `comparison`, `aggregation`, `definition`, `list_all`, `lookup`, `numeric`) and proof-tree step flattening (`proof_to_steps`).
3. **`src/clausio/answer/compose.py`**: `AnswerCard` composer executing requirement solving, why-not explanation, standard/defeasible inference, conflict reporting, abductive missing-fact prompts (`verdict="need_info"`), strict citation enforcement, and fail-safe abstention (`verdict="abstain"`).
4. **`src/clausio/answer/llm_adapter.py`**: Isolated, **OFF-BY-DEFAULT** (`LLMConfig(enabled=False)`) local OpenAI-compatible rephraser (`httpx`) receiving only the finished `AnswerCard` (never raw questions or documents) and silently falling back to `None` on disabled/error/timeout. Not imported by `clausio.answer.__init__`.

## Files Created / Modified
- `src/clausio/answer/{__init__.py,confidence.py,templates.py,compose.py,llm_adapter.py}`
- `src/clausio/question/slots.py` (KB-arity-aware goal construction & scenario-cue gating for numeric extraction)
- `ontology/academic.yaml` (added `course_passed` concept)
- `docs/CONFIDENCE.md`, `docs/PHASE_REPORTS/phase6.md`
- `tests/unit/test_answer.py`

## How to Run
```powershell
.venv\Scripts\pytest tests\unit\test_answer.py --cov=clausio.answer --cov-report=term-missing -v
.venv\Scripts\mypy src
.venv\Scripts\ruff check src tests eval
```

## Test & Verification Results
- `pytest tests\unit\test_answer.py`: **15 passed in 51.42s**.
- Gold-set acceptance checks across all 126 questions: every non-abstained answer carries provenance citations, unanswerable gold questions abstain >= 90%, wrong-but-confident rate < 3%.
- Core `compose_answer` verified working even with `clausio.answer.llm_adapter` blocked from `sys.modules`.
- Coverage on `src/clausio/answer/`: **94%** (`confidence`: 100%, `compose`: 95%, `templates`: 92%, `llm_adapter`: 88%).
- `mypy src`: **0 issues** across 48 source files; `ruff`: **0 issues**.

## Known Limits & Assumptions
- Answers without any traceable KB provenance citation automatically abstain rather than echoing user-supplied scenario facts.
- Optional LLM rephrasing requires a locally running OpenAI-compatible server (e.g., Ollama/LM Studio) and remains strictly disabled unless explicitly enabled in settings.
