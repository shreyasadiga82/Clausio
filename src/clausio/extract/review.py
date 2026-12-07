"""Human-in-the-loop review queue for extracted facts and rules."""

from __future__ import annotations

from pathlib import Path

from clausio.extract.engine import ExtractedItem
from clausio.kb.dsl import format_rules, parse_rule
from clausio.kb.schema import Fact, Provenance, Rule
from clausio.kb.store import KBStore


class ReviewQueue:
    """Interactive review queue supporting accept, edit, reject, and manual additions."""

    def __init__(self, items: list[ExtractedItem] | None = None) -> None:
        self.items: dict[str, ExtractedItem] = {}
        if items:
            for item in items:
                self.items[item.id] = item

    def list_items(self, status: str | None = None) -> list[ExtractedItem]:
        """Return review items, optionally filtered by status."""
        if status is None:
            return list(self.items.values())
        return [it for it in self.items.values() if it.status == status]

    def accept(self, item_id: str) -> ExtractedItem:
        """Mark an extracted item as accepted."""
        item = self._require(item_id)
        item.status = "accepted"
        return item

    def reject(self, item_id: str) -> ExtractedItem:
        """Mark an extracted item as rejected."""
        item = self._require(item_id)
        item.status = "rejected"
        return item

    def edit_rule(self, item_id: str, dsl_text: str) -> ExtractedItem:
        """Replace an item's rule with edited DSL text and mark origin='manual'."""
        item = self._require(item_id)
        parsed = parse_rule(dsl_text)
        if item.rule is not None and not parsed.source.doc_id:
            parsed.source = item.rule.source
        parsed.origin = "manual"
        item.item_type = "rule"
        item.rule = parsed
        item.fact = None
        item.status = "edited"
        return item

    def edit_fact(self, item_id: str, updated: Fact) -> ExtractedItem:
        """Replace an item's fact and mark origin='manual'."""
        item = self._require(item_id)
        updated_copy = updated.model_copy(update={"origin": "manual"})
        item.item_type = "fact"
        item.fact = updated_copy
        item.rule = None
        item.status = "edited"
        return item

    def add_manual_rule(
        self,
        dsl_text: str,
        doc_id: str = "",
        clause_id: str = "",
        page: int = 1,
    ) -> ExtractedItem:
        """Add a brand-new manually authored rule to the queue."""
        parsed = parse_rule(dsl_text)
        if not parsed.source.doc_id and doc_id:
            parsed.source = Provenance(
                doc_id=doc_id,
                page=page,
                clause_id=clause_id or parsed.source.clause_id,
                span_text=parsed.source.span_text,
            )
        parsed.origin = "manual"
        item = ExtractedItem(
            id=parsed.id,
            item_type="rule",
            rule=parsed,
            pattern_id="manual",
            clause_id=parsed.source.clause_id or clause_id,
            confidence=1.0,
            status="edited",
        )
        self.items[item.id] = item
        return item

    def add_manual_fact(self, fact: Fact) -> ExtractedItem:
        """Add a manually authored fact to the queue."""
        manual_fact = fact.model_copy(update={"origin": "manual"})
        item = ExtractedItem(
            id=manual_fact.id,
            item_type="fact",
            fact=manual_fact,
            pattern_id="manual",
            clause_id=manual_fact.source.clause_id,
            confidence=manual_fact.confidence,
            status="edited",
        )
        self.items[item.id] = item
        return item

    def export_manual_rules(self, output_path: str | Path) -> int:
        """Save all manual/edited rules to a .rl file in rules/ and return count written."""
        manual_rules: list[Rule] = [
            it.rule
            for it in self.items.values()
            if it.rule is not None and (it.rule.origin == "manual" or it.status == "edited")
        ]
        out = Path(output_path)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(
            format_rules(manual_rules) + ("\n" if manual_rules else ""), encoding="utf-8"
        )
        return len(manual_rules)

    def apply_to_store(self, store: KBStore, include_pending: bool = False) -> int:
        """Apply accepted/edited (and optionally pending) items into a KBStore."""
        allowed = {"accepted", "edited"}
        if include_pending:
            allowed.add("pending")
        applied = 0
        for item in self.items.values():
            if item.status not in allowed:
                continue
            if item.fact is not None:
                if item.fact.id in store.facts:
                    store.update_fact(item.fact, actor="review_queue")
                else:
                    store.add_fact(item.fact, actor="review_queue")
                applied += 1
            elif item.rule is not None:
                if item.rule.id in store.rules:
                    store.update_rule(item.rule, actor="review_queue")
                else:
                    store.add_rule(item.rule, actor="review_queue")
                applied += 1
        return applied

    def _require(self, item_id: str) -> ExtractedItem:
        if item_id not in self.items:
            raise KeyError(f"Review item not found: {item_id}")
        return self.items[item_id]
