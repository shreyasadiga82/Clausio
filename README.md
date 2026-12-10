<div align="center">

# Clausio

### Answers you can inspect. Reasoning you can trust.

An explainable document question-answering system for rule-heavy policies and regulations.
Clausio turns documents into an inspectable knowledge base, then answers questions with
logical reasoning, proof trees, and clause-level citations.

[Quick start](#quick-start) · [How it works](#how-it-works) · [Commands](#cli--checks) · [Documentation](#documentation)

</div>

---

## Why Clausio?

Most document chat systems retrieve similar-looking passages and ask a language model to respond.
Clausio takes a different approach: it represents extracted knowledge as facts and rules, applies
explicit logical inference, and shows how each answer was reached.

| | Clausio |
| --- | --- |
| **Knowledge** | Facts, defeasible rules, exceptions, and ontology concepts |
| **Reasoning** | Deterministic logical inference with proof trees |
| **Evidence** | Clause citations linked to source documents |
| **Uncertainty** | Transparent confidence and fail-safe abstention |
| **Core pipeline** | No NLP, RAG, embeddings, vector search, or LLM calls |

An optional local OpenAI-compatible rephraser is isolated from the reasoning pipeline and **off by default**.

## What you can do

- Ask questions about policy and regulatory documents in **DOCX, PDF, and TXT** formats.
- Inspect the extracted knowledge base, ontology, and rules before relying on an answer.
- Follow proof trees and source-clause citations to understand how an answer was derived.
- Explore what-if scenarios, missing requirements, and why a rule did not apply.
- Work through the CLI, REST API, or the React web application.

## Quick start

**Requirements:** Python 3.11 or newer, Node.js, and npm.

The demo starts with sample policy documents. No `.env` file, account, or external model is required.

<details open>
<summary><strong>Linux / macOS</strong></summary>

```bash
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
(cd web && npm ci && npm run build)
./start.sh
```

</details>

<details>
<summary><strong>Windows (PowerShell)</strong></summary>

```powershell
python -m venv .venv
.venv\Scripts\pip install -e ".[dev]"
cd web
npm ci
npm run build
cd ..
.\start.ps1
```

</details>

When the server is ready, open **[http://127.0.0.1:8000](http://127.0.0.1:8000)**. The FastAPI backend and built web app are served together.

## How it works

```mermaid
flowchart LR
    DOC["DOCX / PDF / TXT"] --> ING["Read documents<br/>and structure clauses"]
    ING --> EXT["Extract facts<br/>with declarative patterns"]
    RULES["Rules + ontology"] --> KB["Inspectable knowledge base"]
    EXT --> KB
    Q["Your question"] --> MATCH["Normalize and match<br/>concepts and intent"]
    KB --> MATCH
    MATCH --> INF["Logical inference<br/>and rule evaluation"]
    INF --> OUT["Answer + proof tree<br/>+ clause citations"]
```

Knowledge and domain rules live in declarative YAML and Rule DSL files, separate from the core engine.
Answers are composed deterministically; when the available evidence is insufficient, Clausio can
abstain rather than invent a response.

## CLI & checks

After installation, run a self-check or ask a question directly:

```bash
# Check runtime, dependencies, web build, corpus, and data permissions
clausio doctor

# Ask a question and inspect its proof tree and citations
clausio ask "Can a student with 68% attendance and approved Medical Leave sit the exam?" \
  --rules rules/corpus_bridge.rl
```

Common project commands (run from the repository root):

| Command | Purpose |
| --- | --- |
| `make smoke` | Start a fresh demo server and exercise browser flows |
| `make test` | Run unit, integration, and end-to-end tests with coverage |
| `make eval` | Run the deterministic gold evaluation |
| `make lint` | Run Python formatting/lint/type checks and the web TypeScript check |
| `make run-api` | Start the API for development |
| `make run-web` | Start the web app for development |

## Documentation

- [Architecture overview](docs/ARCHITECTURE.md) — modules and end-to-end reasoning flow
- [Algorithms & complexity](docs/ALGORITHMS.md)
- [Assumptions](docs/ASSUMPTIONS.md) and [limitations](docs/LIMITATIONS.md)
- [6-minute demo script](demo/script.md) and [cheat sheet](demo/cheat_sheet.md)
- [Viva Q&A guide](docs/VIVA.md)
- [IEEE assignment report (PDF)](report/Clausio_IEEE_Report.pdf) and [Word document](report/Clausio_IEEE_Report.docx)
- [Course outcomes justification](docs/JUSTIFICATION.md)
- [Submission results summary](docs/report_pack/results_summary.md)
- [Phase reports](docs/PHASE_REPORTS/phase14.md)

## Optional authentication

Demo Mode runs without authentication. To enable role-separated accounts, SMTP OTP, and OAuth2,
set `CLAUSIO_AUTH=on` and configure the required values in [`.env.example`](.env.example).
