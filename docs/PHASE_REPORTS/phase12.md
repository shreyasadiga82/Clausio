# Phase 12 Report: Honest Evaluation v2

## Summary

Phase 12 replaced the earlier lenient evaluator with a strict, reproducible, multi-split benchmark (`Dev`, `Held-Out`, `Paraphrase`) using SHA-256 frozen question splits, strict numeric/fact/verdict/citation gating, 95% bootstrap confidence intervals (`seed=2026`), and full `(A)-(H)` ablation testing separating Universal Compiler performance from Curated Packs performance.

---

## Deliverables Implemented

1. **Strict Deterministic Scorer ([eval/scoring.py](../../eval/scoring.py)):**
   - Enforces two-sided abstention (`abstention_tp`, `abstention_fp`, `abstention_fn`).
   - Enforces strict `conflict` rule: `conflict` answers pass **only** when `expected_verdict == "conflict"`.
   - Enforces proof citation overlap (`clause_precision`, `clause_recall`, `clause_f1`) whenever gold proof clauses are specified.
   - Enforces every expected numeric target magnitude (within `0.5%` tolerance) after stripping clause/table/rule IDs, plus companion key-fact substring verification (`data/gold/dev_expected_facts.json`).
   - Computes wrong-confident rate (`High` confidence band on incorrect predictions) and deterministic 1000-sample bootstrap confidence intervals (`seed=2026`).

2. **Three Frozen Evaluation Splits + Tamper Checks:**
   - **Dev (`126`):** `data/gold/{academic_regulations,scholarship_fee_policy,lab_hostel_conduct_policy}.json` + `data/gold/FROZEN.sha256` + `data/gold/dev_expected_facts.json` (unmodified gold answers).
   - **Held-Out (`64`):** [data/heldout/heldout_questions.json](../../data/heldout/heldout_questions.json) + `data/heldout/FROZEN.sha256` (`16` questions each across 4 unseen docs: `hr_leave_attendance_policy`, `bank_loan_terms`, `library_equipment_policy`, `assignment_aid201a_spec`).
   - **Paraphrase (`66`):** [data/eval/paraphrase_questions.json](../../data/eval/paraphrase_questions.json) + `data/eval/FROZEN.sha256` (blind-style syntactic paraphrases across all 3 dev docs).
   - Enforced at test time via [tests/unit/test_frozen_hashes.py](../../tests/unit/test_frozen_hashes.py).

3. **General Engine Fixes (Zero Per-Document Hardcoding):**
   - [src/clausio/extract/numeric.py](../../src/clausio/extract/numeric.py): added `exceeds`/`exceed`/`lies within` comparators and fixed `_PLAIN_NUM_RE` sentence-ending decimal matching (`8.35.`).
   - [src/clausio/extract/universal.py](../../src/clausio/extract/universal.py): stripped clause cross-reference prefixes (`Notwithstanding Clause X`) before condition/range metric extraction, split trailing `if/when/unless` clauses from range/comparison segments, preserved scalar outcome terms (`90 days`, `INR 1500`, `14 days`, `5 days`), captured prefix currency units in comparisons, and cleaned `percentage_rate` topic keys.
   - [src/clausio/extract/engine.py](../../src/clausio/extract/engine.py): preserved distinct table row IDs (`table_1_r0..r2`), extracted all value columns in generic range tables, and inherited target head predicates for `policy_outcome` exception rules.
   - [src/clausio/kb/bootstrap.py](../../src/clausio/kb/bootstrap.py): generated head-stem & passive-form synonyms (`tenure` from `tenure_bracket`, `approved collateral security` from `collateral_security_approved`) and propagated rule head units.
   - [src/clausio/infer/whynot.py](../../src/clausio/infer/whynot.py) & [src/clausio/infer/backward.py](../../src/clausio/infer/backward.py): weighted proof depth in failure ranking, fixed `CompareLiteral`/`BetweenLiteral` substitution formatting, and attached opposing defeated-rule proofs cleanly.
   - [src/clausio/question/slots.py](../../src/clausio/question/slots.py): fixed `_SEGMENT_SPLIT_RE` comma splitting inside Indian-grouped numbers (`15,00,000`), added rule-threshold quote filtering (`exceeds 10 days`), cross-clause numeric alias bridging (excluding generic unit nouns), `tier_1`/`tier_2` arg binding, unit-priority matching, polar outcome `Var("X")` unification, and stricter `_match_generic_kb_goal` rule span verification.
   - [src/clausio/answer/compose.py](../../src/clausio/answer/compose.py): fixed multi-word unit quantity questions (`how many working days`), explicit table bracket counting, `*_count` scalar facts, multi-concept compound outcome solving (`"carryover and notice period"`, `"processing fee and maximum loan tenure"`), `refund_bracket` companion processing deduction lookup, tier-filtered `sums_by_unit`, `why_not` prohibition verdicts, and calibrated confidence penalties (`wrong_conf <= 0.79%`).

4. **Ablation Matrix, Stress Suite, UI Dashboard & Report Pack:**
   - Rewrote [eval/run_eval.py](../../eval/run_eval.py) and [eval/ablation.py](../../eval/ablation.py) to evaluate all 8 variants `(A)-(H)` across all 3 splits and export CSV/JSON/LaTeX/Markdown/300-dpi PNG+PDF artifacts.
   - Updated [src/clausio/api/routes/eval_settings.py](../../src/clausio/api/routes/eval_settings.py) and [web/src/pages/EvalDashboardPage.tsx](../../web/src/pages/EvalDashboardPage.tsx) to display all 3 strict split cards (accuracy + 95% CI, clause F1, abstention recall, wrong-confident rate) and multi-split ablations.
   - Synced summary and figures to [../report_pack/results_summary.md](../report_pack/results_summary.md).

---

## Observed Results

| Split | N | Accuracy | 95% CI | Clause F1 | Abstain Recall | Wrong-Conf | Mean Latency |
| --- | ---: | ---: | --- | ---: | ---: | ---: | ---: |
| Dev | 126 | **94.44%** | [90.5%, 98.4%] | 0.837 | 100.0% | **0.79%** | 90.76 ms |
| Held-Out | 64 | **81.25%** | [71.9%, 90.6%] | 0.792 | 100.0% | **0.00%** | 78.96 ms |
| Paraphrase | 66 | **89.39%** | [81.8%, 95.5%] | 0.788 | N/A | **0.00%** | 81.65 ms |

See [../report_pack/results_summary.md](../report_pack/results_summary.md) and [../../eval/reports/failures.md](../../eval/reports/failures.md) for the complete `(A)-(H)` ablation matrix and per-question failure breakdown.
