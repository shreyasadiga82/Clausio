# Clausio

**Clausio** is an explainable Document Question Answering system built on explicit Knowledge Representation (KR) and logical inference. It ingests rule-heavy regulatory documents (`DOCX`, `PDF`, `TXT`), builds an inspected Knowledge Base of facts, defeasible rules, exceptions, and an ontology, and answers questions with deterministic proof trees, clause citations, transparent confidence scores, and fail-safe abstention.

> **Hard Constraint Guarantee:** Zero NLP, zero RAG, zero embeddings, zero vector databases, zero TF-IDF/BM25, and zero LLM calls exist in the core extraction, matching, retrieval, or reasoning pipeline. An optional local OpenAI-compatible rephraser is isolated and **OFF by default**, and every answer metric works cleanly with it disabled.

## Quick Start (5 Commands)

```powershell
# 1. Create virtual environment and install project + dev dependencies
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"

# 2. Verify code quality, types, and complete test suite
.venv\Scripts\pytest tests/unit tests/integration tests/e2e

# 3. Run the deterministic 126-question evaluation + ablation + stress suite
.venv\Scripts\python -m eval.run_eval

# 4. Ask a question from the CLI with a proof tree and citations
.venv\Scripts\clausio ask "Can a student with 68% attendance and approved Medical Leave sit the exam?" --rules rules/corpus_bridge.rl

# 5. Launch the FastAPI backend + React UI
.venv\Scripts\uvicorn clausio.api.main:app --reload
# In a second terminal:
cd web && npm install && npm run dev
```

## Key Verified Metrics (LLM Disabled)
- **Overall Gold Accuracy:** **96.83%** across 126 questions (`122/126`) across all 12 categories (all categories `>= 83.3%`, target `>= 85%` overall / `>= 70%` per category).
- **Abstention Recall (Unanswerable):** **100.0%** (`9/9`) with **1.59%** wrong-confident rate.
- **Ablation Proof:** Removing logical inference drops accuracy from **96.83%** to **29.37%** (`-67.46%`); removing fuzzy Damerau-Levenshtein matching drops accuracy to **92.06%** (`-4.76%`).
- **Scalability:** **0.58 ms** warm query latency at **100,000 rules** (`13.13 ms` warm query mean in 10k-rule benchmark suites).

## Documentation Map
- [Architecture Overview](file:///C:/Users/User/Desktop/New%20folder/docs/ARCHITECTURE.md)
- [Algorithms & Complexity](file:///C:/Users/User/Desktop/New%20folder/docs/ALGORITHMS.md)
- [Course Outcomes Justification](file:///C:/Users/User/Desktop/New%20folder/docs/JUSTIFICATION.md)
- [Limitations & Scope](file:///C:/Users/User/Desktop/New%20folder/docs/LIMITATIONS.md)
- [6-Minute Live Demo Script](file:///C:/Users/User/Desktop/New%20folder/demo/script.md)
- [Submission Report Pack](file:///C:/Users/User/Desktop/New%20folder/docs/report_pack/architecture_summary.md)
- [Phase Reports (0-9)](file:///C:/Users/User/Desktop/New%20folder/docs/PHASE_REPORTS/phase9.md)
