# Clausio — Implementation Assumptions

This file records conservative engineering interpretations made during implementation in accordance with `docs/MASTER_CONTEXT.md`.

## Phase 0 Assumptions
1. **Windows / `make` execution:** GNU `make` is not preinstalled in the default Windows PowerShell environment (`Makefile` targets use `.venv/Scripts/*` for Windows compatibility). All targets in `Makefile` are standard GNU Make syntax and can be run via `make` when GnuWin32/MSYS2/WSL `make` is available, or directly via `.venv\Scripts\pytest`, `.venv\Scripts\ruff`, `.venv\Scripts\mypy`, and `npm`.
2. **Corpus PDF generation:** `reportlab` is included in `pyproject.toml` dependencies solely to generate realistic, multi-page, text-selectable PDF documents (`data/corpus/scholarship_fee_policy.pdf`) with clean table borders and page headers/footers that `pdfplumber` can verify deterministically.
3. **Package placeholders in Phase 0:** Only `__init__.py` files are created under `src/clausio/` submodules during Phase 0 so that no stub implementations exist for Phases 1–7. Gold dataset validation in Phase 0 uses a Pydantic v2 `GoldDataset` schema in `tests/unit/test_gold_schema.py` until `kb/schema.py` is implemented in Phase 2.
4. **Gold Question Schema:** Each `data/gold/<doc>.json` file holds `doc_id`, `document_file`, and a `questions` array. Each question record includes `id`, `doc_id`, `question`, `category` (one of the 12 mandated categories), `expected_answer`, `expected_verdict` (`yes|no|numeric|text|abstain|clarify`), `expected_proof_clauses` (`list[str]`), `scenario_facts` (`list[str]`, used for `what_if`, `why_not`, `requirement`, `comparison`), and `notes`.
5. **No NLP/RAG check:** Phase 0 includes an automated import/dependency guard test verifying that no forbidden packages (`spacy`, `nltk`, `transformers`, `sentence_transformers`, `langchain`, `llama_index`, `chromadb`, `faiss`, `rank_bm25`, `sklearn`) are installed or imported by `clausio`.
