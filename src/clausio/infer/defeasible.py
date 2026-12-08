"""Defeasible reasoning: strict vs defeasible, priority overrides, exception_of, and conflict reporting."""

from __future__ import annotations

from dataclasses import dataclass

from clausio.infer.proof import DefeatRecord, ProofNode
from clausio.infer.terms import RTPredicateAtom, format_rt_atom
from clausio.infer.unify import Subst
from clausio.kb.schema import Rule


@dataclass
class Derivation:
    """Single rule/fact derivation candidate for a goal prior to defeasible filtering."""

    atom: RTPredicateAtom
    subst: Subst
    proof: ProofNode
    rule: Rule | None  # None when derived directly from an explicit Fact


def _conflict_key(atom: RTPredicateAtom) -> tuple[str, tuple[object, ...]]:
    """Group conclusions targeting the same predicate and subject (prefix before final outcome arg)."""
    if len(atom.args) >= 2:
        return atom.predicate, atom.args[:-1]
    return atom.predicate, ()


_POLAR_PAIRS: tuple[frozenset[str], ...] = (
    frozenset({"yes", "no"}),
    frozenset({"true", "false"}),
    frozenset({"allow", "deny"}),
    frozenset({"allowed", "denied"}),
    frozenset({"permitted", "prohibited"}),
    frozenset({"pass", "fail"}),
    frozenset({"eligible", "ineligible"}),
    frozenset({"approved", "rejected"}),
)


def _is_polar_opposite(d1: Derivation, d2: Derivation) -> bool:
    v1 = getattr(d1.atom.args[-1], "value", None)
    v2 = getattr(d2.atom.args[-1], "value", None)
    if isinstance(v1, str) and isinstance(v2, str):
        pair = frozenset({v1.lower(), v2.lower()})
        return any(pair == p for p in _POLAR_PAIRS)
    return False


def _is_recursive_rule(rule: Rule) -> bool:
    pred = rule.head.predicate
    return any(hasattr(lit, "atom") and lit.atom.predicate == pred for lit in rule.body)


def _rules_conflict(d1: Derivation, d2: Derivation) -> bool:
    """Return True if two derivations produce contradictory conclusions on the same subject."""
    if d1.atom == d2.atom:
        return False
    if d1.atom.predicate != d2.atom.predicate or len(d1.atom.args) != len(d2.atom.args):
        return False
    if len(d1.atom.args) < 2:
        return False
    if d1.atom.args[:-1] != d2.atom.args[:-1] or d1.atom.args[-1] == d2.atom.args[-1]:
        return False

    r1, r2 = d1.rule, d2.rule
    if r1 is None or r2 is None:
        return False
    # Relational/recursive rules at equal priority (e.g. path(X, Y), ancestor(X, Y)) are multi-valued, not conflicts
    if _is_polar_opposite(d1, d2):
        return True
    if r1.exception_of == r2.id or r2.exception_of == r1.id:
        return True
    if r1.kind != r2.kind or r1.priority != r2.priority:
        return True
    if _is_recursive_rule(r1) or _is_recursive_rule(r2):
        return False
    return r1.id != r2.id


def _beats(winner: Derivation, loser: Derivation) -> str | None:
    """Return defeat reason string if winner strictly defeats loser, else None."""
    wr = winner.rule
    lr = loser.rule
    if wr is None or lr is None:
        return None

    # 1. Explicit exception_of relationship always defeats target when applicable
    if wr.exception_of == lr.id:
        return f"Rule {wr.id} is an explicit exception_of {lr.id}"

    # 2. Strict rules defeat defeasible rules
    if wr.kind == "strict" and lr.kind == "defeasible":
        return f"Strict rule {wr.id} overrides defeasible rule {lr.id}"
    if wr.kind == "defeasible" and lr.kind == "strict":
        return None

    # 3. Higher priority defeats lower priority on conflicting outcomes
    if wr.priority > lr.priority:
        return f"Rule {wr.id} (priority={wr.priority}) overrides {lr.id} (priority={lr.priority})"

    return None


def resolve_defeasible(
    derivations: list[Derivation],
) -> tuple[list[Derivation], list[DefeatRecord], list[str]]:
    """Filter derivations via defeasible defeat rules; return (surviving, defeat_records, conflict_msgs)."""
    if len(derivations) <= 1:
        return list(derivations), [], []

    defeated_indices: set[int] = set()
    defeat_records: list[DefeatRecord] = []
    seen_defeat_pairs: set[tuple[str, str]] = set()

    # Pass 1: Direct exception_of defeat (highest priority first so defeated exceptions don't cascade)
    order = sorted(
        range(len(derivations)),
        key=lambda idx: -(r.priority if (r := derivations[idx].rule) is not None else 0),
    )
    for i in order:
        if i in defeated_indices:
            continue
        d_win = derivations[i]
        if d_win.rule is None or d_win.rule.exception_of is None:
            continue
        target_id = d_win.rule.exception_of
        for j in range(len(derivations)):
            if i == j:
                continue
            d_lose = derivations[j]
            if d_lose.rule is None or d_lose.rule.id != target_id:
                continue
            same_key = _conflict_key(d_win.atom) == _conflict_key(d_lose.atom)
            same_subject_exc = (
                d_win.atom.predicate == d_lose.atom.predicate
                and len(d_win.atom.args) >= 2
                and len(d_lose.atom.args) >= 2
                and d_win.atom.args[0] == d_lose.atom.args[0]
            )
            if same_key or same_subject_exc:
                defeated_indices.add(j)
                pair = (d_lose.rule.id, d_win.rule.id)
                if pair not in seen_defeat_pairs:
                    seen_defeat_pairs.add(pair)
                    defeat_records.append(
                        DefeatRecord(
                            defeated_rule_id=d_lose.rule.id,
                            defeated_by_rule_id=d_win.rule.id,
                            reason=f"Exception rule {d_win.rule.id} defeated {d_lose.rule.id}",
                            source_defeated=d_lose.rule.source,
                            source_winner=d_win.rule.source,
                        )
                    )

    # Pass 2: Priority and strict-vs-defeasible conflicts among remaining derivations
    for i, d_win in enumerate(derivations):
        if i in defeated_indices:
            continue
        for j, d_lose in enumerate(derivations):
            if i == j or j in defeated_indices:
                continue
            if not _rules_conflict(d_win, d_lose):
                continue
            reason = _beats(d_win, d_lose)
            if reason is not None and d_win.rule is not None and d_lose.rule is not None:
                defeated_indices.add(j)
                pair = (d_lose.rule.id, d_win.rule.id)
                if pair not in seen_defeat_pairs:
                    seen_defeat_pairs.add(pair)
                    defeat_records.append(
                        DefeatRecord(
                            defeated_rule_id=d_lose.rule.id,
                            defeated_by_rule_id=d_win.rule.id,
                            reason=reason,
                            source_defeated=d_lose.rule.source,
                            source_winner=d_win.rule.source,
                        )
                    )

    surviving = [d for idx, d in enumerate(derivations) if idx not in defeated_indices]

    # Detect unresolved equal-priority conflicts among survivors
    conflicts: list[str] = []
    for i in range(len(surviving)):
        for j in range(i + 1, len(surviving)):
            if _rules_conflict(surviving[i], surviving[j]):
                r1_obj = surviving[i].rule
                r2_obj = surviving[j].rule
                r1 = r1_obj.id if r1_obj is not None else "fact"
                r2 = r2_obj.id if r2_obj is not None else "fact"
                msg = (
                    f"Contradictory conclusions: {format_rt_atom(surviving[i].atom)} ({r1}) "
                    f"vs {format_rt_atom(surviving[j].atom)} ({r2})"
                )
                if msg not in conflicts:
                    conflicts.append(msg)

    return surviving, defeat_records, conflicts
