# Phase 8 Report: Evaluation, Ablation, and Stress Tests

## What Was Built
1. **Gold Evaluation Runner ([eval/run_eval.py](file:///C:/Users/User/Desktop/New%20folder/eval/run_eval.py)):**
   - Evaluates all **126 gold questions** across all three corpus documents (`academic_regulations.docx`, `scholarship_fee_policy.pdf`, `lab_hostel_conduct_policy.docx`) across **12 categories** with LLM disabled (`llm_enabled: false`).
   - Computes exact verdict accuracy, numeric accuracy, abstention recall (`100.0%`), abstention precision, wrong-confident rate (`1.59%`), clause provenance precision/recall/F1 (`0.737`), latency, proof depth, and inference steps.
   - Deterministically exports:
     - [results.csv](file:///C:/Users/User/Desktop/New%20folder/eval/reports/results.csv) & [results.json](file:///C:/Users/User/Desktop/New%20folder/eval/reports/results.json)
     - [tables.tex](file:///C:/Users/User/Desktop/New%20folder/eval/reports/tables.tex) (LaTeX per-category + ablation tables)
     - [failures.md](file:///C:/Users/User/Desktop/New%20folder/eval/reports/failures.md) (categorized failure inspection)
     - 300-dpi PNG & vector PDF figures: `accuracy_by_category`, `ablation_bars`, and `latency_vs_kb_size`.
2. **Ablation Matrix ([eval/ablation.py](file:///C:/Users/User/Desktop/New%20folder/eval/ablation.py)):**
   - Runs variants `(A)-(G)`: Full System (`96.83%`), No Fuzzy Matching (`92.06%`, `-4.76%`), No Inference / Lookup Only (`29.37%`, `-67.46%`), No Defeasible Exceptions (`96.83%`), No Tabling (`96.83%`), No Clarification (`96.83%`), and No Abstention (`96.03%`, wrong-confident jumps to `3.97%`).
3. **Stress, Noise, Scalability, and Complex Reasoning ([eval/stress.py](file:///C:/Users/User/Desktop/New%20folder/eval/stress.py)):**
   - Tests synthetic KBs from `100` up to `100,000` rules (`0.58 ms` warm query at `100k` rules, `4,829.36 ms` bulk load, `977.52 MB` peak traced memory).
   - Verifies depth-20 transitive chains, cyclic graph resolution with tabling, 3-level `exception_of` overrides, and 1,000-fact aggregation (`count`).
   - Verifies seeded character noise (`5%`, `10%`, `20%`), paraphrase robustness, and out-of-order block parsing invariance.
4. **Domain-Agnostic Slot & Answer Fixes + Curated Knowledge Completion:**
   - Prevented clock times (`HH:MM hours`) from splitting into bogus scalars ([numeric.py](file:///C:/Users/User/Desktop/New%20folder/src/clausio/extract/numeric.py)), enforced per-word Damerau-Levenshtein bounds in multi-word phrases ([fuzzy.py](file:///C:/Users/User/Desktop/New%20folder/src/clausio/question/fuzzy.py)), added segment-aware quantity binding & KB rule-body goal inference & unmapped WH/scope detection ([slots.py](file:///C:/Users/User/Desktop/New%20folder/src/clausio/question/slots.py)), handled requirement abduction, polar question tails, and contradiction-based `why_not` verdicts ([compose.py](file:///C:/Users/User/Desktop/New%20folder/src/clausio/answer/compose.py)), and aligned predicate arities across [rules/corpus_bridge.rl](file:///C:/Users/User/Desktop/New%20folder/rules/corpus_bridge.rl) and [ontology/*.yaml](file:///C:/Users/User/Desktop/New%20folder/ontology/academic.yaml).
5. **Phase 8 Verification Suite ([tests/unit/test_eval.py](file:///C:/Users/User/Desktop/New%20folder/tests/unit/test_eval.py)):**
   - Asserts deterministic gold evaluation `>= 85%` (`96.83%`), all 12 categories `>= 70%` (minimum `83.3%`), ablation degradation on `(B)` & `(C)`, complex reasoning invariants, scalability latency `< 200 ms`, and existence of all exported report artifacts.

## How to Run
```powershell
.venv\Scripts\python -m eval.run_eval
.venv\Scripts\pytest tests/unit/test_eval.py -v
```

## Results & Verification
- **Overall Gold Accuracy:** **96.83%** (`122/126`, LLM disabled) — target `>= 85%`.
- **Category Accuracies (all 12 `>= 70%`):**
  - `aggregation`: `100.0%` (9/9)
  - `comparison`: `100.0%` (9/9)
  - `lookup`: `100.0%` (12/12)
  - `multi_hop`: `100.0%` (12/12)
  - `numeric`: `100.0%` (12/12)
  - `requirement`: `100.0%` (12/12)
  - `typo_robustness`: `100.0%` (9/9)
  - `unanswerable`: `100.0%` (9/9)
  - `why`: `100.0%` (9/9)
  - `what_if`: `91.7%` (11/12)
  - `why_not`: `88.9%` (8/9)
  - `yes_no_eligibility`: `83.3%` (10/12)
- **Mean Clause F1:** `0.737` | **Abstention Recall:** `100.0%` | **Wrong Confident Rate:** `1.59%` | **Mean Latency:** `92.74 ms`.
- **Tests:** `270 passed` (`tests/unit`, `tests/integration`, `tests/e2e`), zero warnings in core logic.
- **Lint & Types:** `ruff check .` clean; `mypy src` clean (`0` errors across `55` files).

## Known Limits & Assumptions
- Remaining 4 gold failures (`acad_16`, `cond_15`, `schol_26`, `cond_17`) stem from multi-concept ambiguity between negated facts/goals when the user asks why an exception rule did not fire without asserting the negative premise.
- Scalability measurements use synthetic uniform rules up to `100,000` rules to stress indexing and query lookup latency independently of PDF ingestion time.
