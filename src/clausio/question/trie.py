"""Token-level concept trie for longest-match scanning over ontology and KB terms."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Literal

from pydantic import BaseModel, Field

from clausio.kb.ontology import Ontology
from clausio.kb.store import KBStore
from clausio.question.normalize import normalize_question


class TrieMatch(BaseModel):
    """Concept or entity match discovered in question tokens."""

    surface: str
    concept_ids: list[str] = Field(default_factory=list)
    start_token: int
    end_token: int
    score: float = 1.0
    match_type: Literal["exact", "fuzzy"] = "exact"


@dataclass
class _TrieNode:
    children: dict[str, _TrieNode] = field(default_factory=dict)
    concept_ids: list[str] = field(default_factory=list)
    surface: str = ""


class ConceptTrie:
    """Prefix trie over normalized token sequences of ontology labels, synonyms, and KB entities."""

    def __init__(self) -> None:
        self.root = _TrieNode()
        self.vocabulary: dict[str, list[str]] = {}

    def insert(self, phrase: str, concept_id: str) -> None:
        """Insert a phrase -> concept_id mapping into the trie."""
        norm = normalize_question(phrase)
        if not norm.tokens:
            return
        node = self.root
        for tok in norm.tokens:
            if tok not in node.children:
                node.children[tok] = _TrieNode()
            node = node.children[tok]
        if concept_id not in node.concept_ids:
            node.concept_ids.append(concept_id)
        node.surface = " ".join(norm.tokens)
        bucket = self.vocabulary.setdefault(node.surface, [])
        if concept_id not in bucket:
            bucket.append(concept_id)

    @classmethod
    def from_ontology_and_kb(
        cls,
        ontology: Ontology | None = None,
        kb: KBStore | None = None,
    ) -> ConceptTrie:
        """Build a ConceptTrie from ontology concepts/synonyms and KB predicates/atoms."""
        trie = cls()
        _UNIVERSAL_PREDS = {
            "document_property",
            "numeric_limit",
            "table_fact",
            "prohibited_action",
            "mandatory_rule",
            "clause_statement",
        }
        if ontology is not None:
            for concept in ontology.concepts.values():
                if concept.predicate in _UNIVERSAL_PREDS:
                    continue
                trie.insert(concept.id.replace("_", " "), concept.id)
                trie.insert(concept.label, concept.id)
                for syn in concept.synonyms:
                    trie.insert(syn, concept.id)
                if concept.predicate:
                    trie.insert(concept.predicate.replace("_", " "), concept.id)
        if kb is not None:
            for pred in set(kb._facts_by_pred) | set(kb._rules_by_head_pred):
                if pred in _UNIVERSAL_PREDS:
                    continue
                trie.insert(pred.replace("_", " "), pred)
            for fact in kb.facts.values():
                if fact.predicate in _UNIVERSAL_PREDS:
                    continue
                for arg in fact.args:
                    val = getattr(arg, "value", None)
                    if isinstance(val, str) and len(val) >= 2:
                        trie.insert(val.replace("_", " "), f"entity:{val}")
        return trie

    def longest_match_scan(self, tokens: list[str]) -> list[TrieMatch]:
        """Scan tokens left-to-right returning non-overlapping longest exact trie matches."""
        matches: list[TrieMatch] = []
        i = 0
        n = len(tokens)
        while i < n:
            node = self.root
            best_end = -1
            best_node: _TrieNode | None = None
            j = i
            while j < n and tokens[j] in node.children:
                node = node.children[tokens[j]]
                j += 1
                if node.concept_ids:
                    best_end = j
                    best_node = node
            if best_node is not None and best_end > i:
                matches.append(
                    TrieMatch(
                        surface=best_node.surface,
                        concept_ids=list(best_node.concept_ids),
                        start_token=i,
                        end_token=best_end,
                        score=1.0,
                        match_type="exact",
                    )
                )
                i = best_end
            else:
                i += 1
        return matches
