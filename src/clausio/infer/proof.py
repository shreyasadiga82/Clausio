"""JSON-serializable ProofTree, DefeatRecord, and text rendering."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

from clausio.kb.schema import Provenance


class DefeatRecord(BaseModel):
    """Explanation record for a defeasible rule defeat."""

    defeated_rule_id: str
    defeated_by_rule_id: str
    reason: str
    source_defeated: Provenance | None = None
    source_winner: Provenance | None = None


class ProofNode(BaseModel):
    """Tree node capturing one inference step, fact lookup, builtin, or defeat."""

    goal: str
    status: Literal["proved", "fact", "builtin", "naf", "defeated", "failed"]
    rule_id: str | None = None
    rule_priority: int | None = None
    bindings: dict[str, str] = Field(default_factory=dict)
    source: Provenance | None = None
    children: list[ProofNode] = Field(default_factory=list)
    defeated_by: list[str] = Field(default_factory=list)
    note: str = ""

    def depth(self) -> int:
        """Return maximum depth of this proof tree."""
        if not self.children:
            return 1
        return 1 + max(c.depth() for c in self.children)

    def collect_sources(self) -> list[Provenance]:
        """Collect all distinct Provenance objects cited across the proof tree."""
        out: list[Provenance] = []
        seen: set[tuple[str, int, str]] = set()

        def _walk(node: ProofNode) -> None:
            if node.source is not None and node.source.clause_id:
                key = (node.source.doc_id, node.source.page, node.source.clause_id)
                if key not in seen:
                    seen.add(key)
                    out.append(node.source)
            for child in node.children:
                _walk(child)

        _walk(self)
        return out


def render_proof_text(node: ProofNode, indent: int = 0) -> str:
    """Render a ProofNode tree as a compact, human-readable ASCII tree."""
    pad = "  " * indent
    meta: list[str] = [node.status]
    if node.rule_id:
        meta.append(f"rule={node.rule_id}")
    if node.rule_priority is not None:
        meta.append(f"prio={node.rule_priority}")
    if node.source and node.source.clause_id:
        doc_part = f"{node.source.doc_id}:" if node.source.doc_id else ""
        meta.append(f"src={doc_part}cl.{node.source.clause_id}")
    if node.defeated_by:
        meta.append(f"defeated_by={','.join(node.defeated_by)}")
    line = f"{pad}- {node.goal} [{', '.join(meta)}]"
    if node.note:
        line += f" ({node.note})"
    lines = [line]
    for child in node.children:
        lines.append(render_proof_text(child, indent + 1))
    return "\n".join(lines)
