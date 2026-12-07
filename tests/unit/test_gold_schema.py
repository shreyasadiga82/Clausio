"""Phase 0 validation tests for gold datasets and sample corpus documents."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Literal

import pdfplumber
from docx import Document as DocxDocument
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[2]
GOLD_DIR = ROOT / "data" / "gold"

GoldCategory = Literal[
    "lookup",
    "numeric",
    "multi_hop",
    "yes_no_eligibility",
    "what_if",
    "why",
    "why_not",
    "requirement",
    "comparison",
    "aggregation",
    "unanswerable",
    "typo_robustness",
]

ALL_CATEGORIES: set[str] = {
    "lookup",
    "numeric",
    "multi_hop",
    "yes_no_eligibility",
    "what_if",
    "why",
    "why_not",
    "requirement",
    "comparison",
    "aggregation",
    "unanswerable",
    "typo_robustness",
}


class GoldQuestion(BaseModel):
    """Schema for a single gold evaluation question."""

    id: str = Field(min_length=3)
    doc_id: str = Field(min_length=3)
    question: str = Field(min_length=5)
    category: GoldCategory
    expected_answer: str = Field(min_length=1)
    expected_verdict: Literal["yes", "no", "numeric", "text", "abstain", "clarify"]
    expected_proof_clauses: list[str]
    scenario_facts: list[str] = Field(default_factory=list)
    notes: str = ""


class GoldDataset(BaseModel):
    """Schema for a per-document gold evaluation dataset."""

    doc_id: str
    document_file: str
    questions: list[GoldQuestion]


GOLD_FILES = [
    "academic_regulations.json",
    "scholarship_fee_policy.json",
    "lab_hostel_conduct_policy.json",
]


def _extract_doc_text_and_stats(doc_path: Path) -> tuple[str, int, int]:
    """Return (full_text, table_count, page_count_or_sections)."""
    if doc_path.suffix == ".docx":
        doc = DocxDocument(str(doc_path))
        parts: list[str] = [p.text for p in doc.paragraphs if p.text.strip()]
        for tbl in doc.tables:
            for row in tbl.rows:
                parts.append(" ".join(cell.text for cell in row.cells))
        # Count explicit page breaks + 1 as minimum pages
        xml = doc.element.xml
        page_breaks = xml.count('w:type="page"') + 1
        return "\n".join(parts), len(doc.tables), page_breaks

    if doc_path.suffix == ".pdf":
        with pdfplumber.open(str(doc_path)) as pdf:
            pages = len(pdf.pages)
            parts = []
            table_count = 0
            for page in pdf.pages:
                parts.append(page.extract_text() or "")
                table_count += len(page.extract_tables() or [])
            return "\n".join(parts), table_count, pages

    raise ValueError(f"Unsupported corpus format: {doc_path}")


def test_gold_datasets_validate_and_cover_all_categories() -> None:
    """Validate all gold JSON files against GoldDataset and check coverage."""
    total_questions = 0
    seen_ids: set[str] = set()

    for fname in GOLD_FILES:
        path = GOLD_DIR / fname
        assert path.is_file(), f"Missing gold file: {path}"
        raw = json.loads(path.read_text(encoding="utf-8"))
        dataset = GoldDataset.model_validate(raw)

        assert len(dataset.questions) >= 40, (
            f"{fname} has {len(dataset.questions)} questions, expected >= 40"
        )
        total_questions += len(dataset.questions)

        doc_path = ROOT / dataset.document_file
        assert doc_path.is_file(), f"Referenced corpus document missing: {doc_path}"
        doc_text, table_count, pages = _extract_doc_text_and_stats(doc_path)
        assert table_count >= 1, f"{doc_path.name} must contain at least 1 table"
        assert 3 <= pages <= 5, f"{doc_path.name} has {pages} pages, expected 3-5"

        present_categories: set[str] = set()
        for q in dataset.questions:
            assert q.id not in seen_ids, f"Duplicate question id: {q.id}"
            seen_ids.add(q.id)
            assert q.doc_id == dataset.doc_id
            present_categories.add(q.category)

            if q.category == "unanswerable":
                assert q.expected_verdict == "abstain"
                assert q.expected_proof_clauses == []
            else:
                assert len(q.expected_proof_clauses) >= 1, (
                    f"Question {q.id} missing expected_proof_clauses"
                )
                for cid in q.expected_proof_clauses:
                    assert cid in doc_text, (
                        f"Clause '{cid}' cited by {q.id} not found in {doc_path.name}"
                    )

        assert present_categories == ALL_CATEGORIES, (
            f"{fname} missing categories: {ALL_CATEGORIES - present_categories}"
        )

    assert total_questions >= 120
