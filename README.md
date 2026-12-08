# Clausio

**Clausio** is an explainable Document Question Answering system built on explicit Knowledge Representation (KR) and logical inference. It ingests rule-heavy regulatory documents (`DOCX`, `PDF`, `TXT`), builds an inspected Knowledge Base of facts, defeasible rules, exceptions, and an ontology, and answers questions with deterministic proof trees, clause citations, transparent confidence scores, and fail-safe abstention.

> **Hard Constraint Guarantee:** Zero NLP, zero RAG, zero embeddings, zero vector databases, zero TF-IDF/BM25, and zero LLM calls exist in the core extraction, matching, retrieval, or reasoning pipeline. An optional local OpenAI-compatible rephraser is isolated and **OFF by default**, and every answer metric works cleanly with it disabled.

## Run the Demo in 3 Commands

Zero `.env` setup or login is required — Demo Mode starts on port `8000` with three sample policy documents preloaded and serves both the FastAPI backend and built React UI on a single port.

**Linux / macOS:**
```bash
python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
(cd web && npm ci && npm run build)
./start.sh
```

**Windows (PowerShell):**
```powershell
python -m venv .venv ; .venv\Scripts\pip install -e ".[dev]"
cd web ; npm ci ; npm run build ; cd ..
.\start.ps1
```

Once running, open [http://127.0.0.1:8000](http://127.0.0.1:8000) (or `make demo`).

## CLI & Verification Commands

```bash
# Self-check runtime, dependencies, web build, corpus, and data permissions
clausio doctor

# Ask a question from the CLI with proof tree and citations
clausio ask "Can a student with 68% attendance and approved Medical Leave sit the exam?" --rules rules/corpus_bridge.rl

# Run smoke suite (fresh demo server + Playwright browser flows)
make smoke

# Run unit, integration, and E2E test suite + deterministic gold evaluation
make test
make eval
```

To enable role-separated multi-user accounts, SMTP OTP, and OAuth2, set `CLAUSIO_AUTH=on` (see `.env.example`).

## Documentation Map
- [IEEE Assignment Report (PDF)](report/Clausio_IEEE_Report.pdf) & [Word (.docx)](report/Clausio_IEEE_Report.docx)
- [Architecture Overview](docs/ARCHITECTURE.md)
- [Algorithms & Complexity](docs/ALGORITHMS.md)
- [Implementation Assumptions](docs/ASSUMPTIONS.md)
- [Course Outcomes Justification](docs/JUSTIFICATION.md)
- [Limitations & Scope](docs/LIMITATIONS.md)
- [6-Minute Live Demo Script](demo/script.md) & [1-Page Cheat Sheet](demo/cheat_sheet.md)
- [Viva Q&A Guide (40 Questions)](docs/VIVA.md)
- [Submission Report Pack](docs/report_pack/results_summary.md)
- [Phase Reports (10–14)](docs/PHASE_REPORTS/phase14.md)
