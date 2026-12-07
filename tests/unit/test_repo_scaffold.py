"""Phase 0 repository scaffold and no-NLP/RAG guard tests."""

from __future__ import annotations

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]

REQUIRED_DIRS = [
    "docs",
    "docs/PHASE_REPORTS",
    "data/corpus",
    "data/gold",
    "data/kb",
    "patterns",
    "ontology",
    "rules",
    "src/clausio/ingest",
    "src/clausio/kb",
    "src/clausio/extract",
    "src/clausio/infer",
    "src/clausio/question",
    "src/clausio/answer",
    "src/clausio/api/routes",
    "web",
    "tests/unit",
    "tests/integration",
    "tests/e2e",
    "tests/benchmarks",
    "eval/reports",
]

FORBIDDEN_IMPORTS = {
    "spacy",
    "nltk",
    "transformers",
    "sentence_transformers",
    "langchain",
    "llama_index",
    "chromadb",
    "faiss",
    "rank_bm25",
    "sklearn",
    "scikit_learn",
    "openai",
    "anthropic",
}


def test_required_directories_exist() -> None:
    """Verify the repository directory layout matches Section 1.5."""
    for rel in REQUIRED_DIRS:
        assert (ROOT / rel).is_dir(), f"Missing required directory: {rel}"


def test_required_root_files_exist() -> None:
    """Verify core project files exist."""
    for rel in [
        "pyproject.toml",
        "Makefile",
        ".pre-commit-config.yaml",
        "README.md",
        "docs/MASTER_CONTEXT.md",
        "docs/ARCHITECTURE.md",
        "docs/ASSUMPTIONS.md",
        "web/package.json",
    ]:
        assert (ROOT / rel).is_file(), f"Missing required file: {rel}"


def test_no_forbidden_nlp_or_rag_imports() -> None:
    """Ensure no forbidden NLP/RAG libraries are imported in src/clausio."""
    src_dir = ROOT / "src" / "clausio"
    for py_file in src_dir.rglob("*.py"):
        tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    top = alias.name.split(".")[0]
                    assert top not in FORBIDDEN_IMPORTS, f"Forbidden import '{top}' in {py_file}"
            elif isinstance(node, ast.ImportFrom) and node.module:
                top = node.module.split(".")[0]
                assert top not in FORBIDDEN_IMPORTS, f"Forbidden import '{top}' in {py_file}"
