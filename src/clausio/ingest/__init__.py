"""Document ingestion and structural clause parsing."""

from clausio.ingest.reader import ingest_file
from clausio.ingest.structure import (
    Clause,
    CrossRef,
    Document,
    IngestWarning,
    RawBlock,
    build_clause_tree,
)
from clausio.ingest.tables import Table, TableCellHint, extract_cell_hint

__all__ = [
    "Clause",
    "CrossRef",
    "Document",
    "IngestWarning",
    "RawBlock",
    "Table",
    "TableCellHint",
    "build_clause_tree",
    "extract_cell_hint",
    "ingest_file",
]
