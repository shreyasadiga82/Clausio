# Clausio Architecture

## Overview
Clausio is a deterministic, domain-agnostic, explainable Document Question Answering system built on explicit Knowledge Representation (KR) and logical inference. **No NLP, embeddings, vector databases, BM25/TF-IDF, or LLMs exist in the core pipeline.**

## Pipeline

```
Document (DOCX / PDF / TXT)
  │
  ▼  [ingest/]  Structure & Table Parser
Clause Tree + Tables + Cross-References (with Provenance)
  │
  ▼  [extract/]  Declarative YAML Pattern Engine + Numeric/Unit Parser
Facts + Rules (strict / defeasible) + Exceptions + Coverage Report
  │
  ▼  [kb/]  Knowledge Base Store + Ontology + Rule DSL + Static Validator
Indexed KB (JSON) + Consistency & Validation Reports
  │
  ├──◄── [question/]  Normalize → Concept Trie → Damerau-Levenshtein Fuzzy
  │                   → Intent Templates → Slot Filling → Query Compiler
  │                   → Multi-Turn Dialogue State
  │
  ▼  [infer/]  Unification + Tabled Backward Chaining + Semi-Naive Forward
  │            + Defeasible Priorities + NAF + Aggregates + Abduction
  │            + Counterfactuals + Interval CSP Requirement Solver
Proof Tree + Defeated Rules + Answer Bindings / Missing Facts
  │
  ▼  [answer/]  Deterministic Templates + Confidence Formula + Abstention
Answer Card (Verdict, Proof Tree, Citations, Confidence)
  └── Optional OFF-BY-DEFAULT Local LLM Rephraser (isolated post-answer UI box)
```

## Module Responsibilities
- `src/clausio/ingest/`: Format readers (`reader.py`), hierarchical clause tree & cross-reference resolution (`structure.py`), table extraction with merged-cell & unit hints (`tables.py`).
- `src/clausio/kb/`: Pydantic v2 data models (`schema.py`), indexed JSON store with versioning & diff (`store.py`), ontology is-a closure/synonyms/units (`ontology.py`), recursive-descent Rule DSL parser & pretty-printer (`dsl.py`), static validation (`validate.py`).
- `src/clausio/extract/`: Declarative pattern engine (`engine.py`, `patterns.py`), numeric/currency/duration normalization (`numeric.py`), extraction coverage metrics (`coverage.py`), human review queue (`review.py`).
- `src/clausio/infer/`: Logical terms & substitution (`terms.py`, `unify.py`), tabled SLD resolution (`backward.py`, `tabling.py`), semi-naive forward chaining (`forward.py`), arithmetic/aggregates/builtins (`builtins.py`), defeasible priorities (`defeasible.py`), proof trees (`proof.py`), why-not analysis (`whynot.py`), abduction (`abduce.py`), minimal counterfactuals (`counterfactual.py`), numeric interval/CSP requirement solver (`solver.py`), consistency probing (`consistency.py`).
- `src/clausio/question/`: Deterministic normalization (`normalize.py`), concept trie (`trie.py`), Damerau-Levenshtein fuzzy matcher (`fuzzy.py`), declarative intent scoring (`intents.py`), slot filling (`slots.py`), unit handling (`units.py`), dialogue context & clarifications (`dialogue.py`), typed query language (`querylang.py`).
- `src/clausio/answer/`: Deterministic answer composition (`templates.py`, `compose.py`), transparent confidence scoring & abstention (`confidence.py`), isolated optional LLM rephraser (`llm_adapter.py`).
- `src/clausio/api/` & `src/clausio/cli.py`: FastAPI REST server and Typer/Rich CLI.
- `web/`: React + Vite + TypeScript + Tailwind SPA with Cytoscape.js KB graph, proof trees, Rule Studio, What-If Simulator, Consistency Center, and Evaluation Dashboard.
