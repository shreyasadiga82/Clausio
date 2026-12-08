"""Repo-wide leakage guard ensuring zero literal sentences from sample corpus documents exist in src/."""

from __future__ import annotations

import re
from pathlib import Path

from clausio.ingest import ingest_file

ROOT = Path(__file__).resolve().parents[2]


def _norm(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip().lower()


def test_no_literal_sample_corpus_sentences_in_src() -> None:
    """Fail if any substantive sentence (>= 35 chars) from data/corpus/* appears literally in src/."""
    corpus_dir = ROOT / "data" / "corpus"
    assert corpus_dir.is_dir()

    sample_sentences: list[tuple[str, str]] = []
    for fp in sorted(corpus_dir.iterdir()):
        if fp.is_file() and fp.suffix.lower() in {".docx", ".pdf", ".txt"}:
            doc = ingest_file(fp)
            for c in doc.clauses:
                for sent in re.split(r"(?<=[.!?])\s+", c.text.strip()):
                    ns = _norm(sent)
                    if len(ns) >= 35:
                        sample_sentences.append((fp.name, ns))

    assert len(sample_sentences) >= 20

    src_blobs: list[tuple[Path, str]] = [
        (py, _norm(py.read_text(encoding="utf-8", errors="ignore")))
        for py in (ROOT / "src").rglob("*.py")
    ]

    leaks: list[str] = []
    for doc_name, sent in sample_sentences:
        for py_path, blob in src_blobs:
            if sent in blob:
                leaks.append(
                    f"{py_path.relative_to(ROOT)} contains sentence from {doc_name}: {sent!r}"
                )

    assert not leaks, f"Sample document sentence leakage in src/: {leaks}"
