"""SLG-style memoization tabling with canonical call keys and KB-version invalidation."""

from __future__ import annotations

from dataclasses import dataclass, field

from clausio.infer.terms import (
    RTCompound,
    RTPredicateAtom,
    RTTerm,
    RTVar,
)


def canonical_term(term: RTTerm, var_map: dict[str, str]) -> RTTerm:
    """Normalize variable names inside a term to _V0, _V1, ... for variant tabling."""
    if isinstance(term, RTVar):
        if term.name not in var_map:
            var_map[term.name] = f"_V{len(var_map)}"
        return RTVar(var_map[term.name])
    if isinstance(term, RTCompound):
        return RTCompound(
            term.functor,
            tuple(canonical_term(a, var_map) for a in term.args),
        )
    return term


def canonical_goal_key(atom: RTPredicateAtom) -> RTPredicateAtom:
    """Return a canonical variant key for a goal atom."""
    var_map: dict[str, str] = {}
    return RTPredicateAtom(
        atom.predicate,
        tuple(canonical_term(a, var_map) for a in atom.args),
    )


@dataclass
class TableEntry:
    """Cached answers for a canonical goal key."""

    answers: list[RTPredicateAtom] = field(default_factory=list)
    seen_answers: set[RTPredicateAtom] = field(default_factory=set)
    complete: bool = False


class TableCache:
    """Memoization cache for tabled backward chaining with KB version invalidation."""

    def __init__(self, kb_version: int = 0) -> None:
        self.kb_version: int = kb_version
        self.entries: dict[RTPredicateAtom, TableEntry] = {}
        self.active_goals: set[RTPredicateAtom] = set()
        self.hits: int = 0
        self.misses: int = 0

    def ensure_version(self, kb_version: int) -> None:
        """Invalidate all cached entries if the Knowledge Base version changed."""
        if kb_version != self.kb_version:
            self.clear(kb_version)

    def clear(self, new_version: int | None = None) -> None:
        """Clear all tabled answers and active cycle markers."""
        self.entries.clear()
        self.active_goals.clear()
        if new_version is not None:
            self.kb_version = new_version

    def get_entry(self, goal: RTPredicateAtom) -> tuple[RTPredicateAtom, TableEntry | None]:
        """Look up the canonical entry for a goal."""
        key = canonical_goal_key(goal)
        entry = self.entries.get(key)
        if entry is not None and entry.complete:
            self.hits += 1
        else:
            self.misses += 1
        return key, entry

    def get_or_create(self, key: RTPredicateAtom) -> TableEntry:
        """Return existing TableEntry or create a fresh one."""
        entry = self.entries.get(key)
        if entry is None:
            entry = TableEntry()
            self.entries[key] = entry
        return entry

    def add_answer(self, key: RTPredicateAtom, instantiated_goal: RTPredicateAtom) -> bool:
        """Record a derived answer in the table; returns True if newly added."""
        entry = self.get_or_create(key)
        if instantiated_goal in entry.seen_answers:
            return False
        entry.seen_answers.add(instantiated_goal)
        entry.answers.append(instantiated_goal)
        return True
