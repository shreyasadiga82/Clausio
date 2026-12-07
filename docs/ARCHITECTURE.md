# Clausio Architecture

## Overview
Clausio is a deterministic, domain-agnostic, explainable Document Question Answering system built on explicit Knowledge Representation (KR) and logical inference. Domain knowledge lives strictly in declarative YAML and Rule DSL data files (`patterns/*.yaml`, `ontology/*.yaml`, `rules/*.rl`), keeping the core engine (`src/clausio/`) independent of any single domain.

## End-to-End Pipeline

```mermaid
flowchart LR
    DOC["DOCX / PDF / TXT<br/>Corpus Documents"] --> ING["ingest/<br/>Clause Tree + Tables + Cross-Refs"]
    ING --> EXT["extract/<br/>Declarative YAML Patterns + Numeric Parser"]
    EXT --> KB["kb/<br/>Indexed KB + Ontology + Rule DSL + Validator"]
    CUR["patterns/, ontology/, rules/*.rl"] --> KB
    Q["User Question / Dialogue Turn"] --> QPROC["question/<br/>Normalize -> Trie -> Fuzzy -> Intents -> Slots"]
    KB --> QPROC
    QPROC --> INF["infer/<br/>Unify + Tabled Backward / Forward + Defeasible<br/>+ Why-Not / Abduce / CSP Requirement / Conflict"]
    KB --> INF
    INF --> ANS["answer/<br/>Templates + Confidence + Fail-Safe Abstention"]
    ANS --> OUT["AnswerCard + Proof Tree + Citations<br/>(CLI / FastAPI / React UI)"]
    OUT -. "OFF by default (isolated)" .-> LLM["Optional Local LLM Rephraser"]
```

## Reasoning Flow Inside `infer/` and `answer/`

```mermaid
flowchart TD
    CQ["CompiledQuery (goal, mode, facts, target_predicate)"] --> CHK{"goal mapped?"}
    CHK -- No --> ABS["Abstain: Not found in the document"]
    CHK -- Yes --> ROUTE{"Query Mode?"}
    ROUTE -- "lookup / comparison / agg" --> INSPECT["KB Inspection + Aggregates"]
    ROUTE -- "requirement" --> SOLVE{"Has numeric target?"}
    SOLVE -- Yes --> CSP["Interval CSP Requirement Solver"]
    SOLVE -- No --> REQA["Abductive Condition Extraction"]
    ROUTE -- "why_not" --> WN["Why-Not Failed-Premise & Defeat Analyzer"]
    ROUTE -- "ask / what_if / why" --> BC["Tabled Backward Chaining + Defeasible Priorities"]
    BC --> STAT{"Result Status?"}
    STAT -- "true / conflict" --> CARD["Deterministic AnswerCard + Confidence + ProofNode[]"]
    STAT -- "unknown + scenario contradiction" --> WN
    STAT -- "unknown + missing input" --> ABD["Abduce Missing Askable Facts (need_info)"]
```

## Module Responsibilities
- `src/clausio/ingest/`: Format readers (`reader.py`), hierarchical clause tree & cross-reference resolution (`structure.py`), table extraction with merged-cell & unit hints (`tables.py`).
- `src/clausio/kb/`: Pydantic v2 data models (`schema.py`), indexed JSON store with versioning & history (`store.py`), ontology `is-a` closure/synonyms/units (`ontology.py`), recursive-descent Rule DSL parser & formatter (`dsl.py`), static validation (`validate.py`).
- `src/clausio/extract/`: Declarative pattern engine (`engine.py`, `patterns.py`), numeric/currency/duration normalization (`numeric.py`), extraction coverage metrics (`coverage.py`), human review queue (`review.py`).
- `src/clausio/infer/`: Logical terms & substitution (`terms.py`, `unify.py`), tabled SLD resolution (`backward.py`, `tabling.py`), semi-naive forward chaining (`forward.py`), arithmetic/aggregates/builtins (`builtins.py`), defeasible priorities (`defeasible.py`), proof trees (`proof.py`), why-not analysis (`whynot.py`), abduction (`abduce.py`), minimal counterfactuals (`counterfactual.py`), numeric interval/CSP requirement solver (`solver.py`), consistency probing (`consistency.py`).
- `src/clausio/question/`: Deterministic normalization (`normalize.py`), concept trie (`trie.py`), Damerau-Levenshtein fuzzy matcher (`fuzzy.py`), declarative intent scoring (`intents.py`), slot filling (`slots.py`), unit handling (`units.py`), dialogue context & clarifications (`dialogue.py`), typed query language (`querylang.py`).
- `src/clausio/answer/`: Deterministic answer composition (`templates.py`, `compose.py`), transparent confidence scoring & abstention (`confidence.py`), isolated optional LLM rephraser (`llm_adapter.py`).
- `src/clausio/api/` & `src/clausio/cli.py`: FastAPI REST server and Typer/Rich CLI.
- `web/`: React + Vite + TypeScript + Tailwind SPA with Cytoscape.js KB graph, proof trees, Rule Studio, What-If Simulator, Consistency Center, and Evaluation Dashboard.
