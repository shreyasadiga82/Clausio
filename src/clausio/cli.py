"""Clausio Typer + Rich command-line interface."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table as RichTable
from rich.tree import Tree

from clausio.ingest.reader import ingest_file
from clausio.ingest.structure import Clause, Document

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


@app.command()
def ingest(
    file_path: Annotated[Path, typer.Argument(help="Path to DOCX, PDF, or TXT document")],
) -> None:
    """Ingest a document and print its hierarchical clause tree and extracted tables."""
    doc = ingest_file(file_path)
    render_document_summary(doc)


if __name__ == "__main__":
    app()
