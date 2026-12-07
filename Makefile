PYTHON := .venv/Scripts/python
PIP := .venv/Scripts/pip
PYTEST := .venv/Scripts/pytest
RUFF := .venv/Scripts/ruff
MYPY := .venv/Scripts/mypy
UVICORN := .venv/Scripts/uvicorn

.PHONY: setup test lint run-api run-web eval

setup:
	python -m venv .venv
	$(PIP) install -e ".[dev,llm]"
	cd web && npm install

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
	$(PYTHON) -m eval.run_eval
