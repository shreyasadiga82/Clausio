"""Declarative pattern-based knowledge extraction."""

from clausio.extract.coverage import CoverageReport, UnmatchedClause, compute_coverage
from clausio.extract.engine import (
    ExtractedItem,
    ExtractionReport,
    extract_document,
    populate_kb_from_items,
)
from clausio.extract.numeric import (
    ParsedNumber,
    ParsedRange,
    extract_numbers,
    extract_ranges,
    parse_comparator_phrase,
    parse_single_number,
    parse_word_number,
)
from clausio.extract.patterns import (
    AtomTemplate,
    CompiledPattern,
    EmitTemplate,
    LiteralTemplate,
    PatternMatch,
    PatternSpec,
    TablePatternSpec,
    load_pattern_file,
    load_patterns_from_directory,
)
from clausio.extract.review import ReviewQueue
from clausio.extract.universal import compile_universal_clause, draft_rule_suggestion

__all__ = [
    "AtomTemplate",
    "CompiledPattern",
    "CoverageReport",
    "EmitTemplate",
    "ExtractedItem",
    "ExtractionReport",
    "LiteralTemplate",
    "ParsedNumber",
    "ParsedRange",
    "PatternMatch",
    "PatternSpec",
    "ReviewQueue",
    "TablePatternSpec",
    "UnmatchedClause",
    "compile_universal_clause",
    "compute_coverage",
    "draft_rule_suggestion",
    "extract_document",
    "extract_numbers",
    "extract_ranges",
    "load_pattern_file",
    "load_patterns_from_directory",
    "parse_comparator_phrase",
    "parse_single_number",
    "parse_word_number",
    "populate_kb_from_items",
]
