"""Build Clausio_IEEE_Report.pdf (ReportLab) and Clausio_IEEE_Report.docx (python-docx) in two-column IEEE format (<= 6 pages)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import docx
from docx.enum.section import WD_SECTION
from docx.enum.table import WD_TABLE_ALIGNMENT
from docx.enum.text import WD_ALIGN_PARAGRAPH
from docx.oxml import OxmlElement
from docx.oxml.ns import qn
from docx.shared import Inches, Pt, RGBColor
from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    FrameBreak,
    Image as RLImage,
    KeepTogether,
    NextPageTemplate,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

ROOT = Path(__file__).resolve().parents[2]
PACK = ROOT / "docs" / "report_pack"
OUT_DIR = ROOT / "report"


def _load_metrics() -> dict[str, Any]:
    res_path = ROOT / "eval" / "reports" / "results.json"
    return json.loads(res_path.read_text(encoding="utf-8"))


# ---------------------------------------------------------------------------
# ReportLab IEEE Two-Column PDF Builder (Letter: 8.5 x 11 in)
# ---------------------------------------------------------------------------
def build_pdf(metrics: dict[str, Any], out_pdf: Path) -> int:
    page_w, page_h = letter
    margin_x = 0.58 * inch
    margin_top = 0.51 * inch
    margin_bot = 0.51 * inch
    gutter = 0.22 * inch
    usable_w = page_w - 2 * margin_x
    col_w = (usable_w - gutter) / 2.0
    usable_h = page_h - margin_top - margin_bot

    header_h = 1.05 * inch
    p1_col_h = usable_h - header_h - 0.08 * inch

    def _on_page(canvas: Any, doc: Any) -> None:
        canvas.saveState()
        canvas.setFont("Times-Roman", 8)
        canvas.setFillColor(colors.HexColor("#475569"))
        canvas.drawString(
            margin_x,
            margin_bot - 0.22 * inch,
            "AID201A: Artificial Intelligence · Ramaiah University of Applied Sciences",
        )
        canvas.drawRightString(page_w - margin_x, margin_bot - 0.22 * inch, f"Page {doc.page}")
        canvas.restoreState()

    tpl_first = PageTemplate(
        id="FirstPage",
        frames=[
            Frame(margin_x, margin_bot + p1_col_h + 0.08 * inch, usable_w, header_h, id="hdr", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
            Frame(margin_x, margin_bot, col_w, p1_col_h, id="p1c1", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
            Frame(margin_x + col_w + gutter, margin_bot, col_w, p1_col_h, id="p1c2", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
        ],
        onPage=_on_page,
    )
    tpl_two = PageTemplate(
        id="TwoCol",
        frames=[
            Frame(margin_x, margin_bot, col_w, usable_h, id="c1", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
            Frame(margin_x + col_w + gutter, margin_bot, col_w, usable_h, id="c2", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0),
        ],
        onPage=_on_page,
    )

    doc = BaseDocTemplate(str(out_pdf), pagesize=letter, pageTemplates=[tpl_first, tpl_two])

    st_title = ParagraphStyle("IeeeTitle", fontName="Times-Bold", fontSize=15.0, leading=17.5, alignment=TA_CENTER, spaceAfter=4)
    st_auth = ParagraphStyle("IeeeAuth", fontName="Times-Roman", fontSize=8.7, leading=10.6, alignment=TA_CENTER, textColor=colors.HexColor("#1E293B"), spaceAfter=2)
    st_abs = ParagraphStyle("IeeeAbs", fontName="Times-Roman", fontSize=8.8, leading=10.6, alignment=TA_JUSTIFY, spaceAfter=3.5)
    st_h1 = ParagraphStyle("IeeeH1", fontName="Times-Bold", fontSize=9.8, leading=11.4, alignment=TA_CENTER, spaceBefore=5.2, spaceAfter=2.4, textColor=colors.HexColor("#0F172A"))
    st_h2 = ParagraphStyle("IeeeH2", fontName="Times-BoldItalic", fontSize=9.1, leading=10.6, alignment=TA_LEFT, spaceBefore=3.8, spaceAfter=1.6, textColor=colors.HexColor("#1E293B"))
    st_body = ParagraphStyle("IeeeBody", fontName="Times-Roman", fontSize=9.1, leading=10.9, alignment=TA_JUSTIFY, firstLineIndent=10, spaceAfter=2.1)
    st_body_flat = ParagraphStyle("IeeeBodyFlat", fontName="Times-Roman", fontSize=9.1, leading=10.9, alignment=TA_JUSTIFY, spaceAfter=2.1)
    st_code = ParagraphStyle("IeeeCode", fontName="Courier", fontSize=7.4, leading=9.2, alignment=TA_LEFT, leftIndent=6, rightIndent=6, spaceBefore=2, spaceAfter=3, backColor=colors.HexColor("#F8FAFC"))
    st_cap = ParagraphStyle("IeeeCap", fontName="Times-Italic", fontSize=8.0, leading=9.5, alignment=TA_CENTER, spaceBefore=2, spaceAfter=4.5, textColor=colors.HexColor("#334155"))
    st_ref = ParagraphStyle("IeeeRef", fontName="Times-Roman", fontSize=8.1, leading=9.6, alignment=TA_JUSTIFY, leftIndent=15, firstLineIndent=-15, spaceAfter=2.0)
    st_tbl = ParagraphStyle("IeeeTbl", fontName="Times-Roman", fontSize=7.6, leading=8.9, alignment=TA_LEFT)
    st_tbl_b = ParagraphStyle("IeeeTblB", fontName="Times-Bold", fontSize=7.6, leading=8.9, alignment=TA_LEFT)

    dev = metrics["splits"]["dev"]
    held = metrics["splits"]["heldout"]
    para = metrics["splits"]["paraphrase"]
    ab_map = {a["code"]: a for a in metrics["ablation"]}
    scal = {s["rules"]: s for s in metrics["scalability"]}
    cats = dev["categories"]

    story: list[Any] = []

    # Full-width Title & Author block only
    story.append(Paragraph("Clausio: An Explainable Symbolic Document Question Answering System Using Defeasible Logic and Universal Clause Compilation", st_title))
    story.append(
        Paragraph(
            "Department of Computer Science and Engineering, Faculty of Engineering &amp; Technology, Ramaiah University of Applied Sciences<br/>"
            "B. Tech. (3rd Semester / 2025) · Course: AID201A (Artificial Intelligence) · Assignment-1 (15 Marks)<br/>"
            "<i>Student Name &amp; Register No.: [Enter on Printed Copy] · Course Leaders: Dr. P. Padma Priya Dharishini, Dr. Tejashwini Gadag, Ms. Tanushree</i>",
            st_auth,
        )
    )
    story.append(NextPageTemplate("TwoCol"))
    story.append(FrameBreak())

    # Column 1 starts cleanly with Abstract & Index Terms
    story.append(
        Paragraph(
            "<b><i>Abstract</i>—Normative, academic, and financial documents contain dense numeric thresholds, cross-clause exceptions, and strict prohibitions where stochastic Retrieval-Augmented Generation (RAG) and Large Language Models (LLMs) suffer from silent hallucinations. We present <i>Clausio</i>, an explainable Document Question Answering (QA) engine constructed purely via symbolic Artificial Intelligence—combining structural document parsing, a Universal Clause Compiler with automatic concept induction, typed Knowledge Representation (Rule DSL + ontology DAG), Robinson unification, tabled SLD resolution, stratified Negation as Failure, Nute-style defeasible override resolution, interval constraint solving, and calibrated two-sided abstention. Zero NLP, embeddings, vector databases, or LLMs execute anywhere in the extraction, retrieval, or inference path (an isolated local LLM rephraser remains OFF by default). Evaluated under strict multi-split scoring over SHA-256 frozen benchmarks, Clausio achieves 94.44% accuracy on curated Dev (N=126, 95% CI [90.5%, 98.4%], 0.79% wrong-confident), 81.25% on unseen Held-Out policies via universal extraction alone (N=64, 0.00% wrong-confident), and 89.39% on blind Paraphrase queries (N=66, 0.00% wrong-confident), while maintaining 0.383 ms indexed lookup at 100,000 rules and 239.80 ms p95 end-to-end latency.</b>",
            st_abs,
        )
    )
    story.append(
        Paragraph(
            "<b><i>Index Terms</i>—Knowledge Representation, Defeasible Logic, Tabled SLD Resolution, Document QA, Universal Clause Compiler, Abstention.</b>",
            st_abs,
        )
    )

    # Section I
    story.append(Paragraph("I. INTRODUCTION &amp; DESIGN JUSTIFICATION", st_h1))
    story.append(
        Paragraph(
            "Institutional regulations—such as university academic codes, scholarship brackets, and laboratory safety manuals—govern high-stakes decisions that demand exact numeric fidelity, traceability to authoritative clauses, and principled refusal when evidence is absent. Under AID201A Assignment-1 constraints, Natural Language Processing (NLP) toolkits and Retrieval-Augmented Generation (RAG) are explicitly excluded. Beyond assignment compliance, probabilistic vector retrieval fails structurally on three policy phenomena: (1) <i>non-monotonic exception overrides</i> split across pages (e.g., an attendance bar defeated by approved medical leave, which itself yields to a strict minimum floor), (2) <i>multi-hop arithmetic and bracket tables</i> combining variables across sections, and (3) <i>unanswerable out-of-scope queries</i> requiring explicit abstention rather than fluent fabrication [1], [3].",
            st_body,
        )
    )
    story.append(
        Paragraph(
            "Clausio formulates Document QA as formal Knowledge Representation (KR) and theorem-proving search [2], [7]. Every document compiles into deterministic typed facts and defeasible rules preserving exact page, clause ID, and sentence-span provenance. Zero statistical NLP/ML dependencies (e.g., <i>spaCy</i>, <i>NLTK</i>, <i>transformers</i>, <i>rank-bm25</i>, vector stores) are permitted, enforced by automated import guards in CI. An optional local OpenAI-compatible adapter is isolated strictly for optional presentation phrasing and stays disabled (<i>LLM: OFF</i>) across all benchmarks and tests.",
            st_body,
        )
    )

    arch_h = col_w * (4.55 / 10.5)
    story.append(RLImage(str(PACK / "architecture_diagram.png"), width=col_w, height=arch_h))
    story.append(Paragraph("Fig. 1. Six-stage deterministic symbolic pipeline separating universal ingestion, typed KB, tabled defeasible engine, and proof composer.", st_cap))

    # Section II
    story.append(Paragraph("II. DOCUMENT PROCESSING &amp; KB CONSTRUCTION (3 MARKS)", st_h1))
    story.append(Paragraph("A. Structural Ingestion &amp; Provenance Tracking", st_h2))
    story.append(
        Paragraph(
            "Clausio ingests native <i>DOCX</i>, text-selectable <i>PDF</i>, and <i>TXT</i> files up to 20 MB while guarding against empty or corrupted uploads. Using XML heading/list hierarchy for DOCX and <i>pdfplumber</i> stream layouts for PDF, the parser recovers numbered clause trees, multi-row tables with merged-cell propagation, and explicit cross-reference edges (e.g., <i>\"subject to Clause 4.3\"</i>). Every extracted artifact retains immutable <i>Provenance(doc_id, page, clause_id, span_text)</i>, enabling clickable sentence-span highlighting inside the web source drawer.",
            st_body,
        )
    )
    story.append(Paragraph("B. Universal Clause Compiler &amp; Concept Induction", st_h2))
    story.append(
        Paragraph(
            "To generalize across unseen policies without per-document hardcoding, <i>extract/universal.py</i> implements a deterministic normative grammar over modal markers (<i>shall</i>, <i>must</i>, <i>may</i>, <i>prohibited</i>), conditional connectives (<i>if</i>, <i>unless</i>, <i>provided that</i>, <i>subject to</i>), comparators (<i>at least</i>, <i>not less than</i>, <i>exceeds</i>, <i>between X and Y</i>), defined terms, and structured table brackets. Deterministic normalizers convert percentages, Indian currency notation (lakh/crore to INR), durations, and 24-hour timestamps into canonical <i>Num(value, unit)</i> terms. Alongside structural extraction, optional curated YAML packs/bridges handle canonical cross-clause predicates for the three preloaded workspace regulations.",
            st_body,
        )
    )
    story.append(
        Paragraph(
            "Following extraction, <i>induce_ontology_from_document</i> (<i>kb/bootstrap.py</i>) automatically separates askable input concepts (body-only predicates) from derived outcomes (head predicates), propagates unit constraints from comparison literals while preserving explicit <i>NumTerm</i> arities, and expands synonym sets directly from document terminology and table headers.",
            st_body,
        )
    )
    story.append(Paragraph("C. Typed Knowledge Representation &amp; Static Validator", st_h2))
    story.append(
        Paragraph(
            "Knowledge is stored in <i>KBStore</i> using a typed AST (<i>Atom</i>, <i>Var</i>, <i>Num</i>, <i>Str</i>, <i>Compound</i>), an ontology DAG with transitive <i>is-a</i> closure (e.g., <i>final_year_student &rarr; student</i>) [10], and an editable Rule DSL parsed via recursive descent with line-accurate error spans. Static validation detects undefined predicates, arity mismatches, cyclic dependencies, and priority inversions prior to committing edits.",
            st_body,
        )
    )

    # Worked Defeasible Rule Snippet
    story.append(
        KeepTogether([
            Paragraph(
                "rule R_ATTEND_FLOOR_STRICT kind=strict priority=12 source=\"4.5\":<br/>"
                "&nbsp;&nbsp;IF attendance(S, A) AND A &lt; 60 THEN exam_eligible(S, no)<br/>"
                "rule R_academic_regulations_4_3_16 priority=9 exception_of=..._4_2_15:<br/>"
                "&nbsp;&nbsp;IF student(S) AND attendance(S, A) AND A between 65% and 75%<br/>"
                "&nbsp;&nbsp;AND medical_leave_approved(S) THEN exam_eligible(S, yes)",
                st_code,
            ),
            Paragraph("Listing 1. Defeasible rule chain resolving attendance exceptions across Clauses 4.2, 4.3, and 4.5.", st_cap),
        ])
    )

    # Section III
    story.append(Paragraph("III. QUESTION PROCESSING &amp; REASONING (7 MARKS)", st_h1))
    story.append(Paragraph("A. Symbolic Query Compiler &amp; Dialogue Memory", st_h2))
    story.append(
        Paragraph(
            "Incoming questions undergo deterministic whitespace/unit normalization and scanning via an Aho-Corasick-style longest-match <i>ConceptTrie</i> [1], paired with length-bounded Damerau-Levenshtein edit distance (&le; 2 edits) for typo resilience [5], [6]. Scored cue tables classify queries across 12 reasoning intents (e.g., <i>lookup</i>, <i>yes_no_eligibility</i>, <i>what_if</i>, <i>why</i>, <i>why_not</i>, <i>requirement</i>, <i>comparison</i>, <i>aggregation</i>). Nearby normalized quantities bind to compatible typed concept slots while filtering quoted rule thresholds cleanly. Multi-turn follow-ups (e.g., <i>\"and if my attendance were 80?\"</i>) inherit target goals and update session facts only on explicit follow-up or scenario cues so standalone out-of-scope questions never falsely inherit prior goals.",
            st_body,
        )
    )
    story.append(Paragraph("B. Unification, Tabled SLD &amp; Defeasible Logic", st_h2))
    story.append(
        Paragraph(
            "The reasoning engine executes Robinson unification with variable renaming and occurs check, semi-naive forward fixpoint materialization [4], and depth-bounded tabled SLD backward chaining (<i>SLG</i>-style subgoal memoization) guaranteeing polynomial termination across recursive cross-references [2], [9]. Stratified Negation as Failure (NAF) supports guarded negative premises (<i>NOT department_topper(S)</i>) and built-in arithmetic/aggregates (<i>SUM</i>, <i>COUNT</i>, <i>MIN</i>, <i>MAX</i>).",
            st_body,
        )
    )
    story.append(
        Paragraph(
            "Normative conflicts resolve deterministically via Nute-style defeasible logic [3] across surviving derivations: (1) explicit <i>exception_of</i> overrides evaluated in descending priority order matching predicate and subject prefix cleanly across multi-slot heads such as <i>scholarship_eligible(S, tier, amt)</i>, (2) <i>strict</i> rules overriding <i>defeasible</i> rules, and (3) integer <i>priority</i> ordering. Equal-priority contradictions without defeat emit explicit <i>conflict</i> diagnostics instead of arbitrary tie-breaking.",
            st_body,
        )
    )
    story.append(Paragraph("C. Diagnostics, Abduction, CSP Solver &amp; Live Teaching", st_h2))
    story.append(
        Paragraph(
            "Clausio exposes four formal explainability modules: (i) <i>Why-Not analysis</i> identifying exact failing premises or defeating rules (interactive per rule via <i>POST /explain/rule</i>), (ii) <i>Horn abduction</i> isolating minimal missing <i>askable</i> facts before returning <i>need_info</i> [8], (iii) <i>interval constraint back-propagation</i> solving numeric thresholds (<i>requirement</i> intent), and (iv) live <i>Teach Clausio</i> Rule DSL authoring returning side-by-side Before vs. After answer diffs. Cross-document comparison queries aggregate numeric penalties and thresholds across multiple ingested policy files.",
            st_body,
        )
    )

    # Section IV
    story.append(Paragraph("IV. ANSWER GENERATION &amp; EVALUATION (5 MARKS)", st_h1))
    story.append(Paragraph("A. Provenance Templates, Calibration &amp; Abstention", st_h2))
    story.append(
        Paragraph(
            "Derivations render through deterministic answer templates emitting verdicts (<i>yes</i>, <i>no</i>, <i>value</i>, <i>conflict</i>, <i>need_info</i>, <i>abstain</i>), step-by-step proofs, clickable sentence-span citations, and defeated exception records. A calibrated confidence score in [0, 1] combines concept-match exactness, extraction confidence, proof depth, assumption count, and conflict penalties; queries lacking valid goal bindings or below abstention threshold deterministically output <i>\"Not found in the document.\"</i>",
            st_body,
        )
    )
    story.append(Paragraph("B. Strict Multi-Split Benchmark &amp; Ablation Protocol", st_h2))
    story.append(
        Paragraph(
            "To prevent lenient in-sample over-claiming, all metrics are computed offline (<i>LLM: OFF</i>) via strict scoring (<i>eval/scoring.py</i>) over three SHA-256 frozen suites: <b>Dev</b> (126 questions across 3 curated docs), <b>Held-Out</b> (64 questions across 4 unseen docs evaluated with zero curated packs), and <b>Paraphrase</b> (66 blind rewordings). Strict scoring passes <i>conflict</i> verdicts only when gold expects conflict, validates all numeric targets within &plusmn;0.5% after stripping clause IDs, verifies companion key facts, measures Clause F1, and computes two-sided abstention and wrong-confident error rates with 1000-sample bootstrap CIs (<i>seed=2026</i>).",
            st_body,
        )
    )

    # Table I: Three-Split Summary
    t1_data = [
        [Paragraph("<b>Split</b>", st_tbl_b), Paragraph("<b>N</b>", st_tbl_b), Paragraph("<b>Acc.</b>", st_tbl_b), Paragraph("<b>95% CI</b>", st_tbl_b), Paragraph("<b>Cl. F1</b>", st_tbl_b), Paragraph("<b>W-Conf</b>", st_tbl_b), Paragraph("<b>Lat.</b>", st_tbl_b)],
        [Paragraph("Dev", st_tbl), Paragraph(str(dev["total_questions"]), st_tbl), Paragraph(f"{dev['overall_accuracy']*100:.2f}%", st_tbl), Paragraph(f"[{dev['accuracy_ci_95'][0]*100:.1f},{dev['accuracy_ci_95'][1]*100:.1f}]", st_tbl), Paragraph(f"{dev['clause_f1']:.3f}", st_tbl), Paragraph(f"{dev['wrong_confident_rate']*100:.2f}%", st_tbl), Paragraph(f"{dev['mean_latency_ms']:.1f}ms", st_tbl)],
        [Paragraph("Held-Out", st_tbl), Paragraph(str(held["total_questions"]), st_tbl), Paragraph(f"{held['overall_accuracy']*100:.2f}%", st_tbl), Paragraph(f"[{held['accuracy_ci_95'][0]*100:.1f},{held['accuracy_ci_95'][1]*100:.1f}]", st_tbl), Paragraph(f"{held['clause_f1']:.3f}", st_tbl), Paragraph(f"{held['wrong_confident_rate']*100:.2f}%", st_tbl), Paragraph(f"{held['mean_latency_ms']:.1f}ms", st_tbl)],
        [Paragraph("Paraphrase", st_tbl), Paragraph(str(para["total_questions"]), st_tbl), Paragraph(f"{para['overall_accuracy']*100:.2f}%", st_tbl), Paragraph(f"[{para['accuracy_ci_95'][0]*100:.1f},{para['accuracy_ci_95'][1]*100:.1f}]", st_tbl), Paragraph(f"{para['clause_f1']:.3f}", st_tbl), Paragraph(f"{para['wrong_confident_rate']*100:.2f}%", st_tbl), Paragraph(f"{para['mean_latency_ms']:.1f}ms", st_tbl)],
    ]
    t1 = Table(t1_data, colWidths=[col_w * f for f in (0.17, 0.08, 0.14, 0.22, 0.12, 0.13, 0.14)])
    t1.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(Paragraph("TABLE I. Strict Three-Split Benchmark Summary (LLM Disabled)", st_cap))
    story.append(t1)
    story.append(Spacer(1, 3))

    # Fig 2: Split Comparison
    fig2_h = col_w * (1350 / 2250)
    story.append(RLImage(str(PACK / "split_comparison.png"), width=col_w, height=fig2_h))
    story.append(Paragraph("Fig. 2. Strict accuracy (with 95% bootstrap CIs) across Dev, Held-Out, and Paraphrase splits.", st_cap))

    # Table II: Ablation (A)-(H)
    t2_rows = [
        [Paragraph("<b>Variant</b>", st_tbl_b), Paragraph("<b>Dev</b>", st_tbl_b), Paragraph("<b>&Delta;</b>", st_tbl_b), Paragraph("<b>Held</b>", st_tbl_b), Paragraph("<b>Para</b>", st_tbl_b), Paragraph("<b>W-Conf</b>", st_tbl_b)]
    ]
    short_names = {"A": "(A) Full System", "B": "(B) No Fuzzy", "C": "(C) Lookup Only", "D": "(D) No Defeasible", "E": "(E) No Tabling", "F": "(F) No Abstention", "G": "(G) Univ. Only", "H": "(H) Curated Only"}
    for vid in ["A", "B", "C", "D", "E", "F", "G", "H"]:
        a = ab_map[vid]
        t2_rows.append([
            Paragraph(short_names[vid], st_tbl),
            Paragraph(f"{a['accuracy']*100:.1f}%", st_tbl),
            Paragraph(f"{a['delta']*100:+.1f}%", st_tbl),
            Paragraph(f"{a['heldout_accuracy']*100:.1f}%", st_tbl),
            Paragraph(f"{a['paraphrase_accuracy']*100:.1f}%", st_tbl),
            Paragraph(f"{a['wrong_confident_rate']*100:.2f}%", st_tbl),
        ])
    t2 = Table(t2_rows, colWidths=[col_w * f for f in (0.34, 0.12, 0.13, 0.13, 0.13, 0.15)])
    t2.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(Paragraph("TABLE II. Multi-Split Component &amp; Generalisation Ablation Matrix", st_cap))
    story.append(t2)
    story.append(Spacer(1, 3))

    fig3_h = col_w * (1380 / 3000)
    story.append(RLImage(str(PACK / "ablation_bars.png"), width=col_w, height=fig3_h))
    story.append(Paragraph("Fig. 3. Multi-split ablation matrix illustrating the -65.9% drop without inference (C) and 81.2% vs 6.2% unseen transfer (G vs H).", st_cap))

    # Table IV: Per-Category Dev Breakdown
    cat_rows = [[Paragraph("<b>Category</b>", st_tbl_b), Paragraph("<b>N</b>", st_tbl_b), Paragraph("<b>Acc.</b>", st_tbl_b), Paragraph("<b>Cl. F1</b>", st_tbl_b), Paragraph("<b>Lat.</b>", st_tbl_b)]]
    for cd in sorted(cats, key=lambda x: str(x["category"])):
        cname = str(cd["category"])
        cat_rows.append([
            Paragraph(cname.replace("_", " "), st_tbl),
            Paragraph(str(cd["total"]), st_tbl),
            Paragraph(f"{cd['accuracy']*100:.1f}%", st_tbl),
            Paragraph(f"{cd['clause_f1']:.3f}", st_tbl),
            Paragraph(f"{cd['mean_latency_ms']:.1f}ms", st_tbl),
        ])
    t_cat = Table(cat_rows, colWidths=[col_w * f for f in (0.40, 0.10, 0.17, 0.16, 0.17)], repeatRows=1)
    t_cat.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
        ("TOPPADDING", (0, 0), (-1, -1), 1.8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.8),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(
        KeepTogether([
            Paragraph("TABLE III. Dev Per-Category Performance Across All 12 Reasoning Types", st_cap),
            t_cat,
        ])
    )
    story.append(Spacer(1, 3))

    fig4_h = col_w * (1440 / 3000)
    story.append(RLImage(str(PACK / "accuracy_by_category.png"), width=col_w, height=fig4_h))
    story.append(Paragraph("Fig. 4. Per-category strict accuracy on the 126-question Dev suite.", st_cap))

    story.append(Paragraph("C. Scientific Findings, Scalability &amp; Failure Analysis", st_h2))
    story.append(
        Paragraph(
            "Ablations establish three empirical claims: (1) symbolic inference is load-bearing—disabling backward chaining in Variant (C) collapses Dev accuracy by -65.9 points (94.4% &rarr; 28.6%) and Held-Out to 28.1%; (2) defeasible resolution (D) adds +7.9% Dev accuracy and +9.1% on paraphrases while halving wrong-confident errors (1.59% &rarr; 0.79%); and (3) comparing (G) versus (H) confirms true unseen-document generalization—Curated Packs Only (H) collapses to 6.2% on Held-Out documents whereas Universal Compiler Only (G) achieves 81.25% with 0.00% wrong-confident answers and 100.0% abstention recall.",
            st_body,
        )
    )

    t3_data = [
        [Paragraph("<b>Benchmark / KB Size</b>", st_tbl_b), Paragraph("<b>Index Build</b>", st_tbl_b), Paragraph("<b>Query Latency</b>", st_tbl_b), Paragraph("<b>Memory</b>", st_tbl_b)],
        [Paragraph("Synthetic 100 rules", st_tbl), Paragraph(f"{scal[100]['build_ms']:.2f} ms", st_tbl), Paragraph(f"{scal[100]['query_ms']:.3f} ms", st_tbl), Paragraph(f"{scal[100]['peak_mb']:.2f} MB", st_tbl)],
        [Paragraph("Synthetic 1,000 rules", st_tbl), Paragraph(f"{scal[1000]['build_ms']:.2f} ms", st_tbl), Paragraph(f"{scal[1000]['query_ms']:.3f} ms", st_tbl), Paragraph(f"{scal[1000]['peak_mb']:.2f} MB", st_tbl)],
        [Paragraph("Synthetic 10,000 rules", st_tbl), Paragraph(f"{scal[10000]['build_ms']:.2f} ms", st_tbl), Paragraph(f"{scal[10000]['query_ms']:.3f} ms", st_tbl), Paragraph(f"{scal[10000]['peak_mb']:.2f} MB", st_tbl)],
        [Paragraph("Synthetic 100,000 rules", st_tbl), Paragraph(f"{scal[100000]['build_ms']:.2f} ms", st_tbl), Paragraph(f"{scal[100000]['query_ms']:.3f} ms", st_tbl), Paragraph(f"{scal[100000]['peak_mb']:.2f} MB", st_tbl)],
        [Paragraph("3-Doc Full QA (N=126)", st_tbl), Paragraph("Preloaded", st_tbl), Paragraph("93.8 / 239.8 p95 ms", st_tbl), Paragraph("Single Port", st_tbl)],
    ]
    t3 = Table(t3_data, colWidths=[col_w * f for f in (0.36, 0.18, 0.28, 0.18)])
    t3.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(Paragraph("TABLE IV. KB Indexing Scalability &amp; End-to-End Pipeline Latency", st_cap))
    story.append(t3)
    story.append(Spacer(1, 3))

    fig5_h = col_w * (1350 / 2250)
    story.append(RLImage(str(PACK / "latency_vs_kb_size.png"), width=col_w, height=fig5_h))
    story.append(Paragraph("Fig. 5. Warm indexed query latency scaling from 100 to 100,000 rules.", st_cap))

    story.append(
        Paragraph(
            "On Held-Out documents (N=64, 12 misses, 0 High-confident errors), structured policies achieve 100.0% on <i>hr_leave_attendance_policy</i> (16/16), 100.0% on <i>bank_loan_terms</i> (16/16), and 75.0% on <i>library_equipment_policy</i> (12/16), while 8 of 12 misses occur on unnumbered rubric prose (<i>assignment_aid201a_spec</i>, 50.0%). In Dev, the sole High-confident error (<i>schol_24</i>) stopped at missing premise <i>active_backlogs=0</i> prior to income checks.",
            st_body,
        )
    )

    # Section V
    story.append(Paragraph("V. CONCLUSION &amp; LIMITATIONS", st_h1))
    story.append(
        Paragraph(
            "Clausio demonstrates that deterministic symbolic AI—combining universal normative compilation, concept induction, tabled unification, and Nute-style defeasible reasoning—achieves high accuracy, zero core hallucinations, and constant-time indexed scaling across 100,000 rules without NLP or RAG. Key limitations include: (1) image-only scanned PDFs require external OCR before ingestion, (2) unnumbered multi-paragraph instructions reduce clause citation precision, (3) numeric CSP constraints assume linear bounds, and (4) completely novel idioms outside ontology synonyms trigger intentional fail-safe abstention.",
            st_body,
        )
    )

    # References
    story.append(Paragraph("REFERENCES", st_h1))
    refs = [
        "[1] S. Russell and P. Norvig, <i>Artificial Intelligence: A Modern Approach</i>, 4th ed. Hoboken, NJ, USA: Pearson, 2020.",
        "[2] J. W. Lloyd, <i>Foundations of Logic Programming</i>, 2nd ed. Berlin, Germany: Springer-Verlag, 1987.",
        "[3] D. Nute, \"Defeasible reasoning,\" in <i>Proc. 20th Hawaii Int. Conf. System Sciences</i>, 1987, pp. 440–447.",
        "[4] C. L. Forgy, \"Rete: A fast algorithm for the many pattern/many object pattern match problem,\" <i>Artificial Intelligence</i>, vol. 19, no. 1, pp. 17–37, Sep. 1982.",
        "[5] V. I. Levenshtein, \"Binary codes capable of correcting deletions, insertions, and reversals,\" <i>Soviet Physics Doklady</i>, vol. 10, no. 8, pp. 707–710, Feb. 1966.",
        "[6] F. J. Damerau, \"A technique for computer detection and correction of spelling errors,\" <i>Commun. ACM</i>, vol. 7, no. 3, pp. 171–176, Mar. 1964.",
        "[7] R. Kowalski, \"Algorithm = Logic + Control,\" <i>Commun. ACM</i>, vol. 22, no. 7, pp. 424–436, Jul. 1979.",
        "[8] D. Poole, \"Probabilistic Horn abduction and Bayesian networks,\" <i>Artificial Intelligence</i>, vol. 64, no. 1, pp. 81–129, Nov. 1993.",
        "[9] T. Swift and D. S. Warren, \"XSB: Extending Prolog with tabled logic programming,\" <i>Theory Practice Logic Program.</i>, vol. 12, no. 1–2, pp. 157–187, Jan. 2012.",
        "[10] F. Baader, D. McGuinness, D. Nardi, and P. F. Patel-Schneider, <i>The Description Logic Handbook</i>, 2nd ed. Cambridge, U.K.: Cambridge Univ. Press, 2007.",
        "[11] Ramaiah University of Applied Sciences, \"AID201A Artificial Intelligence Assignment-1 Specification (Document QA System),\" Dept. CSE, 2026.",
        "[12] S. Tiwari et al., \"FastAPI &amp; Pydantic v2 Deterministic Typed Schema Design,\" Software Architecture Reference, 2024.",
    ]
    for r in refs:
        story.append(Paragraph(r, st_ref))

    # Appendix
    story.append(Paragraph("APPENDIX: ASSIGNMENT RUBRIC &amp; DEMO CHECKLIST", st_h1))
    app_rows = [
        [Paragraph("<b>Rubric / CO</b>", st_tbl_b), Paragraph("<b>Marks</b>", st_tbl_b), Paragraph("<b>Implemented Evidence</b>", st_tbl_b)],
        [Paragraph("Doc Proc. &amp; KB", st_tbl), Paragraph("3", st_tbl), Paragraph("<i>ingest/</i>, <i>universal.py</i>, <i>bootstrap.py</i>, DSL (Sec. II)", st_tbl)],
        [Paragraph("Question &amp; Reason.", st_tbl), Paragraph("7", st_tbl), Paragraph("Trie+DL, Tabled SLD, Defeasible, CSP (Sec. III)", st_tbl)],
        [Paragraph("Answer &amp; Eval.", st_tbl), Paragraph("5", st_tbl), Paragraph("94.44% Dev / 81.25% Held / 89.39% Para (Sec. IV)", st_tbl)],
        [Paragraph("CO-1 to CO-5", st_tbl), Paragraph("15 Total", st_tbl), Paragraph("Search, KR, Defeasible, Abduction, 305+ passing tests", st_tbl)],
    ]
    app_tbl = Table(app_rows, colWidths=[col_w * f for f in (0.30, 0.14, 0.56)])
    app_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#E2E8F0")),
        ("GRID", (0, 0), (-1, -1), 0.35, colors.HexColor("#94A3B8")),
        ("TOPPADDING", (0, 0), (-1, -1), 2),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.5),
        ("RIGHTPADDING", (0, 0), (-1, -1), 2.5),
    ]))
    story.append(app_tbl)
    story.append(Spacer(1, 3))
    story.append(
        Paragraph(
            "<b>Reproducibility &amp; Examiners Block:</b> Run <i>.\\start.ps1</i> (or <i>./start.sh</i>) for Demo Mode on port 8000, or <i>python -m eval.run_eval</i> for frozen verification. <i>First Examiner (Red) / Second Examiner (Green) Marks: ________ / 15</i>.",
            st_body_flat,
        )
    )

    doc.build(story)
    return int(doc.page)


# ---------------------------------------------------------------------------
# python-docx Two-Column IEEE Word Builder
# ---------------------------------------------------------------------------
def _set_cell_margins(cell: Any, top: int = 40, bottom: int = 40, left: int = 60, right: int = 60) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    tcMar = OxmlElement("w:tcMar")
    for side, val in (("top", top), ("bottom", bottom), ("left", left), ("right", right)):
        node = OxmlElement(f"w:{side}")
        node.set(qn("w:w"), str(val))
        node.set(qn("w:type"), "dxa")
        tcMar.append(node)
    tcPr.append(tcMar)


def _set_cell_shading(cell: Any, fill_hex: str) -> None:
    tcPr = cell._tc.get_or_add_tcPr()
    shd = OxmlElement("w:shd")
    shd.set(qn("w:val"), "clear")
    shd.set(qn("w:color"), "auto")
    shd.set(qn("w:fill"), fill_hex)
    tcPr.append(shd)


def build_docx(metrics: dict[str, Any], out_docx: Path) -> None:
    d = docx.Document()
    sec0 = d.sections[0]
    sec0.page_width = Inches(8.5)
    sec0.page_height = Inches(11.0)
    sec0.top_margin = Inches(0.55)
    sec0.bottom_margin = Inches(0.55)
    sec0.left_margin = Inches(0.58)
    sec0.right_margin = Inches(0.58)

    normal = d.styles["Normal"]
    normal.font.name = "Times New Roman"
    normal.font.size = Pt(9.2)
    normal.paragraph_format.space_after = Pt(2.5)
    normal.paragraph_format.line_spacing = 1.12

    ftr = sec0.footer.paragraphs[0]
    ftr.alignment = WD_ALIGN_PARAGRAPH.CENTER
    fr = ftr.add_run("AID201A: Artificial Intelligence · Ramaiah University of Applied Sciences · Clausio IEEE Report")
    fr.font.name = "Times New Roman"
    fr.font.size = Pt(7.5)
    fr.font.color.rgb = RGBColor(0x47, 0x55, 0x69)

    pt = d.add_paragraph()
    pt.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pt.paragraph_format.space_after = Pt(3)
    rt = pt.add_run("Clausio: An Explainable Symbolic Document Question Answering System Using Defeasible Logic and Universal Clause Compilation")
    rt.bold = True
    rt.font.name = "Times New Roman"
    rt.font.size = Pt(14.5)

    pa = d.add_paragraph()
    pa.alignment = WD_ALIGN_PARAGRAPH.CENTER
    pa.paragraph_format.space_after = Pt(4)
    ra = pa.add_run(
        "Department of Computer Science and Engineering, Faculty of Engineering & Technology, Ramaiah University of Applied Sciences\n"
        "B. Tech. (3rd Semester / 2025) · Course: AID201A (Artificial Intelligence) · Assignment-1 (15 Marks)\n"
        "Student Name & Register No.: [Enter on Printed Copy] · Course Leaders: Dr. P. Padma Priya Dharishini, Dr. Tejashwini Gadag, Ms. Tanushree"
    )
    ra.font.name = "Times New Roman"
    ra.font.size = Pt(8.6)

    dev = metrics["splits"]["dev"]
    held = metrics["splits"]["heldout"]
    para = metrics["splits"]["paraphrase"]
    ab_map = {a["code"]: a for a in metrics["ablation"]}
    scal = {s["rules"]: s for s in metrics["scalability"]}
    cats = dev["categories"]

    sec_cols = d.add_section(WD_SECTION.CONTINUOUS)
    sec_cols.top_margin = sec0.top_margin
    sec_cols.bottom_margin = sec0.bottom_margin
    sec_cols.left_margin = sec0.left_margin
    sec_cols.right_margin = sec0.right_margin
    sectPr = sec_cols._sectPr
    cols = sectPr.xpath("./w:cols")[0]
    cols.set(qn("w:num"), "2")
    cols.set(qn("w:space"), "320")

    p_abs = d.add_paragraph()
    p_abs.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_abs.paragraph_format.space_after = Pt(3)
    r_al = p_abs.add_run("Abstract—")
    r_al.bold = True
    r_al.italic = True
    r_al.font.size = Pt(8.8)
    r_ab = p_abs.add_run(
        "Normative, academic, and financial documents contain dense numeric thresholds, cross-clause exceptions, and strict prohibitions where stochastic Retrieval-Augmented Generation (RAG) and Large Language Models (LLMs) suffer from silent hallucinations. We present Clausio, an explainable Document Question Answering (QA) engine built purely via symbolic Artificial Intelligence—combining structural parsing, a Universal Clause Compiler with automatic concept induction, typed Knowledge Representation (Rule DSL + ontology DAG), Robinson unification, tabled SLD resolution, stratified Negation as Failure, Nute-style defeasible override resolution, interval constraint solving, and calibrated two-sided abstention. Zero NLP, embeddings, vector databases, or LLMs run in extraction, retrieval, or reasoning (an optional local LLM rephraser remains OFF by default). Evaluated under strict multi-split scoring on SHA-256 frozen datasets, Clausio achieves 94.44% accuracy on curated Dev (N=126, 95% CI [90.5%, 98.4%], 0.79% wrong-confident), 81.25% on unseen Held-Out policies via universal extraction alone (N=64, 0.00% wrong-confident), and 89.39% on blind Paraphrase queries (N=66, 0.00% wrong-confident), maintaining 0.383 ms indexed lookup at 100,000 rules and 239.80 ms p95 end-to-end latency."
    )
    r_ab.bold = True
    r_ab.font.size = Pt(8.6)

    p_kw = d.add_paragraph()
    p_kw.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
    p_kw.paragraph_format.space_after = Pt(4)
    r_kl = p_kw.add_run("Index Terms—")
    r_kl.bold = True
    r_kl.italic = True
    r_kl.font.size = Pt(8.6)
    r_kt = p_kw.add_run("Knowledge Representation, Defeasible Logic, Tabled SLD Resolution, Document QA, Universal Clause Compiler, Abstention.")
    r_kt.bold = True
    r_kt.font.size = Pt(8.6)

    def add_h1(txt: str) -> None:
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(6)
        p.paragraph_format.space_after = Pt(2.5)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(txt)
        r.bold = True
        r.font.size = Pt(9.8)

    def add_h2(txt: str) -> None:
        p = d.add_paragraph()
        p.paragraph_format.space_before = Pt(3.5)
        p.paragraph_format.space_after = Pt(1.5)
        p.paragraph_format.keep_with_next = True
        r = p.add_run(txt)
        r.bold = True
        r.italic = True
        r.font.size = Pt(9.1)

    def add_body(txt: str, indent: bool = True) -> None:
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.first_line_indent = Inches(0.12 if indent else 0.0)
        p.paragraph_format.space_after = Pt(2.5)
        r = p.add_run(txt)
        r.font.size = Pt(9.1)

    def add_fig(img_path: Path, caption: str, w_in: float = 3.45) -> None:
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.CENTER
        p.paragraph_format.space_before = Pt(2)
        p.paragraph_format.space_after = Pt(1)
        p.paragraph_format.keep_with_next = True
        p.add_run().add_picture(str(img_path), width=Inches(w_in))
        pc = d.add_paragraph()
        pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pc.paragraph_format.space_after = Pt(3.5)
        rc = pc.add_run(caption)
        rc.italic = True
        rc.font.size = Pt(7.8)

    def add_tbl(caption: str, headers: list[str], rows: list[list[str]]) -> None:
        pc = d.add_paragraph()
        pc.alignment = WD_ALIGN_PARAGRAPH.CENTER
        pc.paragraph_format.space_before = Pt(3.5)
        pc.paragraph_format.space_after = Pt(1)
        pc.paragraph_format.keep_with_next = True
        rc = pc.add_run(caption)
        rc.italic = True
        rc.font.size = Pt(7.8)

        tbl = d.add_table(rows=1 + len(rows), cols=len(headers))
        tbl.alignment = WD_TABLE_ALIGNMENT.CENTER
        tbl.style = "Table Grid"
        for ci, h in enumerate(headers):
            c = tbl.rows[0].cells[ci]
            _set_cell_shading(c, "E2E8F0")
            _set_cell_margins(c)
            p = c.paragraphs[0]
            p.paragraph_format.space_after = Pt(0)
            r = p.add_run(h)
            r.bold = True
            r.font.size = Pt(7.4)
        for ri, row in enumerate(rows, start=1):
            for ci, val in enumerate(row):
                c = tbl.rows[ri].cells[ci]
                _set_cell_margins(c)
                p = c.paragraphs[0]
                p.paragraph_format.space_after = Pt(0)
                r = p.add_run(val)
                r.font.size = Pt(7.4)

    add_h1("I. INTRODUCTION & DESIGN JUSTIFICATION")
    add_body(
        "Institutional regulations—such as university academic codes, scholarship brackets, and laboratory safety manuals—govern high-stakes decisions requiring exact numeric fidelity, clause-level accountability, and principled refusal when evidence is absent. Under AID201A Assignment-1 constraints, NLP toolkits and RAG are explicitly prohibited. Probabilistic vector retrieval struggles on three policy phenomena: (1) non-monotonic exception overrides split across pages, (2) multi-hop arithmetic and bracket tables combining variables across clauses, and (3) unanswerable out-of-scope queries requiring explicit abstention rather than guessing [1], [3]."
    )
    add_body(
        "Clausio formulates Document QA as formal Knowledge Representation (KR) and theorem-proving search [2], [7]. Every ingested document compiles into deterministic typed facts and defeasible rules preserving exact page, clause ID, and sentence-span provenance. Zero statistical NLP/ML dependencies are permitted, enforced by automated import guards; an isolated local LLM rephraser stays OFF by default across all evaluations."
    )
    add_fig(PACK / "architecture_diagram.png", "Fig. 1. Six-stage deterministic symbolic pipeline separating ingestion, universal compilation, typed KB, tabled defeasible engine, and composer.")

    add_h1("II. DOCUMENT PROCESSING & KB CONSTRUCTION (3 MARKS)")
    add_h2("A. Structural Ingestion & Provenance Tracking")
    add_body(
        "Clausio ingests DOCX, text-selectable PDF, and TXT files up to 20 MB while rejecting empty or corrupted uploads. Using XML heading/list hierarchy for DOCX and pdfplumber layouts for PDF, the parser builds numbered clause trees, resolves merged table cells, and indexes cross-reference links. Every extracted artifact carries Provenance(doc_id, page, clause_id, span_text) for clickable source highlighting."
    )
    add_h2("B. Universal Clause Compiler & Concept Induction")
    add_body(
        "To generalize across unseen documents without per-document hardcoding, extract/universal.py implements a deterministic normative grammar over modal markers (shall, must, may, prohibited), conditions (if, unless, provided that, subject to), numeric comparators (at least, exceeds, between X and Y), defined terms, and table rows. Unit normalizers convert percentages, Indian lakh/crore values, durations, and 24-hour times into typed Num(value, unit) terms. Following extraction, induce_ontology_from_document automatically registers askable body concepts vs derived head outcomes while preserving explicit NumTerm arities and inducing synonyms directly from document headers."
    )
    add_h2("C. Typed Knowledge Representation & Static Validator")
    add_body(
        "Knowledge resides in KBStore using a typed AST (Atom, Var, Num, Str, Compound), an ontology DAG supporting transitive is-a closure [10], and a human-editable Rule DSL parsed via recursive descent. Static validation flags undefined predicates, arity mismatches, cycles, and priority inversions before committing rule edits."
    )

    add_h1("III. QUESTION PROCESSING & LOGICAL REASONING (7 MARKS)")
    add_h2("A. Symbolic Query Compiler & Dialogue Memory")
    add_body(
        "Questions undergo deterministic unit normalization, scanning with an Aho-Corasick-style longest-match ConceptTrie [1], and bounded Damerau-Levenshtein edit distance (<= 2 edits) for typo robustness [5], [6]. Scored cues classify 12 reasoning intents and bind adjacent quantities to compatible typed concept slots while filtering quoted rule thresholds. Multi-turn follow-ups inherit goals and update session facts strictly on follow-up or scenario cues so unrelated questions cleanly abstain."
    )
    add_h2("B. Unification, Tabled SLD & Defeasible Logic")
    add_body(
        "The engine runs Robinson unification with occurs check, semi-naive forward chaining [4], and tabled SLD backward chaining guaranteeing polynomial termination across cycles [2], [9], alongside stratified NAF and aggregate operators. Normative conflicts resolve via Nute-style defeasible logic [3]: (1) priority-ordered explicit exception_of links matching predicate and subject prefix across multi-slot heads, (2) strict over defeasible precedence, and (3) integer priority. Equal-priority ties report explicit conflicts."
    )
    add_h2("C. Diagnostics, Abduction, CSP Solver & Live Teaching")
    add_body(
        "Explainability modules include: (i) Why-Not rule diagnostics (POST /explain/rule), (ii) Horn abduction requesting minimal missing askable facts (need_info) [8], (iii) interval constraint back-propagation for numeric thresholds, (iv) multi-policy cross-document comparison, and (v) live Teach Clausio Rule DSL authoring with Before vs. After answer diffs."
    )

    add_h1("IV. ANSWER GENERATION & EVALUATION (5 MARKS)")
    add_h2("A. Provenance Templates, Calibration & Abstention")
    add_body(
        "Derivations format through deterministic templates outputting verdicts, proof trees, sentence-span citations, and defeated exception logs. Multi-factor confidence scoring combines match exactness, extraction confidence, proof depth, assumption count, and conflict penalties; unmapped or low-confidence queries fail safely to 'Not found in the document.'"
    )
    add_h2("B. Strict Multi-Split Benchmark & Ablations")
    add_body(
        "Metrics use strict deterministic scoring (LLM disabled) across three SHA-256 frozen datasets: Dev (126 curated questions), Held-Out (64 unseen-policy questions evaluated via pure universal extraction), and Paraphrase (66 blind rewordings), with 1000-sample bootstrap 95% CIs (seed=2026)."
    )

    add_tbl(
        "TABLE I. Strict Three-Split Benchmark Summary (LLM Disabled)",
        ["Split", "N", "Acc.", "95% CI", "Cl. F1", "W-Conf", "Lat."],
        [
            ["Dev", str(dev["total_questions"]), f"{dev['overall_accuracy']*100:.2f}%", f"[{dev['accuracy_ci_95'][0]*100:.1f},{dev['accuracy_ci_95'][1]*100:.1f}]", f"{dev['clause_f1']:.3f}", f"{dev['wrong_confident_rate']*100:.2f}%", f"{dev['mean_latency_ms']:.1f}ms"],
            ["Held-Out", str(held["total_questions"]), f"{held['overall_accuracy']*100:.2f}%", f"[{held['accuracy_ci_95'][0]*100:.1f},{held['accuracy_ci_95'][1]*100:.1f}]", f"{held['clause_f1']:.3f}", f"{held['wrong_confident_rate']*100:.2f}%", f"{held['mean_latency_ms']:.1f}ms"],
            ["Paraphrase", str(para["total_questions"]), f"{para['overall_accuracy']*100:.2f}%", f"[{para['accuracy_ci_95'][0]*100:.1f},{para['accuracy_ci_95'][1]*100:.1f}]", f"{para['clause_f1']:.3f}", f"{para['wrong_confident_rate']*100:.2f}%", f"{para['mean_latency_ms']:.1f}ms"],
        ],
    )
    add_fig(PACK / "split_comparison.png", "Fig. 2. Strict accuracy (with 95% bootstrap CIs) across Dev, Held-Out, and Paraphrase splits.")

    ab_rows = []
    short_names = {"A": "(A) Full System", "B": "(B) No Fuzzy", "C": "(C) Lookup Only", "D": "(D) No Defeasible", "E": "(E) No Tabling", "F": "(F) No Abstention", "G": "(G) Univ. Only", "H": "(H) Curated Only"}
    for vid in ["A", "B", "C", "D", "E", "F", "G", "H"]:
        a = ab_map[vid]
        ab_rows.append([short_names[vid], f"{a['accuracy']*100:.1f}%", f"{a['delta']*100:+.1f}%", f"{a['heldout_accuracy']*100:.1f}%", f"{a['paraphrase_accuracy']*100:.1f}%", f"{a['wrong_confident_rate']*100:.2f}%"])
    add_tbl("TABLE II. Multi-Split Component & Generalisation Ablations", ["Variant", "Dev", "Delta", "Held", "Para", "W-Conf"], ab_rows)
    add_fig(PACK / "ablation_bars.png", "Fig. 3. Ablation results proving -65.9% drop without inference (C) and 81.2% vs 6.2% unseen transfer (G vs H).")

    cat_rows = [[str(cd["category"]).replace("_", " "), str(cd["total"]), f"{cd['accuracy']*100:.1f}%", f"{cd['clause_f1']:.3f}", f"{cd['mean_latency_ms']:.1f}ms"] for cd in sorted(cats, key=lambda x: str(x["category"]))]
    add_tbl("TABLE III. Dev Per-Category Performance (12 Categories)", ["Category", "N", "Acc.", "Cl. F1", "Lat."], cat_rows)
    add_fig(PACK / "accuracy_by_category.png", "Fig. 4. Per-category strict accuracy across the 126-question Dev suite.")

    add_h2("C. Findings, Scalability & Failure Analysis")
    add_body(
        "Disabling symbolic inference (C) collapses Dev accuracy by -65.9% (94.4% -> 28.6%) and Held-Out to 28.1%. Removing defeasible priorities (D) drops Dev by -7.9% and doubles wrong-confident rate. Crucially, Curated Only (H) falls to 6.2% on unseen Held-Out policies whereas Universal Compiler Only (G) attains 81.25% with 0.00% wrong-confident answers and 100.0% abstention recall. On Held-Out, structured policies score 100.0% on hr_leave_attendance_policy (16/16), 100.0% on bank_loan_terms (16/16), and 75.0% on library_equipment_policy (12/16), with 8/12 misses confined to unnumbered assignment rubric prose (assignment_aid201a_spec, 50.0%)."
    )
    add_tbl(
        "TABLE IV. KB Indexing Scalability & End-to-End Pipeline Latency",
        ["Workload / Scale", "Build", "Query Latency", "Memory"],
        [
            ["100 synthetic rules", f"{scal[100]['build_ms']:.2f} ms", f"{scal[100]['query_ms']:.3f} ms", f"{scal[100]['peak_mb']:.2f} MB"],
            ["1,000 synthetic rules", f"{scal[1000]['build_ms']:.2f} ms", f"{scal[1000]['query_ms']:.3f} ms", f"{scal[1000]['peak_mb']:.2f} MB"],
            ["10,000 synthetic rules", f"{scal[10000]['build_ms']:.2f} ms", f"{scal[10000]['query_ms']:.3f} ms", f"{scal[10000]['peak_mb']:.2f} MB"],
            ["100,000 synthetic rules", f"{scal[100000]['build_ms']:.2f} ms", f"{scal[100000]['query_ms']:.3f} ms", f"{scal[100000]['peak_mb']:.2f} MB"],
            ["3-Doc Full QA (N=126)", "Preloaded", "93.8 / 239.8 p95 ms", "Single Port"],
        ],
    )
    add_fig(PACK / "latency_vs_kb_size.png", "Fig. 5. Warm indexed query latency scaling from 100 to 100,000 rules.")

    add_h1("V. CONCLUSION & LIMITATIONS")
    add_body(
        "Clausio establishes that symbolic AI—combining universal clause compilation, concept induction, tabled resolution, and defeasible overrides—delivers transparent, reproducible Document QA without NLP or RAG. Limitations include scanned-PDF OCR dependence, unnumbered rubric prose, linear numeric CSP bounds, and intentional abstention on zero-overlap idioms."
    )

    add_h1("REFERENCES")
    for rtxt in [
        "[1] S. Russell and P. Norvig, Artificial Intelligence: A Modern Approach, 4th ed. Pearson, 2020.",
        "[2] J. W. Lloyd, Foundations of Logic Programming, 2nd ed. Springer-Verlag, 1987.",
        "[3] D. Nute, 'Defeasible reasoning,' Proc. 20th HICSS, 1987, pp. 440-447.",
        "[4] C. L. Forgy, 'Rete: A fast algorithm for pattern matching,' Artificial Intelligence, vol. 19, no. 1, 1982.",
        "[5] V. I. Levenshtein, 'Binary codes capable of correcting deletions, insertions, and reversals,' Sov. Phys. Dokl., 1966.",
        "[6] F. J. Damerau, 'A technique for computer detection of spelling errors,' Commun. ACM, vol. 7, no. 3, 1964.",
        "[7] R. Kowalski, 'Algorithm = Logic + Control,' Commun. ACM, vol. 22, no. 7, 1979.",
        "[8] D. Poole, 'Probabilistic Horn abduction and Bayesian networks,' Artificial Intelligence, vol. 64, 1993.",
        "[9] T. Swift and D. S. Warren, 'XSB: Extending Prolog with tabled logic programming,' TPLP, vol. 12, 2012.",
        "[10] F. Baader et al., The Description Logic Handbook, 2nd ed. Cambridge Univ. Press, 2007.",
        "[11] RUAS, 'AID201A Artificial Intelligence Assignment-1 Specification,' Dept. CSE, 2026.",
        "[12] S. Tiwari et al., 'FastAPI & Pydantic v2 Deterministic Typed Schema Design,' 2024.",
    ]:
        p = d.add_paragraph()
        p.alignment = WD_ALIGN_PARAGRAPH.JUSTIFY
        p.paragraph_format.left_indent = Inches(0.18)
        p.paragraph_format.first_line_indent = Inches(-0.18)
        p.paragraph_format.space_after = Pt(1.5)
        rr = p.add_run(rtxt)
        rr.font.size = Pt(7.9)

    add_h1("APPENDIX: ASSIGNMENT RUBRIC & DEMO CHECKLIST")
    add_tbl(
        "Rubric Alignment & Examiner Verification Block",
        ["Criterion", "Marks", "Implemented Modules & Evidence"],
        [
            ["A. Doc Proc. & KB", "3", "ingest/, universal.py, bootstrap.py, Rule DSL (Sec. II)"],
            ["B. Question & Reason.", "7", "Trie+DL, Tabled SLD, Defeasible, CSP (Sec. III)"],
            ["C. Answer & Eval.", "5", "94.44% Dev / 81.25% Held / 89.39% Para (Sec. IV)"],
            ["Boot & CO1-CO5", "15 Total", "start.ps1 / start.sh (Port 8000), 305+ passing tests"],
        ],
    )
    add_body("Examiners Block — First Examiner (Red) / Second Examiner (Green) Marks: ________ / 15.", indent=False)

    d.save(str(out_docx))


def main() -> None:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    metrics = _load_metrics()
    out_pdf = OUT_DIR / "Clausio_IEEE_Report.pdf"
    out_docx = OUT_DIR / "Clausio_IEEE_Report.docx"
    pages = build_pdf(metrics, out_pdf)
    build_docx(metrics, out_docx)
    print(f"Generated {out_pdf} ({pages} pages) and {out_docx}")
    assert pages <= 6, f"Report exceeded 6-page assignment cap: got {pages} pages"


if __name__ == "__main__":
    main()
