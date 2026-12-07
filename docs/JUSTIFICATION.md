# Design Justification & Course Outcome Mapping (AID201A)

## Problem Motivation
Academic, financial, and conduct regulations require **exact accountability**: answers must never hallucinate thresholds, invert numeric exceptions, or fabricate citations. Pure LLM/RAG systems rely on probabilistic chunk similarity and suffer when:
1. A rule is defeated by a higher-priority exception on another page (e.g., *Attendance < 75%* Clause `4.2` overridden by *Medical Leave 65–74%* Clause `4.3`, which itself is defeated by the strict floor `< 60%` Clause `4.5`).
2. Multi-hop arithmetic and table conditions combine across clauses (e.g., `late_fee = 2500 + (days - 15) * 100` in Clause `4.3` vs `cancellation > 30 days` in Clause `4.4`).
3. The correct answer to out-of-scope queries is **abstention** ("Not found in the document") rather than fluent guessing.

## Mapping to Course Outcomes (CO-1 to CO-5)

| Course Outcome | How Clausio Realizes It | Evidence in Code & Evaluation |
| :--- | :--- | :--- |
| **CO-1: Problem Formulation & State/Search Representation** | Formulates document QA as theorem-proving and constraint-satisfaction search over structured `Fact` / `Rule` / `Concept` states rather than fuzzy text retrieval. | `src/clausio/kb/schema.py`, `src/clausio/infer/backward.py`, 270+ tests. |
| **CO-2: Knowledge Representation & Ontologies** | Separates domain-agnostic engine from `ontology/*.yaml` (`is-a` hierarchy, canonical units, synonyms) and formal typed Rule DSL (`rules/*.rl`) with line-accurate validation. | `src/clausio/kb/{ontology.py,dsl.py,validate.py}`, 95%+ unit coverage. |
| **CO-3: Logical Inference, Unification & Non-Monotonic Reasoning** | Implements Robinson unification with occurs check, tabled SLD resolution, semi-naive forward chaining, stratified NAF, arithmetic/aggregates, and Nute-style defeasible `priority` + `exception_of` defeat. | `src/clausio/infer/*`, 67.46% accuracy collapse in Ablation (C) when inference is removed. |
| **CO-4: Constraint Solving, Abduction & Explainability** | Provides Why-Not failure diagnostics, minimal missing-fact abduction (`need_info`), counterfactual diffs, numeric interval CSP solver (`solve_requirement`), and formal proof trees with clause citations. | `src/clausio/infer/{whynot.py,abduce.py,solver.py,consistency.py}`, `100.0%` gold accuracy on `why` and `requirement`. |
| **CO-5: Empirical Evaluation, Ablation & Engineering Rigor** | Delivers deterministic 126-question benchmark across 12 reasoning types, component ablation `(A)-(G)`, `100k`-rule stress tests, and zero-NLP strict static typing (`mypy --strict`, `ruff`). | `eval/run_eval.py`, `96.83%` gold accuracy, `100.0%` abstention recall, `0.58 ms` at 100k rules. |
