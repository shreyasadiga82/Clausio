"""Ontology manager: YAML loading, is-a inheritance closure, synonyms, and unit conversions."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import yaml

from clausio.kb.schema import Concept

# Canonical base unit scaling factors: unit -> (dimension, multiplier_to_base)
_UNIT_TABLE: dict[str, tuple[str, float]] = {
    "%": ("percent", 1.0),
    "percent": ("percent", 1.0),
    "pct": ("percent", 1.0),
    "percentage": ("percent", 1.0),
    "marks": ("score", 1.0),
    "mark": ("score", 1.0),
    "points": ("score", 1.0),
    "point": ("score", 1.0),
    "pt": ("score", 1.0),
    "pts": ("score", 1.0),
    "cgpa": ("gpa", 1.0),
    "sgpa": ("gpa", 1.0),
    "gpa": ("gpa", 1.0),
    "inr": ("currency", 1.0),
    "rs": ("currency", 1.0),
    "rs.": ("currency", 1.0),
    "rupee": ("currency", 1.0),
    "rupees": ("currency", 1.0),
    "lakh": ("currency", 100_000.0),
    "lakhs": ("currency", 100_000.0),
    "crore": ("currency", 10_000_000.0),
    "crores": ("currency", 10_000_000.0),
    "hour": ("time_hours", 1.0),
    "hours": ("time_hours", 1.0),
    "hr": ("time_hours", 1.0),
    "hrs": ("time_hours", 1.0),
    "day": ("time_hours", 24.0),
    "days": ("time_hours", 24.0),
    "week": ("time_hours", 168.0),
    "weeks": ("time_hours", 168.0),
    "month": ("time_hours", 720.0),  # Standard 30-day policy month
    "months": ("time_hours", 720.0),
    "year": ("time_hours", 8760.0),  # 365-day year
    "years": ("time_hours", 8760.0),
    "credit": ("credits", 1.0),
    "credits": ("credits", 1.0),
}

_CANONICAL_UNIT: dict[str, str] = {
    "percent": "%",
    "pct": "%",
    "percentage": "%",
    "mark": "marks",
    "point": "points",
    "pt": "points",
    "pts": "points",
    "rs": "INR",
    "rs.": "INR",
    "rupee": "INR",
    "rupees": "INR",
    "inr": "INR",
    "lakh": "lakh",
    "lakhs": "lakh",
    "crore": "crore",
    "crores": "crore",
    "hr": "hours",
    "hrs": "hours",
    "hour": "hours",
    "day": "days",
    "week": "weeks",
    "month": "months",
    "year": "years",
    "credit": "credits",
}


class UnitConversionError(ValueError):
    """Raised when converting between unknown or incompatible units."""


def normalize_unit(unit: str) -> str:
    """Normalize a unit string to its canonical surface symbol."""
    key = unit.strip().lower()
    return _CANONICAL_UNIT.get(key, unit.strip())


def are_compatible_units(unit_a: str, unit_b: str) -> bool:
    """Return True if two units belong to the same physical/policy dimension."""
    info_a = _UNIT_TABLE.get(unit_a.strip().lower())
    info_b = _UNIT_TABLE.get(unit_b.strip().lower())
    if info_a is None or info_b is None:
        return unit_a.strip().lower() == unit_b.strip().lower()
    return info_a[0] == info_b[0]


def convert_unit(value: float, from_unit: str, to_unit: str) -> float:
    """Convert a numeric value between compatible units."""
    key_from = from_unit.strip().lower()
    key_to = to_unit.strip().lower()
    if key_from == key_to:
        return value
    info_from = _UNIT_TABLE.get(key_from)
    info_to = _UNIT_TABLE.get(key_to)
    if info_from is None or info_to is None:
        raise UnitConversionError(f"Unknown unit in conversion: '{from_unit}' -> '{to_unit}'")
    if info_from[0] != info_to[0]:
        raise UnitConversionError(
            f"Incompatible unit dimensions: '{from_unit}' ({info_from[0]}) vs '{to_unit}' ({info_to[0]})"
        )
    base_val = value * info_from[1]
    return base_val / info_to[1]


class Ontology:
    """Concept hierarchy with is-a closure, synonym index, and unit metadata."""

    def __init__(self, concepts: list[Concept] | None = None) -> None:
        self.concepts: dict[str, Concept] = {}
        self._children: dict[str, set[str]] = {}
        self._synonym_index: dict[str, list[str]] = {}
        if concepts:
            for c in concepts:
                self.add_concept(c)

    def add_concept(self, concept: Concept) -> None:
        """Register or update a Concept and refresh synonym/is-a indexes."""
        self.concepts[concept.id] = concept
        for parent_id in concept.parents:
            self._children.setdefault(parent_id, set()).add(concept.id)
        surface_forms = [concept.id.replace("_", " "), concept.label, *concept.synonyms]
        for form in surface_forms:
            norm = " ".join(form.strip().lower().split())
            if not norm:
                continue
            bucket = self._synonym_index.setdefault(norm, [])
            if concept.id not in bucket:
                bucket.append(concept.id)

    def load_yaml_file(self, path: str | Path) -> int:
        """Load concepts from a YAML file; returns number of concepts added."""
        file_path = Path(path)
        raw: Any = yaml.safe_load(file_path.read_text(encoding="utf-8"))
        if not raw:
            return 0
        items = raw.get("concepts", raw) if isinstance(raw, dict) else raw
        if not isinstance(items, list):
            raise ValueError(f"Invalid ontology YAML structure in {file_path}")
        count = 0
        for item in items:
            concept = Concept.model_validate(item)
            self.add_concept(concept)
            count += 1
        return count

    @classmethod
    def from_directory(cls, directory: str | Path, *, include_examples: bool = False) -> Ontology:
        """Load *.yaml and *.yml ontology files in a directory (and optional examples/ pack)."""
        ont = cls()
        dir_path = Path(directory)
        if not dir_path.is_dir():
            return ont
        dirs = [dir_path]
        if include_examples and (dir_path / "examples").is_dir():
            dirs.append(dir_path / "examples")
        for d in dirs:
            for yml_path in sorted(list(d.glob("*.yaml")) + list(d.glob("*.yml"))):
                ont.load_yaml_file(yml_path)
        return ont

    def ancestors(self, concept_id: str) -> set[str]:
        """Compute transitive is-a ancestors for concept_id (excluding self)."""
        visited: set[str] = set()
        stack: list[str] = (
            list(self.concepts[concept_id].parents) if concept_id in self.concepts else []
        )
        while stack:
            cur = stack.pop()
            if cur in visited or cur == concept_id:
                continue
            visited.add(cur)
            if cur in self.concepts:
                stack.extend(self.concepts[cur].parents)
        return visited

    def descendants(self, concept_id: str) -> set[str]:
        """Compute transitive is-a descendants for concept_id (excluding self)."""
        visited: set[str] = set()
        stack: list[str] = list(self._children.get(concept_id, set()))
        while stack:
            cur = stack.pop()
            if cur in visited or cur == concept_id:
                continue
            visited.add(cur)
            stack.extend(self._children.get(cur, set()))
        return visited

    def is_a(self, child_id: str, parent_id: str) -> bool:
        """Return True if child_id equals parent_id or inherits from parent_id."""
        if child_id == parent_id:
            return True
        return parent_id in self.ancestors(child_id)

    def resolve_synonym(self, text: str) -> list[str]:
        """Return matching concept IDs for a normalized label or synonym."""
        norm = " ".join(text.strip().lower().split())
        return list(self._synonym_index.get(norm, []))

    def all_surface_forms(self) -> dict[str, list[str]]:
        """Return mapping of normalized surface form -> list of concept IDs."""
        return {k: list(v) for k, v in self._synonym_index.items()}

    def predicate_arities(self) -> dict[str, int]:
        """Return expected arities for concepts that specify a predicate."""
        arities: dict[str, int] = {}
        for concept in self.concepts.values():
            if concept.predicate:
                # Unary for boolean entities, binary (subject, value) otherwise
                arities[concept.predicate] = 1 if concept.value_type == "boolean" else 2
        return arities
