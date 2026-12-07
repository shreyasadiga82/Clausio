# Phase 7 Report: FastAPI Backend, CLI, and React Frontend

## What Was Built
1. **FastAPI REST Backend (`src/clausio/api/`)**:
   - `main.py`, `schemas.py`, `state.py`, and modular `routes/{documents,kb,qa,eval_settings}.py`.
   - Endpoints: `GET /health`, `POST /documents`, `GET /documents`, `GET /documents/{doc_id}`, `GET /kb`, `GET /rules`, `PUT /rules`, `POST /rules/test`, `POST /ask`, `POST /whatif`, `POST /explain`, `POST /requirement`, `GET /consistency`, `GET /extraction/report`, `POST /review/{item_id}`, `GET /eval/results`, `POST /eval/run`, `GET /settings`, `PUT /settings`.
   - OpenAPI docs enabled, CORS configured, `X-Request-ID` header + structured request latency logs.
2. **CLI (`src/clausio/cli.py`)**: Full `clausio` Typer + Rich command suite (`ingest`, `extract`, `ask`, `explain`, `eval`).
3. **Curated Bridge Rules (`rules/corpus_bridge.rl`)**: Declarative Rule DSL bridge rules combining multi-clause criteria cleanly in data files.
4. **React + TypeScript + Tailwind SPA (`web/`)**:
   - 8 interactive pages: `WorkspacePage` (drag-drop upload, clause tree + tables, highlight jump), `KBExplorerPage` (Cytoscape.js graph with filters/search/click-through), `RuleStudioPage` (DSL editor, validation, Test-a-Rule sandbox, Review Queue, KB history), `AskPage` (chat Q&A, collapsible `ProofTreeView`, citations, confidence badges, `"How I understood your question"`, clarification options, session facts sidebar, typed `querylang`, isolated LLM box), `WhatIfPage` (live sliders, minimal counterfactual flip, numeric requirement solver), `ConsistencyPage` (severity-ranked audit + source links), `EvalDashboardPage` (Recharts category bar chart + metrics + failure table), and `SettingsPage` (thresholds + OFF-by-default LLM warning/toggle).

## Files Created / Modified
- `src/clausio/api/{__init__.py,main.py,schemas.py,state.py}`
- `src/clausio/api/routes/{documents.py,kb.py,qa.py,eval_settings.py}`
- `src/clausio/cli.py`, `rules/corpus_bridge.rl`
- `web/vite.config.ts`, `web/src/vite-env.d.ts`, `web/src/App.tsx`
- `web/src/types/clausio.ts`, `web/src/api/client.ts`
- `web/src/components/{ProofTreeView.tsx,CytoscapeKBGraph.tsx}`
- `web/src/pages/{WorkspacePage,KBExplorerPage,RuleStudioPage,AskPage,WhatIfPage,ConsistencyPage,EvalDashboardPage,SettingsPage}.tsx`
- `tests/integration/test_api.py`, `tests/e2e/test_e2e_app.py`
- `docs/PHASE_REPORTS/phase7.md`

## How to Run
```powershell
# Backend API
.venv\Scripts\uvicorn clausio.api.main:app --reload --host 127.0.0.1 --port 8000
# Frontend UI
cd web; npm run dev
# Tests
.venv\Scripts\pytest tests\integration tests\e2e -v
```

## Test & Verification Results
- `pytest tests\integration tests\e2e`: **3 passed in 24.74s** (full API surface, CLI commands, document upload -> reasoning -> abstention lifecycle, built React bundle check).
- `web` build (`npx tsc --noEmit && npm run build`): **0 errors**, built in 11.89s.
- `mypy src`: **0 issues** across 55 source files; `ruff`: **0 issues**.

## Known Limits & Assumptions
- Playwright headless browser automation was not separately installed in the offline environment; E2E UI verification covers TypeScript strict build (`tsc -b`), Vite production bundle output, and full FastAPI backend lifecycle integration (`tests/e2e/test_e2e_app.py`).
