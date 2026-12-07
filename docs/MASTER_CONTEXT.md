# CLAUSIO — PART 1: GLOBAL CONTEXT

You are the **implementation engineer**. You do NOT make architecture decisions. The architecture, algorithms, folder layout, and acceptance criteria below were designed by the lead planner and are FINAL. If something is unclear, choose the most conservative interpretation, write the assumption in `docs/ASSUMPTIONS.md`, and continue. Never silently simplify a requirement. Never stub a feature and call it done.

## 1.1 Project
**Clausio** is an advanced, explainable **Document Question Answering System based on a Knowledge Base and logical inference**. It reads rule-heavy documents (regulations, policies, handbooks, terms and conditions), builds a Knowledge Base (facts, rules, exceptions, ontology), and answers questions by **reasoning**, showing a proof, the source clause, and a confidence value.

It is an academic submission (AID201A Artificial Intelligence, Assignment 1, 15 marks). Marking: Document Processing & KB Construction (3), Question Processing & Retrieval/Reasoning (7), Answer Generation & Evaluation (5).

## 1.2 HARD CONSTRAINTS (violating any of these fails the assignment)
- **NO NLP techniques and NO RAG** in the core system. Forbidden in core: spaCy, NLTK, transformers, sentence-transformers, embeddings, vector databases, TF-IDF/BM25 retrieval, LangChain, LlamaIndex, any LLM call, any statistical text model, POS tagging, dependency parsing, named-entity recognition.
- Allowed: regex/pattern templates, document-structure parsing, string algorithms (trie, edit distance), knowledge representation, logic programming, unification, forward/backward chaining, graph search, constraint solving, deterministic templates.
- **Optional local LLM** is allowed ONLY as an isolated, clearly labelled, **OFF-BY-DEFAULT** plug-in (see Phase 6). It must never be used for extraction, retrieval, matching, or reasoning. The whole system, all tests, and all evaluation numbers MUST work with the LLM disabled. The UI must label any LLM-phrased text "LLM-rephrased (not part of reasoning)".
- Every extracted item and every answer must carry **provenance** (document, page, clause id).
- Deterministic: same input gives same output. Seed any randomness.

## 1.3 Design goals ("must handle complex tasks")
- **Domain-agnostic**: no hardcoded domain words in the engine. Domain knowledge lives only in data files (`patterns/*.yaml`, `ontology/*.yaml`, `rules/*.rl`).
- Handles: variables, multi-hop chains, negation, exceptions and priorities, numeric constraints, aggregation, counterfactuals, contradictory rules, thousands of rules, multiple documents, multi-turn dialogue.
- Fails safe: when unsure the system **abstains** ("not found in the document") rather than guessing.

## 1.4 Tech stack (fixed)
- Python 3.11+, `pydantic` v2, `pytest`, `pytest-cov`, `python-docx`, `pdfplumber`, `PyYAML`, `networkx`, `matplotlib`, `rich` (CLI), `typer` (CLI).
- Backend: **FastAPI** + `uvicorn`.
- Frontend: **React + Vite + TypeScript + Tailwind**, **Cytoscape.js** (graphs), **Recharts** (charts), **React Flow** or a custom tree component (proof trees).
- Optional LLM: `httpx` to a local OpenAI-compatible endpoint (Ollama / LM Studio). Not required for core.

## 1.5 Folder structure (create exactly this)
```
clausio/
├── docs/                 MASTER_CONTEXT.md, ASSUMPTIONS.md, ARCHITECTURE.md, PHASE_REPORTS/
├── data/
│   ├── corpus/           sample documents (docx/pdf/txt)
│   ├── gold/             gold question sets (json) per document
│   └── kb/               saved knowledge bases (json)
├── patterns/             declarative extraction patterns (yaml)
├── ontology/             concept + synonym definitions (yaml)
├── rules/                hand-written/curated rules (.rl DSL)
├── src/clausio/
│   ├── ingest/           reader.py, structure.py, tables.py
│   ├── kb/               schema.py, store.py, ontology.py, dsl.py, validate.py
│   ├── extract/          engine.py, patterns.py, numeric.py, review.py, coverage.py
│   ├── infer/            terms.py, unify.py, backward.py, forward.py, builtins.py,
│   │                     defeasible.py, proof.py, whynot.py, abduce.py, counterfactual.py,
│   │                     solver.py, consistency.py, tabling.py
│   ├── question/         normalize.py, trie.py, fuzzy.py, intents.py, slots.py,
│   │                     units.py, dialogue.py, querylang.py
│   ├── answer/           templates.py, compose.py, confidence.py, llm_adapter.py
│   ├── api/              main.py, routes/, schemas.py
│   └── cli.py
├── web/                  React app
├── tests/                unit/, integration/, e2e/, benchmarks/
├── eval/                 run_eval.py, ablation.py, stress.py, reports/
└── README.md
```

## 1.5b Core data model (implement exactly)
- `Provenance{doc_id, page, clause_id, span_text}`
- `Concept{id, label, synonyms[], parents[], unit?, value_type}` (ontology with is-a inheritance)
- `Fact{id, predicate, args[], truth: true|false|unknown, source: Provenance, confidence}`
- `Rule{id, head, body[], priority:int, exception_of?: rule_id, source: Provenance, kind: strict|defeasible}`
- Terms: `Atom`, `Var`, `Num(value, unit)`, `Str`, `Compound(functor, args)`
- Body literals: positive atom, `NOT atom` (negation as failure), comparison (`<,<=,>,>=,==,!=`), arithmetic (`is`, `+ - * /`), aggregates (`count, sum, min, max, avg`), `between`.

## 1.5c Rule DSL (implement a parser with line-accurate error messages)
```
rule R12 priority=5 source="4.2":
  IF student(S) AND attendance(S, A) AND A < 75
  THEN exam_eligible(S, no)

rule R12e priority=9 exception_of=R12 source="4.3":
  IF medical_leave_approved(S)
  THEN exam_eligible(S, yes)
```
A higher-priority applicable rule overrides a lower-priority conflicting one (defeasible logic). An `exception_of` rule defeats its target when its body holds.

## 1.6 Engineering standards
- Type hints everywhere, docstrings on every public function, no dead code, no TODO left behind.
- Each module has unit tests; target **>= 85% coverage** on `kb/`, `infer/`, `question/`, `extract/`.
- Use `ruff` + `mypy` (strict on `infer/` and `kb/`); zero errors.
- Every phase ends with: (a) all tests green, (b) a `docs/PHASE_REPORTS/phaseN.md` containing: what was built, files, how to run, test results, known limits, assumptions.
- Never use the network for core features. Never download models.
- Commit message per phase: `phase N: <title>`.

## 1.7 Definition of Done (whole project)
A user can upload a document, see the extracted KB, ask simple and complex questions (including what-if, why, why-not, and "what do I need" questions), get answers with proof trees and citations, view contradictions, edit rules, and see an evaluation dashboard, all with no NLP/RAG/LLM in the core path.
