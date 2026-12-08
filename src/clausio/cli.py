"""Clausio Typer + Rich command-line interface."""

from __future__ import annotations

import json
import sys
import tempfile
from importlib.util import find_spec
from pathlib import Path
from typing import Annotated, Literal

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table as RichTable
from rich.tree import Tree

from clausio.answer import compose_answer
from clausio.extract import extract_document, load_patterns_from_directory, populate_kb_from_items
from clausio.infer import Engine, render_proof_text
from clausio.ingest.reader import ingest_file
from clausio.ingest.structure import Clause, Document
from clausio.kb import Atom, KBStore, Ontology, PredicateAtom, parse_program, validate_kb
from clausio.question import compile_question, load_intent_specs

ROOT = Path(__file__).resolve().parents[2]

app = typer.Typer(
    name="clausio",
    help="Explainable Document QA via Knowledge Bases and Logical Inference.",
    no_args_is_help=True,
)
console = Console()


@app.callback()
def main() -> None:
    """Clausio CLI root callback."""


def _render_clause_subtree(parent_node: Tree, clause: Clause, by_id: dict[str, Clause]) -> None:
    snippet = clause.text[:90] + ("..." if len(clause.text) > 90 else "")
    xref_badge = f" [cyan](xrefs: {len(clause.cross_refs)})[/cyan]" if clause.cross_refs else ""
    tbl_badge = (
        f" [magenta](tables: {', '.join(clause.table_ids)})[/magenta]" if clause.table_ids else ""
    )
    label = f"[bold]{clause.id}[/bold] [dim](p.{clause.page}, {clause.kind})[/dim]: {snippet}{xref_badge}{tbl_badge}"
    node = parent_node.add(label)
    for child_id in clause.children:
        if child_id in by_id:
            _render_clause_subtree(node, by_id[child_id], by_id)


def render_document_summary(doc: Document) -> None:
    """Print clause tree, warnings, cross-reference stats, and tables to the terminal."""
    tree = Tree(f"[bold green]{doc.title}[/bold green] ({doc.id}, {doc.pages} pages)")
    by_id = {c.id: c for c in doc.clauses}
    for clause in doc.clauses:
        if clause.parent_id is None:
            _render_clause_subtree(tree, clause, by_id)
    console.print(tree)

    resolved, total = doc.cross_ref_stats()
    console.print(
        f"\n[bold]Summary:[/bold] {len(doc.clauses)} clauses, {len(doc.tables)} tables, "
        f"internal cross-refs resolved: {resolved}/{total}"
    )

    for warn in doc.warnings:
        console.print(f"[yellow]WARNING (p.{warn.page}, {warn.code}):[/yellow] {warn.message}")

    for tbl in doc.tables:
        rt = RichTable(title=f"{tbl.id} (p.{tbl.page}, clause={tbl.clause_id})")
        for header in tbl.headers:
            rt.add_column(header)
        for row in tbl.rows:
            rt.add_row(*row)
        console.print(rt)


def _load_workspace_kb(
    doc_files: list[Path] | None = None,
    rules_files: list[Path] | None = None,
    *,
    include_examples: bool = False,
) -> tuple[KBStore, Ontology]:
    use_ex = include_examples or doc_files is None
    ont = Ontology.from_directory(ROOT / "ontology", include_examples=use_ex)
    pats, tpats = load_patterns_from_directory(ROOT / "patterns", include_examples=use_ex)
    kb = KBStore()
    files = doc_files or [
        p
        for p in sorted((ROOT / "data" / "corpus").iterdir())
        if p.is_file() and p.suffix.lower() in {".docx", ".pdf", ".txt", ".md"}
    ]
    for fpath in files:
        doc = ingest_file(fpath)
        rep = extract_document(doc, pats, ont, tpats)
        populate_kb_from_items(kb, rep.items)

    loaded_paths: set[Path] = set()
    rule_dirs = [ROOT / "rules"]
    if use_ex and (ROOT / "rules" / "examples").is_dir():
        rule_dirs.append(ROOT / "rules" / "examples")
    default_rls = [rl for rd in rule_dirs if rd.is_dir() for rl in sorted(rd.glob("*.rl"))]
    for rl in [*default_rls, *(rules_files or [])]:
        resolved = rl.resolve()
        if resolved in loaded_paths or not resolved.is_file():
            continue
        loaded_paths.add(resolved)
        r_list, f_list = parse_program(resolved.read_text(encoding="utf-8"))
        kb.load_bulk(facts=f_list, rules=r_list, actor="curated")
    return kb, ont


@app.command()
def ingest(
    file_path: Annotated[Path, typer.Argument(help="Path to DOCX, PDF, or TXT document")],
) -> None:
    """Ingest a document and print its hierarchical clause tree and extracted tables."""
    doc = ingest_file(file_path)
    render_document_summary(doc)


@app.command()
def extract(
    file_path: Annotated[Path, typer.Argument(help="Path to DOCX, PDF, or TXT document")],
    out_kb: Annotated[
        Path | None, typer.Option("--out", help="Optional JSON KB output path")
    ] = None,
) -> None:
    """Run declarative extraction on a document and print coverage + extracted rules/facts."""
    ont = Ontology.from_directory(ROOT / "ontology")
    pats, tpats = load_patterns_from_directory(ROOT / "patterns")
    doc = ingest_file(file_path)
    rep = extract_document(doc, pats, ont, tpats)
    console.print(
        Panel(
            f"[bold]Doc:[/bold] {rep.doc_id}\n"
            f"[bold]Extracted:[/bold] {rep.rules_count} rules, {rep.facts_count} facts "
            f"(table items: {rep.table_items_count})\n"
            f"[bold]Clause Coverage:[/bold] {rep.coverage.clause_coverage_pct:.1f}% "
            f"({rep.coverage.knowledge_producing_clauses}/{rep.coverage.evaluable_clauses})",
            title="Extraction Report",
        )
    )
    if out_kb is not None:
        kb = KBStore()
        populate_kb_from_items(kb, rep.items)
        kb.save_json(out_kb)
        console.print(f"[green]Saved KB to {out_kb}[/green]")


@app.command()
def ask(
    question: Annotated[str, typer.Argument(help="Natural language question to answer")],
    doc_path: Annotated[
        Path | None, typer.Option("--doc", help="Optional single document path")
    ] = None,
    rules_path: Annotated[
        list[Path] | None, typer.Option("--rules", help="Additional Rule DSL (.rl) file(s)")
    ] = None,
) -> None:
    """Ask a question against the corpus (or specified document) and show proof + citations."""
    kb, ont = _load_workspace_kb([doc_path] if doc_path else None, rules_path)
    specs = load_intent_specs(ROOT / "patterns" / "intents.yaml")
    cq = compile_question(question, ont, specs, kb=kb)
    card = compose_answer(cq, Engine(kb, ontology=ont))
    cits = ", ".join(f"{c.doc_id} Cl.{c.clause_id} (p.{c.page})" for c in card.citations) or "none"
    console.print(
        Panel(
            f"[bold]Verdict:[/bold] {card.verdict} | [bold]Confidence:[/bold] {card.confidence.band} ({card.confidence.score})\n"
            f"[bold]Answer:[/bold] {card.one_line_answer}\n"
            f"[bold]Query:[/bold] {cq.query_text}\n"
            f"[bold]Citations:[/bold] {cits}",
            title="Clausio Answer",
        )
    )
    for p in card.proof_trees:
        console.print(render_proof_text(p))


@app.command()
def explain(
    predicate: Annotated[str, typer.Argument(help="Goal predicate name (e.g. exam_eligible)")],
    subject: Annotated[str, typer.Option("--subject", help="Subject atom")] = "me",
    outcome: Annotated[str, typer.Option("--outcome", help="Expected outcome atom")] = "yes",
    mode: Annotated[Literal["why_not", "abduce"], typer.Option("--mode")] = "why_not",
) -> None:
    """Explain why a goal fails or what askable facts are missing."""
    kb, ont = _load_workspace_kb()
    eng = Engine(kb, ontology=ont)
    goal = PredicateAtom(predicate=predicate, args=[Atom(subject), Atom(outcome)])
    if mode == "abduce":
        sols = eng.abduce(goal)
        console.print(json.dumps([s.model_dump() for s in sols], indent=2))
    else:
        wn = eng.why_not(goal)
        console.print(json.dumps(wn.model_dump(), indent=2))


@app.command()
def validate(
    rules_path: Annotated[
        Path | None, typer.Argument(help="Optional Rule DSL (.rl) file to validate")
    ] = None,
) -> None:
    """Parse Rule DSL and run static Knowledge Base validation checks."""
    kb, _ = _load_workspace_kb(rules_files=[rules_path] if rules_path else None)
    rep = validate_kb(kb)
    console.print(
        Panel(
            f"[bold]Valid:[/bold] {rep.valid}\n"
            f"[bold]Rules:[/bold] {len(kb.rules)} | [bold]Facts:[/bold] {len(kb.facts)}\n"
            f"[bold]Errors:[/bold] {len(rep.errors)} | [bold]Warnings:[/bold] {len(rep.warnings)}",
            title="KB Validation Report",
        )
    )
    if not rep.valid:
        for err in rep.errors:
            console.print(f"[red]- {err.code} ({err.item_id}):[/red] {err.message}")
        raise typer.Exit(code=1)


@app.command()
def consistency(
    rules_path: Annotated[
        list[Path] | None, typer.Option("--rules", help="Additional Rule DSL (.rl) file(s)")
    ] = None,
) -> None:
    """Audit the Knowledge Base for contradictions, overlapping thresholds, and cycles."""
    kb, ont = _load_workspace_kb(rules_files=rules_path)
    rep = Engine(kb, ontology=ont).check_consistency()
    console.print(
        Panel(
            f"[bold]Consistent:[/bold] {rep.consistent}\n"
            f"[bold]Issues detected:[/bold] {len(rep.issues)}",
            title="Consistency Report",
        )
    )
    for issue in rep.issues[:25]:
        console.print(
            f"[{issue.severity}] {issue.category}: {issue.message} (rules={', '.join(issue.rule_ids)})"
        )


@app.command(name="eval")
def run_eval_cmd() -> None:
    """Run the gold evaluation suite and print summary metrics."""
    from clausio.api.routes.eval_settings import run_lightweight_gold_eval
    from clausio.api.state import AppState

    state = AppState(preload_corpus=True, require_auth=False, db_path=":memory:")
    res = run_lightweight_gold_eval(state)
    console.print(json.dumps(res, indent=2))


@app.command()
def doctor() -> None:
    """Verify Python runtime, dependencies, sample corpus, web build, and writable data dir."""
    checks: list[tuple[str, bool, str, str]] = []

    py_ok = sys.version_info >= (3, 11)
    checks.append(
        (
            "Python >= 3.11",
            py_ok,
            f"{sys.version_info.major}.{sys.version_info.minor}.{sys.version_info.micro}",
            "Install Python 3.11 or newer",
        )
    )

    req_mods = [
        "fastapi",
        "uvicorn",
        "pydantic",
        "docx",
        "pdfplumber",
        "yaml",
        "networkx",
        "rich",
        "typer",
        "httpx",
    ]
    missing_mods = [m for m in req_mods if find_spec(m) is None]
    checks.append(
        (
            "Core Python dependencies",
            len(missing_mods) == 0,
            "all present" if not missing_mods else f"missing: {', '.join(missing_mods)}",
            "Run: pip install -e .[dev]",
        )
    )

    sample_files = [
        ROOT / "data" / "corpus" / "academic_regulations.docx",
        ROOT / "data" / "corpus" / "scholarship_fee_policy.pdf",
        ROOT / "data" / "corpus" / "lab_hostel_conduct_policy.docx",
    ]
    missing_samples = [p.name for p in sample_files if not p.is_file()]
    checks.append(
        (
            "Sample corpus data",
            len(missing_samples) == 0,
            "3/3 documents present"
            if not missing_samples
            else f"missing: {', '.join(missing_samples)}",
            "Ensure data/corpus/* sample files are checked out",
        )
    )

    web_index = ROOT / "web" / "dist" / "index.html"
    checks.append(
        (
            "Frontend production build",
            web_index.is_file(),
            str(web_index.relative_to(ROOT))
            if web_index.is_file()
            else "web/dist/index.html missing",
            "Run: cd web && npm ci && npm run build",
        )
    )

    data_dir = ROOT / "data"
    writable = False
    write_detail = "untested"
    try:
        data_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.NamedTemporaryFile(dir=data_dir, prefix=".doctor_", delete=True) as tf:
            tf.write(b"ok")
            tf.flush()
        writable = True
        write_detail = "data/ is writable"
    except OSError as exc:
        write_detail = str(exc)
    checks.append(
        (
            "Writable data directory",
            writable,
            write_detail,
            "Check filesystem permissions on ./data",
        )
    )

    tbl = RichTable(title="Clausio Doctor Self-Check")
    tbl.add_column("Check")
    tbl.add_column("Status")
    tbl.add_column("Details")
    tbl.add_column("Fix Hint")
    all_ok = True
    for name, ok, detail, hint in checks:
        all_ok = all_ok and ok
        status = "[green]PASS[/green]" if ok else "[red]FAIL[/red]"
        tbl.add_row(name, status, detail, "" if ok else hint)
    console.print(tbl)
    if not all_ok:
        raise typer.Exit(code=1)


if __name__ == "__main__":
    app()
