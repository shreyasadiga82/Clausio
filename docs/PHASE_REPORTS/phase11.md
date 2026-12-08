# Phase 11 Report: Universal Clause Compiler, Concept Induction & Curated Pack Decoupling

## What Was Built
1. **Universal Clause Compiler ([universal.py](../../src/clausio/extract/universal.py)):**
   - Deterministic rule compiler recognizing normative English structure with zero NLP, zero RAG, and zero per-document patterns:
     - Term definitions (`"X" means Y` / `is defined as`), named rule title prefixes (`Title: Normative sentence`), modal polarity (`shall not`, `must not`, `ineligible`, `under no circumstances ... permitted` strict priority 12 vs positive entitlements/eligibility/obligations), condition splitters (`if`, `when`, `where`, `provided that`, `unless`, `who has`, `within N days`, `between X and Y`), comparators (`does not exceed` / `not exceed` -> `<=`, `>=`, `<`, `>`, postfix `or more/less`), conjunction/disjunction (`and`, `or`, `either ... or`, enumerations `(a)(b)(c)`), percentage-of-amount rates, temporal deadlines, and `notwithstanding` / `subject to` / `as per` cross-reference exception/dependency links.
   - Multi-column numeric range tables automatically compile into range-bracket rules (`BetweenLiteral`) inside [engine.py](../../src/clausio/extract/engine.py).
2. **Document-Driven Concept Induction ([bootstrap.py](../../src/clausio/kb/bootstrap.py)):**
   - Automatically induces `Concept` objects, lexical synonyms, value types (`numeric`, `currency`, `duration`, `boolean`, `string`), askable inputs vs derived outcomes, and canonical units (`%`, `INR`, `days`, `months`) from extracted rules, defined terms, and table headers.
3. **Curated Pack Demotion & Source Scrubbing:**
   - Moved domain-specific sample packs into optional examples directories: [patterns/examples/corpus_policies.yaml](../../patterns/examples/corpus_policies.yaml), [rules/examples/corpus_bridge.rl](../../rules/examples/corpus_bridge.rl), and [ontology/examples/](../../ontology/examples/).
   - Updated [state.py](../../src/clausio/api/state.py), [ontology.py](../../src/clausio/kb/ontology.py), and [patterns.py](../../src/clausio/extract/patterns.py) so core ingestion runs purely on the universal compiler + induced ontology when curated examples are disabled (`include_examples=False`).
   - Removed literal sample predicates/comments from [counterfactual.py](../../src/clausio/infer/counterfactual.py), [querylang.py](../../src/clausio/question/querylang.py), [abduce.py](../../src/clausio/infer/abduce.py), and [slots.py](../../src/clausio/question/slots.py). Added repo-wide leakage test [test_no_sample_leakage.py](../../tests/unit/test_no_sample_leakage.py).
4. **Rule Studio Draft Assist ([coverage.py](../../src/clausio/extract/coverage.py), [RuleStudioPage.tsx](../../web/src/pages/RuleStudioPage.tsx), [kb.py](../../src/clausio/api/routes/kb.py)):**
   - Unmatched normative clauses generate a deterministic `suggested_dsl` draft rule inside `ReviewQueue` (`pattern_id="universal_draft"`), displayed beside source text in Rule Studio; Accept/Edit persists approved rules to `rules/accepted_pack.rl` for future re-ingests.
5. **Four New Held-Out Documents & Ground Truth ([data/heldout/labels.json](../../data/heldout/labels.json)):**
   - Created `hr_leave_attendance_policy.docx`, `bank_loan_terms.pdf`, `library_equipment_policy.docx`, and included `assignment_aid201a_spec.docx`.

## Acceptance Verification Results
- **Universal-Only Threshold Retention (3 Original Docs, Zero Curated Packs):** **81.4%** exact threshold signature retention (`48/59` rules; target `>= 80%`), and **98.1%** (`52/53`) clause coverage overlap.
- **Held-Out Generalization ([test_universal_generalization.py](../../tests/unit/test_universal_generalization.py)):** **94.7%** rule recall (`18/19`, target `>= 60%`) and **94.7%** rule precision (`18/19`, target `>= 85%`), with automatic ontology concept/unit induction (`%`, `INR`, `days`, `months`).
- **Draft Queue & Persistence:** Every unmatched normative clause enters `ReviewQueue` with `suggested_dsl`; Rule Studio Edit persists to `accepted_pack.rl`.
- **Zero Sample Leakage ([test_no_sample_leakage.py](../../tests/unit/test_no_sample_leakage.py)):** Verified zero corpus document sentences in `src/`.
- **Quality Gates:** `ruff`, `mypy`, `tsc --noEmit`, `vite build`, and full `pytest` suite green.
