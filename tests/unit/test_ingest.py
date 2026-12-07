"""Unit and golden-tree tests for Phase 1 ingestion and structural parsing."""

from __future__ import annotations

from pathlib import Path

import pytest
from docx import Document as DocxDocument
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas
from typer.testing import CliRunner

from clausio.cli import app
from clausio.ingest import (
    Document,
    extract_cell_hint,
    ingest_file,
)
from clausio.ingest.tables import extract_markdown_tables, normalize_pdf_grid

ROOT = Path(__file__).resolve().parents[2]
CORPUS_DIR = ROOT / "data" / "corpus"


def test_golden_tree_academic_regulations_docx() -> None:
    """Verify clause hierarchy, tables, and cross-refs for academic_regulations.docx."""
    doc: Document = ingest_file(CORPUS_DIR / "academic_regulations.docx")
    assert doc.id == "academic_regulations"
    assert "ACADEMIC REGULATIONS" in doc.title
    assert doc.pages == 3
    assert doc.warnings == []

    # Verify key parent-child hierarchy
    c12 = doc.get_clause("1.2")
    assert c12 is not None
    assert c12.parent_id == "1"
    assert c12.children == ["1.2.1", "1.2.2", "1.2.3", "1.2.4", "1.2.5", "1.2.6"]

    c33 = doc.get_clause("3.3")
    assert c33 is not None
    assert c33.children == ["3.3(a)", "3.3(b)", "3.3(c)"]
    c33a = doc.get_clause("3.3(a)")
    assert c33a is not None
    assert c33a.parent_id == "3.3"
    assert c33a.label == "(a)"

    # Verify cross-references resolved >= 95%
    resolved, total = doc.cross_ref_stats()
    assert total >= 6
    assert resolved / total >= 0.95

    # Verify Table 1 linked to Clause 5.1 with exact headers and rows
    assert len(doc.tables) == 1
    tbl = doc.tables[0]
    assert tbl.clause_id == "5.1"
    assert tbl.headers == [
        "Total Marks Range",
        "Letter Grade",
        "Grade Points",
        "Standing Classification",
    ]
    assert len(tbl.rows) == 8
    assert tbl.rows[0] == ["90 to 100", "O", "10", "Outstanding"]
    assert tbl.cell_hints[0][0].range_min == 90.0
    assert tbl.cell_hints[0][0].range_max == 100.0


def test_golden_tree_scholarship_fee_policy_pdf() -> None:
    """Verify clause hierarchy, 2 tables, and cross-refs for scholarship_fee_policy.pdf."""
    doc = ingest_file(CORPUS_DIR / "scholarship_fee_policy.pdf")
    assert doc.id == "scholarship_fee_policy"
    assert "SCHOLARSHIP" in doc.title
    assert doc.pages == 3
    assert doc.warnings == []

    c12 = doc.get_clause("1.2")
    assert c12 is not None
    assert c12.children == ["1.2.1", "1.2.2", "1.2.3", "1.2.4"]

    # Ensure no table cell leaked into clause 2.1 prose
    c21 = doc.get_clause("2.1")
    assert c21 is not None
    assert "Slab A" not in c21.text

    resolved, total = doc.cross_ref_stats()
    assert total >= 5
    assert resolved / total >= 0.95

    # External cross-ref check on Clause 5.2
    c52 = doc.get_clause("5.2")
    assert c52 is not None
    assert any(
        x.external_doc_hint == "Conduct Policy" and x.target_clause_id == "6.4"
        for x in c52.cross_refs
    )

    # Verify both tables parsed exactly and linked to 2.1 and 4.5
    assert len(doc.tables) == 2
    t1, t2 = doc.tables
    assert t1.clause_id == "2.1"
    assert t1.headers == [
        "Slab ID",
        "Annual Family Income (INR)",
        "Tuition Waiver",
        "Net Annual Tuition Fee (INR)",
    ]
    assert len(t1.rows) == 4
    assert t1.rows[1][0] == "Slab B"
    assert t1.cell_hints[1][2].numeric_value == 66.0
    assert t1.cell_hints[1][2].unit == "%"

    assert t2.clause_id == "4.5"
    assert t2.headers == [
        "Withdrawal Timing Relative to Semester Start",
        "Refund Percentage",
        "Processing Deduction (INR)",
    ]
    assert len(t2.rows) == 5


def test_golden_tree_lab_hostel_conduct_policy_docx() -> None:
    """Verify clause hierarchy, table, and cross-refs for lab_hostel_conduct_policy.docx."""
    doc = ingest_file(CORPUS_DIR / "lab_hostel_conduct_policy.docx")
    assert doc.id == "lab_hostel_conduct_policy"
    assert doc.pages == 3
    assert doc.warnings == []

    c12 = doc.get_clause("1.2")
    assert c12 is not None
    assert c12.children == ["1.2.1", "1.2.2", "1.2.3", "1.2.4"]

    resolved, total = doc.cross_ref_stats()
    assert total >= 5
    assert resolved / total >= 0.95

    assert len(doc.tables) == 1
    tbl = doc.tables[0]
    assert tbl.clause_id == "4.1"
    assert len(tbl.rows) == 3
    assert tbl.rows[2][0] == "Severe"
    assert tbl.cell_hints[2][2].numeric_value == 10000.0


def test_docx_merged_cells_and_bullets(tmp_path: Path) -> None:
    """Verify DOCX merged-cell table normalization and bullet list hierarchy."""
    p = tmp_path / "merged.docx"
    d = DocxDocument()
    d.add_heading("Merged Cell Test Policy", level=0)
    d.add_heading("1. Rules", level=1)
    d.add_paragraph("1.1 Conditions for access:")
    d.add_paragraph("- Carry valid ID card")
    d.add_paragraph("- Sign laboratory register")

    tbl = d.add_table(rows=3, cols=3)
    tbl.cell(0, 0).text = "Tier"
    tbl.cell(0, 1).merge(tbl.cell(0, 2))
    tbl.cell(0, 1).text = "Limits"
    tbl.cell(1, 0).merge(tbl.cell(2, 0))
    tbl.cell(1, 0).text = "Standard"
    tbl.cell(1, 1).text = "INR 500"
    tbl.cell(1, 2).text = "14 days"
    tbl.cell(2, 1).text = "INR 1,000"
    tbl.cell(2, 2).text = "30 days"
    d.save(str(p))

    doc = ingest_file(p)
    c11 = doc.get_clause("1.1")
    assert c11 is not None
    assert c11.children == ["1.1.b1", "1.1.b2"]
    assert len(doc.tables) == 1
    assert doc.tables[0].headers == ["Tier", "Limits", ""]
    assert doc.tables[0].rows[0][0] == "Standard"
    assert doc.tables[0].rows[1][0] == "Standard"


def test_pdf_scanned_empty_page_warning(tmp_path: Path) -> None:
    """Verify unreadable/blank PDF pages emit a warning without crashing."""
    pdf_path = tmp_path / "mixed_scanned.pdf"
    c = canvas.Canvas(str(pdf_path), pagesize=A4)
    c.setFont("Helvetica", 12)
    c.drawString(72, 780, "1. General Policy")
    c.drawString(72, 760, "1.1 Every applicant must submit proof.")
    c.showPage()
    # Page 2 has no selectable text (simulating scanned page)
    c.showPage()
    c.save()

    doc = ingest_file(pdf_path)
    assert doc.pages == 2
    assert len(doc.warnings) == 1
    assert doc.warnings[0].page == 2
    assert doc.warnings[0].code == "SCANNED_OR_EMPTY_PAGE"
    assert doc.get_clause("1.1") is not None


def test_txt_and_markdown_table_ingestion(tmp_path: Path) -> None:
    """Verify TXT ingestion with headings, multi-line clauses, and pipe tables."""
    txt_path = tmp_path / "sample.txt"
    txt_path.write_text(
        "# Sample Hostel Policy\n\n"
        "1. Entry Rules\n"
        "1.1 Residents must return before 23:00 hours\n"
        "unless holding a valid permit under Clause 1.2.\n"
        "1.2 Emergency permits are issued by the Warden.\n\n"
        "| Tier | Fine | Window |\n"
        "| --- | --- | --- |\n"
        "| Minor | INR 500 | 7 days |\n",
        encoding="utf-8",
    )
    doc = ingest_file(txt_path)
    assert doc.title == "Sample Hostel Policy"
    c11 = doc.get_clause("1.1")
    assert c11 is not None
    assert "unless holding a valid permit under Clause 1.2." in c11.text
    assert c11.cross_refs[0].resolved is True
    assert len(doc.tables) == 1
    assert doc.tables[0].rows[0] == ["Minor", "INR 500", "7 days"]


def test_cell_hints_and_pdf_grid_helpers() -> None:
    """Verify unit/numeric hint parsing and PDF None-cell grid normalization."""
    h_pct = extract_cell_hint("75%")
    assert (h_pct.numeric_value, h_pct.unit) == (75.0, "%")

    h_lakh = extract_cell_hint("INR 1.5 lakh")
    assert (h_lakh.numeric_value, h_lakh.unit) == (150_000.0, "INR")

    h_dur = extract_cell_hint("14 days")
    assert (h_dur.numeric_value, h_dur.unit) == (14.0, "day")

    h_range = extract_cell_hint("INR 1,00,001 to INR 5,00,000")
    assert (h_range.range_min, h_range.range_max, h_range.unit) == (100001.0, 500000.0, "INR")

    grid = normalize_pdf_grid([["A", None], ["x", "y"], [None, "z"]])
    assert grid == [["A", ""], ["x", "y"], ["", "z"]]

    md_tables = extract_markdown_tables(["| Col1 | Col2 |", "| --- | --- |", "| 1 | 2 |"])
    assert len(md_tables) == 1


def test_cli_ingest_and_errors(tmp_path: Path) -> None:
    """Verify CLI ingest command and error cases."""
    runner = CliRunner()
    res = runner.invoke(app, ["ingest", str(CORPUS_DIR / "academic_regulations.docx")])
    assert res.exit_code == 0
    assert "INSTITUTE ACADEMIC REGULATIONS" in res.stdout

    with pytest.raises(FileNotFoundError):
        ingest_file(tmp_path / "missing.docx")

    bad_ext = tmp_path / "bad.xyz"
    bad_ext.write_text("hello", encoding="utf-8")
    with pytest.raises(ValueError, match="Unsupported document extension"):
        ingest_file(bad_ext)
