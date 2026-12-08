# Phase 13 Report: Depth Upgrades

## Summary

Phase 13 upgraded interactive explainability, multi-turn dialogue reasoning, cross-document comparison, live rule authoring, and query latency verification across the full 3-document stack without disturbing the frozen Phase 12 evaluation accuracy (`94.44%` Dev / `81.25%` Held-Out / `89.39%` Paraphrase).

---

## Deliverables Implemented

1. **Exact Sentence Span Highlighting ([SourceViewerDrawer.tsx](../../web/src/components/SourceViewerDrawer.tsx), [ClausioContext.tsx](../../web/src/context/ClausioContext.tsx)):**
   - Added `spanText?: string` to `SourceTarget` and `openSourceViewer`.
   - Implemented deterministic substring/anchor matching (`findSpanMatch` + `HighlightedClauseText`) wrapping the exact cited sentence in `<mark id="clausio-highlighted-span">` with center smooth-scrolling and an `"Exact sentence highlighted"` indicator.

2. **Interactive `"Why not this rule?"` Proof Drawer ([qa.py](../../src/clausio/api/routes/qa.py), [schemas.py](../../src/clausio/api/schemas.py), [ProofTreeView.tsx](../../web/src/components/ProofTreeView.tsx)):**
   - Added `POST /explain/rule` (`explain_specific_rule`) returning `RuleWhyNotResponse`: rule status (`fired`, `defeated`, `failed_premise`, `other`), failing premise or defeating exception rule, canonical DSL text, and ranked sibling rules competing on the same head predicate.
   - Upgraded [defeasible.py](../../src/clausio/infer/defeasible.py) Pass 1 (`resolve_defeasible`) to execute `exception_of` overrides in descending priority order and match multi-slot outcome predicates (e.g. `scholarship_eligible(S, tier, amount)`) by subject prefix so higher-priority exception chains (`3.5 -> 3.4 -> 3.1`) resolve accurately.
   - Added interactive node selection and the `"Why not this rule?"` diagnostic drawer in `ProofTreeView`.

3. **Multi-Turn Conversational Follow-Ups ([dialogue.py](../../src/clausio/question/dialogue.py), [slots.py](../../src/clausio/question/slots.py)):**
   - Added `_FOLLOWUP_TURN_RE` detection, `last_intent` state persistence, numeric/metric inheritance across dialogue turns (`"and if my attendance were 80?"`, `"what if I also have medical leave approved?"`), and synthetic `TrieMatch` injection when the target goal predicate is inherited from the active session turn.
   - Fixed [bootstrap.py](../../src/clausio/kb/bootstrap.py) so `NumTerm` predicates (`active_backlogs(S, 0)`) are never misclassified or overwritten as `boolean` during ontology induction.

4. **Cross-Document Comparison & Aggregation ([compose.py](../../src/clausio/answer/compose.py)):**
   - Added `_CROSS_DOC_Q_RE` / `_cross_document_compare()` comparing matching numeric rules and facts across `>= 2` document IDs (e.g. `"Which policy has the higher penalty?"` comparing penalties across documents with explicit multi-document provenance citations).

5. **`"Teach Clausio"` DSL Authoring & Before/After Diff ([kb.py](../../src/clausio/api/routes/kb.py), [AskPage.tsx](../../web/src/pages/AskPage.tsx)):**
   - Added `POST /rules/teach` (`teach_rule_and_reask`) validating a new or updated Rule DSL statement, registering any new head concept in the ontology, applying the rule, and returning `TeachRuleResponse` with both `before_card` and `after_card`.
   - Added the `"Teach Clausio"` drawer in `AskPage` with Rule DSL editor, `"Apply Rule & Re-Ask"`, and side-by-side Before vs After diff badges.

6. **Demo & Performance Verification ([demo/script.md](../../demo/script.md), [perf.md](../../eval/reports/perf.md)):**
   - Updated the live demo script with exact span click, follow-up refinement, cross-document comparison, rule diagnostic, and live Teach Clausio steps.
   - Verified warm 3-document query latency across all `N=126` dev questions: `mean = 93.80 ms`, `p50 = 76.96 ms`, **`p95 = 239.80 ms`** (`< 300 ms`), `max = 393.23 ms`.

---

## Verification Summary

- [test_phase13_depth.py](../../tests/unit/test_phase13_depth.py) & [test_phase13_ui.py](../../tests/e2e/test_phase13_ui.py): multi-turn inheritance, cross-document aggregation, `POST /explain/rule` defeat/sibling traces, `POST /rules/teach` before/after diff, p95 latency guard, and headless Playwright UI verification (`#clausio-highlighted-span`, follow-up turn, `"Rule Diagnostic"`, `"Teach Clausio"` diff).
- Re-verified `eval.run_eval` stability (`Dev 94.44%`, `Held-Out 81.25%`, `Paraphrase 89.39%`).
