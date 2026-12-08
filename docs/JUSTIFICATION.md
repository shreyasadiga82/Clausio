# Design Justification & Course Outcome Mapping (AID201A)

## Problem Motivation
Academic, financial, and conduct regulations require **exact accountability**: answers must never hallucinate thresholds, invert numeric exceptions, or fabricate citations. Probabilistic LLM/RAG pipelines fail silently when:
1. A rule is defeated by a higher-priority exception on another page (e.g., *Attendance < 75%* Clause `4.2` overridden by *Medical Leave 65–74%* Clause `4.3`, which itself is defeated by strict floor `< 60%` Clause `4.5`).
2. Multi-hop arithmetic and table conditions span clauses (e.g., `late_fee = 2500 + (days - 15) * 100` in Clause `4.3` vs cancellation `> 30 days` in Clause `4.4`).
3. Out-of-scope queries require **fail-safe abstention** (`"Not found in the document."`) instead of fluent hallucination.

## Mapping to Course Outcomes (CO-1 to CO-5)

| Course Outcome | How Clausio Realizes It | Evidence in Code & Evaluation |
| :--- | :--- | :--- |
| **CO-1: Problem Formulation & State/Search Representation** | Formulates document QA as theorem-proving and constraint-satisfaction search over structured `Fact` / `Rule` / `Concept` states rather than fuzzy text retrieval. | [src/clausio/kb/schema.py](../src/clausio/kb/schema.py), [src/clausio/infer/backward.py](../src/clausio/infer/backward.py), `305+` automated tests. |
| **CO-2: Knowledge Representation & Ontologies** | Separates domain-agnostic engine from declarative Rule DSL, document-induced concepts, and `is-a` ontology closure with line-accurate validation. | [src/clausio/extract/universal.py](../src/clausio/extract/universal.py), [src/clausio/kb/bootstrap.py](../src/clausio/kb/bootstrap.py), [src/clausio/kb/dsl.py](../src/clausio/kb/dsl.py). |
| **CO-3: Logical Inference, Unification & Non-Monotonic Reasoning** | Implements Robinson unification with occurs check, tabled SLD resolution, semi-naive forward chaining, stratified NAF, arithmetic/aggregates, and Nute-style defeasible `priority` + `exception_of` defeat. | [src/clausio/infer/](../src/clausio/infer/defeasible.py); disabling inference in Ablation (C) drops Dev accuracy by `-65.9%` (`94.4% -> 28.6%`). |
| **CO-4: Constraint Solving, Abduction & Explainability** | Provides Why-Not rule diagnostics, minimal missing-fact abduction (`need_info`), counterfactual diffs, interval CSP requirement solver, span highlighting, and formal proof trees. | [src/clausio/infer/solver.py](../src/clausio/infer/solver.py), [src/clausio/infer/whynot.py](../src/clausio/infer/whynot.py), [src/clausio/infer/abduce.py](../src/clausio/infer/abduce.py). |
| **CO-5: Empirical Evaluation, Ablation & Engineering Rigor** | Runs SHA-256 frozen multi-split evaluation (`Dev=126`, `Held-Out=64`, `Paraphrase=66`) with strict scoring, 95% bootstrap CIs, `(A)-(H)` ablations, and `100k`-rule scaling checks. | [eval/run_eval.py](../eval/run_eval.py): `94.44%` Dev, `81.25%` Held-Out, `89.39%` Paraphrase, `0.383 ms` indexed query at `100k` rules, `0.79%`/`0.00%` wrong-confident rate. |
