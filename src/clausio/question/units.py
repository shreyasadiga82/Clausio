"""Question-side unit and numeric quantity extraction."""

from __future__ import annotations

from pydantic import BaseModel

from clausio.extract.numeric import extract_numbers
from clausio.kb.ontology import convert_unit, normalize_unit


class ExtractedQuantity(BaseModel):
    """Quantity extracted from user question with canonical unit conversion."""

    value: float
    unit: str | None = None
    canonical_value: float
    canonical_unit: str | None = None
    raw: str
    start: int
    end: int
    is_ordinal: bool = False


def extract_quantities(text: str) -> list[ExtractedQuantity]:
    """Extract numeric values and convert compatible units (e.g. lakh -> INR)."""
    nums = extract_numbers(text)
    out: list[ExtractedQuantity] = []
    for n in nums:
        norm_u = normalize_unit(n.unit) if n.unit else None
        can_val = n.value
        can_unit = norm_u
        if norm_u in {"lakh", "crore"}:
            can_val = convert_unit(n.value, norm_u, "INR")
            can_unit = "INR"
        out.append(
            ExtractedQuantity(
                value=n.value,
                unit=norm_u,
                canonical_value=can_val,
                canonical_unit=can_unit,
                raw=n.raw,
                start=n.start,
                end=n.end,
                is_ordinal=n.is_ordinal,
            )
        )
    return out
