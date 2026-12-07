"""Indexed Knowledge Base store with versioning, history, diffing, and fast JSON I/O."""

from __future__ import annotations

from collections.abc import Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, Field

from clausio.kb.schema import AtomTerm, Concept, Fact, NumTerm, Rule, StrTerm, Term


class KBChangeEntry(BaseModel):
    """Audit log record for a Knowledge Base mutation."""

    version: int
    timestamp: str
    actor: str
    action: Literal[
        "add_fact",
        "update_fact",
        "delete_fact",
        "add_rule",
        "update_rule",
        "delete_rule",
        "add_concept",
        "bulk_load",
    ]
    item_id: str
    summary: str


class KBDiff(BaseModel):
    """Structural diff between two Knowledge Base versions."""

    from_version: int
    to_version: int
    added_facts: list[str] = Field(default_factory=list)
    removed_facts: list[str] = Field(default_factory=list)
    modified_facts: list[str] = Field(default_factory=list)
    added_rules: list[str] = Field(default_factory=list)
    removed_rules: list[str] = Field(default_factory=list)
    modified_rules: list[str] = Field(default_factory=list)


class KnowledgeBaseSnapshot(BaseModel):
    """Serializable JSON envelope for persisting a full KBStore."""

    version: int = 0
    doc_ids: list[str] = Field(default_factory=list)
    facts: list[Fact] = Field(default_factory=list)
    rules: list[Rule] = Field(default_factory=list)
    concepts: list[Concept] = Field(default_factory=list)
    history: list[KBChangeEntry] = Field(default_factory=list)


def _arg0_key(args: Sequence[Term]) -> str | None:
    if not args:
        return None
    t = args[0]
    if isinstance(t, AtomTerm):
        return f"atom:{t.value}"
    if isinstance(t, StrTerm):
        return f"str:{t.value}"
    if isinstance(t, NumTerm):
        return f"num:{t.value}"
    return None


class KBStore:
    """In-memory indexed Knowledge Base store with JSON persistence and version tracking."""

    def __init__(self) -> None:
        self.version: int = 0
        self.doc_ids: set[str] = set()
        self.facts: dict[str, Fact] = {}
        self.rules: dict[str, Rule] = {}
        self.concepts: dict[str, Concept] = {}
        self.history: list[KBChangeEntry] = []

        # Secondary indexes
        self._facts_by_pred: dict[str, set[str]] = {}
        self._facts_by_pred_arg0: dict[tuple[str, str], set[str]] = {}
        self._rules_by_head_pred: dict[str, set[str]] = {}
        self._rules_by_head_arg0: dict[tuple[str, str], set[str]] = {}
        self._exceptions_by_target: dict[str, set[str]] = {}

    def _record(
        self,
        action: Literal[
            "add_fact",
            "update_fact",
            "delete_fact",
            "add_rule",
            "update_rule",
            "delete_rule",
            "add_concept",
            "bulk_load",
        ],
        item_id: str,
        summary: str,
        actor: str = "system",
    ) -> None:
        self.version += 1
        self.history.append(
            KBChangeEntry(
                version=self.version,
                timestamp=datetime.now(UTC).isoformat(),
                actor=actor,
                action=action,
                item_id=item_id,
                summary=summary,
            )
        )

    def _index_fact(self, fact: Fact) -> None:
        self._facts_by_pred.setdefault(fact.predicate, set()).add(fact.id)
        k0 = _arg0_key(fact.args)
        if k0 is not None:
            self._facts_by_pred_arg0.setdefault((fact.predicate, k0), set()).add(fact.id)
        if fact.source.doc_id:
            self.doc_ids.add(fact.source.doc_id)

    def _unindex_fact(self, fact: Fact) -> None:
        pred_set = self._facts_by_pred.get(fact.predicate)
        if pred_set is not None:
            pred_set.discard(fact.id)
        k0 = _arg0_key(fact.args)
        if k0 is not None:
            arg_set = self._facts_by_pred_arg0.get((fact.predicate, k0))
            if arg_set is not None:
                arg_set.discard(fact.id)

    def _index_rule(self, rule: Rule) -> None:
        pred = rule.head.predicate
        self._rules_by_head_pred.setdefault(pred, set()).add(rule.id)
        k0 = _arg0_key(rule.head.args)
        if k0 is not None:
            self._rules_by_head_arg0.setdefault((pred, k0), set()).add(rule.id)
        if rule.exception_of:
            self._exceptions_by_target.setdefault(rule.exception_of, set()).add(rule.id)
        if rule.source.doc_id:
            self.doc_ids.add(rule.source.doc_id)

    def _unindex_rule(self, rule: Rule) -> None:
        pred = rule.head.predicate
        pred_set = self._rules_by_head_pred.get(pred)
        if pred_set is not None:
            pred_set.discard(rule.id)
        k0 = _arg0_key(rule.head.args)
        if k0 is not None:
            arg_set = self._rules_by_head_arg0.get((pred, k0))
            if arg_set is not None:
                arg_set.discard(rule.id)
        if rule.exception_of:
            exc_set = self._exceptions_by_target.get(rule.exception_of)
            if exc_set is not None:
                exc_set.discard(rule.id)

    def add_fact(self, fact: Fact, actor: str = "system") -> None:
        """Add a new Fact to the KB; raises KeyError if ID already exists."""
        if fact.id in self.facts:
            raise KeyError(f"Duplicate fact ID: {fact.id}")
        self.facts[fact.id] = fact
        self._index_fact(fact)
        self._record("add_fact", fact.id, f"Added fact {fact.predicate}/{len(fact.args)}", actor)

    def update_fact(self, fact: Fact, actor: str = "system") -> None:
        """Update an existing Fact; raises KeyError if missing."""
        if fact.id not in self.facts:
            raise KeyError(f"Fact not found: {fact.id}")
        old = self.facts[fact.id]
        self._unindex_fact(old)
        self.facts[fact.id] = fact
        self._index_fact(fact)
        self._record("update_fact", fact.id, f"Updated fact {fact.predicate}", actor)

    def delete_fact(self, fact_id: str, actor: str = "system") -> bool:
        """Delete a Fact by ID; returns True if removed."""
        old = self.facts.pop(fact_id, None)
        if old is None:
            return False
        self._unindex_fact(old)
        self._record("delete_fact", fact_id, f"Deleted fact {old.predicate}", actor)
        return True

    def get_fact(self, fact_id: str) -> Fact | None:
        """Retrieve a Fact by ID."""
        return self.facts.get(fact_id)

    def query_facts(
        self,
        predicate: str | None = None,
        arg0: Term | None = None,
        truth: Literal["true", "false", "unknown"] | None = None,
    ) -> list[Fact]:
        """Query facts using predicate and optional arg0 indexes."""
        if predicate is not None and arg0 is not None:
            k0 = _arg0_key([arg0])
            if k0 is not None:
                ids = self._facts_by_pred_arg0.get((predicate, k0), set())
                candidates = [self.facts[fid] for fid in ids]
            else:
                ids = self._facts_by_pred.get(predicate, set())
                candidates = [self.facts[fid] for fid in ids]
        elif predicate is not None:
            ids = self._facts_by_pred.get(predicate, set())
            candidates = [self.facts[fid] for fid in ids]
        else:
            candidates = list(self.facts.values())

        if truth is not None:
            candidates = [f for f in candidates if f.truth == truth]
        return candidates

    def add_rule(self, rule: Rule, actor: str = "system") -> None:
        """Add a new Rule to the KB; raises KeyError if ID already exists."""
        if rule.id in self.rules:
            raise KeyError(f"Duplicate rule ID: {rule.id}")
        self.rules[rule.id] = rule
        self._index_rule(rule)
        self._record(
            "add_rule", rule.id, f"Added rule {rule.head.predicate}/{len(rule.head.args)}", actor
        )

    def update_rule(self, rule: Rule, actor: str = "system") -> None:
        """Update an existing Rule; raises KeyError if missing."""
        if rule.id not in self.rules:
            raise KeyError(f"Rule not found: {rule.id}")
        old = self.rules[rule.id]
        self._unindex_rule(old)
        self.rules[rule.id] = rule
        self._index_rule(rule)
        self._record("update_rule", rule.id, f"Updated rule {rule.head.predicate}", actor)

    def delete_rule(self, rule_id: str, actor: str = "system") -> bool:
        """Delete a Rule by ID; returns True if removed."""
        old = self.rules.pop(rule_id, None)
        if old is None:
            return False
        self._unindex_rule(old)
        self._record("delete_rule", rule_id, f"Deleted rule {old.head.predicate}", actor)
        return True

    def get_rule(self, rule_id: str) -> Rule | None:
        """Retrieve a Rule by ID."""
        return self.rules.get(rule_id)

    def query_rules(
        self,
        head_predicate: str | None = None,
        arg0: Term | None = None,
        kind: Literal["strict", "defeasible"] | None = None,
    ) -> list[Rule]:
        """Query rules using head predicate and optional arg0 indexes."""
        if head_predicate is not None and arg0 is not None:
            k0 = _arg0_key([arg0])
            if k0 is not None:
                # Include rules whose head arg0 is a variable (unindexed arg0)
                indexed = self._rules_by_head_arg0.get((head_predicate, k0), set())
                all_for_pred = self._rules_by_head_pred.get(head_predicate, set())
                candidates = [
                    self.rules[rid]
                    for rid in all_for_pred
                    if rid in indexed or _arg0_key(self.rules[rid].head.args) is None
                ]
            else:
                ids = self._rules_by_head_pred.get(head_predicate, set())
                candidates = [self.rules[rid] for rid in ids]
        elif head_predicate is not None:
            ids = self._rules_by_head_pred.get(head_predicate, set())
            candidates = [self.rules[rid] for rid in ids]
        else:
            candidates = list(self.rules.values())

        if kind is not None:
            candidates = [r for r in candidates if r.kind == kind]
        candidates.sort(key=lambda r: (-r.priority, r.id))
        return candidates

    def get_exceptions_for(self, rule_id: str) -> list[Rule]:
        """Return all rules declaring exception_of == rule_id."""
        ids = self._exceptions_by_target.get(rule_id, set())
        return sorted(
            (self.rules[rid] for rid in ids if rid in self.rules), key=lambda r: -r.priority
        )

    def add_concept(self, concept: Concept, actor: str = "system") -> None:
        """Add or update an ontology Concept in the store."""
        self.concepts[concept.id] = concept
        self._record("add_concept", concept.id, f"Upserted concept {concept.id}", actor)

    def load_bulk(
        self,
        facts: Sequence[Fact] = (),
        rules: Sequence[Rule] = (),
        concepts: Sequence[Concept] = (),
        actor: str = "system",
    ) -> None:
        """Insert many facts, rules, and concepts in a single version increment."""
        for c in concepts:
            self.concepts[c.id] = c
        for f in facts:
            self.facts[f.id] = f
            self._index_fact(f)
        for r in rules:
            self.rules[r.id] = r
            self._index_rule(r)
        self._record(
            "bulk_load",
            "bulk",
            f"Bulk loaded {len(facts)} facts, {len(rules)} rules, {len(concepts)} concepts",
            actor,
        )

    def to_snapshot(self) -> KnowledgeBaseSnapshot:
        """Create a serializable KnowledgeBaseSnapshot."""
        return KnowledgeBaseSnapshot(
            version=self.version,
            doc_ids=sorted(self.doc_ids),
            facts=list(self.facts.values()),
            rules=list(self.rules.values()),
            concepts=list(self.concepts.values()),
            history=list(self.history),
        )

    def save_json(self, path: str | Path) -> None:
        """Persist the Knowledge Base to a JSON file."""
        out_path = Path(path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(self.to_snapshot().model_dump_json(), encoding="utf-8")

    @classmethod
    def load_json(cls, path: str | Path) -> KBStore:
        """Load a Knowledge Base from a JSON file and rebuild secondary indexes."""
        raw = Path(path).read_text(encoding="utf-8")
        snap = KnowledgeBaseSnapshot.model_validate_json(raw)
        store = cls()
        store.version = snap.version
        store.doc_ids = set(snap.doc_ids)
        store.history = list(snap.history)
        for c in snap.concepts:
            store.concepts[c.id] = c
        for f in snap.facts:
            store.facts[f.id] = f
            store._index_fact(f)
        for r in snap.rules:
            store.rules[r.id] = r
            store._index_rule(r)
        return store

    def diff(self, other: KBStore) -> KBDiff:
        """Compute structural diff from self (older) to other (newer)."""
        added_facts = sorted(fid for fid in other.facts if fid not in self.facts)
        removed_facts = sorted(fid for fid in self.facts if fid not in other.facts)
        modified_facts = sorted(
            fid for fid in self.facts if fid in other.facts and self.facts[fid] != other.facts[fid]
        )

        added_rules = sorted(rid for rid in other.rules if rid not in self.rules)
        removed_rules = sorted(rid for rid in self.rules if rid not in other.rules)
        modified_rules = sorted(
            rid for rid in self.rules if rid in other.rules and self.rules[rid] != other.rules[rid]
        )

        return KBDiff(
            from_version=self.version,
            to_version=other.version,
            added_facts=added_facts,
            removed_facts=removed_facts,
            modified_facts=modified_facts,
            added_rules=added_rules,
            removed_rules=removed_rules,
            modified_rules=modified_rules,
        )
