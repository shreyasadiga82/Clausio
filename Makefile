ifeq ($(OS),Windows_NT)
	VENV_BIN := .venv/Scripts
	PY := .venv/Scripts/python.exe
	START_DEMO := powershell -ExecutionPolicy Bypass -File start.ps1
else
	VENV_BIN := .venv/bin
	PY := .venv/bin/python
	START_DEMO := bash start.sh
endif

PIP := $(VENV_BIN)/pip
PYTEST := $(VENV_BIN)/pytest
RUFF := $(VENV_BIN)/ruff
MYPY := $(VENV_BIN)/mypy
UVICORN := $(VENV_BIN)/uvicorn
CLAUSIO := $(VENV_BIN)/clausio

.PHONY: setup build-web demo smoke doctor test lint eval run-api run-web

setup:
	python -m venv .venv
	$(PIP) install -e ".[dev]"
	cd web && npm ci && npm run build

build-web:
	cd web && npm run build

demo:
	$(START_DEMO)

doctor:
	$(CLAUSIO) doctor

smoke:
	$(PYTEST) tests/e2e/test_smoke_demo.py -v

test:
	$(PYTEST) --cov=clausio --cov-report=term-missing

lint:
	$(RUFF) check src tests eval
	$(RUFF) format --check src tests eval
	$(MYPY) src
	cd web && npx tsc --noEmit

run-api:
	$(UVICORN) clausio.api.main:app --reload --host 127.0.0.1 --port 8000

run-web:
	cd web && npm run dev

eval:
	$(PY) -m eval.run_eval
