# Phase 10 Report: Demo-First Boot, Stabilization & Repository Hygiene

## What Was Built
1. **Default Demo-First Mode ([main.py](../../src/clausio/api/main.py), [state.py](../../src/clausio/api/state.py), [auth.py](../../src/clausio/api/routes/auth.py)):**
   - `create_app()` and module-level `app` default to `require_auth=False` and `preload_corpus=True` so Clausio starts directly with all three sample documents preloaded and zero login friction.
   - Authentication (`AuthPage`, email OTP, Google/GitHub OAuth2, `AccountPage`, `AdminUsersPage`, `UserHistoryPage`) remains cleanly gated behind `CLAUSIO_AUTH=on` (`env_auth_enabled()`).
   - Fixed `GET /auth/status` provider field alignment (`smtp_configured`, `google_configured`, `github_configured` alongside `smtp`, `google`, `github`) and added `demo_mode` + clause counts to `GET /health`.
2. **Single-Port Built Frontend Serving & Cross-Platform Launchers ([start.ps1](../../start.ps1), [start.sh](../../start.sh), [Makefile](../../Makefile)):**
   - FastAPI serves the built React SPA (`web/dist`) directly on port `8000` with `Vary: Accept` + `Cache-Control: no-store` on HTML fallback responses and explicit `Accept: application/json` headers in [client.ts](../../web/src/api/client.ts), preventing browser HTML/JSON cache collisions on shared route paths (`/kb`, `/rules`, `/settings`) across deep-link reloads.
   - `start.ps1` (Windows) and `start.sh` (Linux/macOS) automatically create `.venv`, install deps, build `web/dist` if missing, wait for `/health`, and open the browser on port `8000` (no Vite server needed in demo mode).
3. **Frontend Demo-Mode Isolation & Hardening ([App.tsx](../../web/src/App.tsx), [ClausioContext.tsx](../../web/src/context/ClausioContext.tsx), [AppShell.tsx](../../web/src/components/AppShell.tsx), [CommandPalette.tsx](../../web/src/components/CommandPalette.tsx), [SettingsPage.tsx](../../web/src/pages/SettingsPage.tsx), [WhatIfPage.tsx](../../web/src/pages/WhatIfPage.tsx), [HomePage.tsx](../../web/src/pages/HomePage.tsx)):**
   - Hides login, avatar/account cards, Users/History/Account navigation, and Auth status boxes when `demo_mode=true`.
   - Added `POST /workspace/load-samples`, `loadingWorkspace` / `workspaceError` guards on `WhatIfPage`, `MAX_UPLOAD_BYTES` (`20 MB` HTTP `413`), 0-byte empty upload rejection (`400`), and malformed file error handling in [documents.py](../../src/clausio/api/routes/documents.py).
4. **CLI Self-Check (`clausio doctor`) ([cli.py](../../src/clausio/cli.py)):**
   - Checks Python >= 3.11, required core packages, sample corpus files, `web/dist/index.html`, and writable `data/` with actionable fix hints.
5. **Single-Port Smoke Test & Repository Hygiene ([test_smoke_demo.py](../../tests/e2e/test_smoke_demo.py), [.gitignore](../../.gitignore), [.env.example](../../.env.example), [pyproject.toml](../../pyproject.toml), [README.md](../../README.md)):**
   - Replaced all `file:///` absolute paths across `docs/` and `README.md` with relative links, untracked `*.tsbuildinfo`, pinned upper/lower bounds in `pyproject.toml`, simplified `.env.example`, and put **"Run the Demo in 3 Commands"** at the top of `README.md`.

## Acceptance Verification Results
- **`clausio doctor`:** All 5 checks passed (`Python 3.11.9`, core deps, 3/3 sample docs, `web/dist/index.html`, writable `data/`).
- **`make smoke` (`tests/e2e/test_smoke_demo.py`):** Passed on a clean random port (`zero .env`, single-port FastAPI + `web/dist`), testing Home (3 docs, no login), 5 API + 5 UI questions, What-If (`Run Simulation`), Requirement Solver, Consistency check, DOCX/PDF/TXT + invalid/empty/`>20MB` upload guards, Rule Studio syntax error handling (`422`), Reset Workspace / Load Samples / Export & Import KB, Command Palette, keyboard shortcuts (`?`, `Ctrl+K`), deep-link reloads across all 9 routes, zero console errors, zero uncaught page errors, zero unexpected HTTP >= 400 responses, and zero horizontal overflow.
- **Lints, Types & Web Build:** `ruff check`, `ruff format --check`, `mypy src`, `tsc --noEmit`, `vite build` clean.
- **Full Suite:** All unit, integration (`CLAUSIO_AUTH=on` via explicit `require_auth=True`), and E2E tests passed.

## Conservative Assumptions
- Recorded in [docs/ASSUMPTIONS.md](../ASSUMPTIONS.md) (dark-only UI preservation per earlier user instruction vs `CLAUSIO_AUTH` opt-in).
