# Clausio Architecture Summary (Submission Report Pack)

**Clausio** is a purely symbolic, explainable Document Question Answering system built on explicit Knowledge Representation (KR) and logical inference (zero NLP/RAG/LLMs in the core path).

## System Architecture

```mermaid
flowchart LR
    A["1. Document Ingestion<br/>(DOCX / PDF / TXT)"] --> B["2. Declarative Extractor<br/>(YAML Patterns + Units)"]
    B --> C["3. Knowledge Base<br/>(Ontology + Facts + Rules)"]
    C --> D["4. Query Compiler<br/>(Trie + Damerau-Levenshtein + Intents)"]
    D --> E["5. Inference Engine<br/>(Unify + Tabled SLD + Defeasible)"]
    E --> F["6. Answer Composer<br/>(Templates + Proof Tree + Confidence)"]
    C --> E
    F -. "OFF by default" .-> G["Isolated Local LLM Rephraser"]
```

## Implemented Components
- **Ingestion (`ingest/`):** Clause hierarchy regex/style tree, table parser with merged cells, cross-reference resolver.
- **Extraction (`extract/`):** Deterministic numeric/currency/duration normalizer, YAML pattern rules, coverage tracker, review queue.
- **Knowledge Base (`kb/`):** Typed AST (`Atom`, `Var`, `Num`, `Str`, `Compound`), recursive-descent Rule DSL with line-accurate error reporting, ontology inheritance closure, static validator (arity, cycle, priority consistency).
- **Reasoning (`infer/`):** Unification with occurs check, tabled backward chaining, semi-naive forward chaining, stratified NAF, arithmetic/aggregates, Nute-style defeasible `priority` + `exception_of`, why-not analysis, abduction, counterfactuals, interval CSP requirement solver, conflict prober.
- **QA & Interface (`question/`, `answer/`, `api/`, `web/`):** Trie + Damerau-Levenshtein matcher, multi-turn dialogue state, FastAPI backend, and 8-page React/Cytoscape/Tailwind studio.
