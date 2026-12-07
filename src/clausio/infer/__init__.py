"""Logical inference, defeasible reasoning, abduction, counterfactuals, and solvers."""

from __future__ import annotations

from collections.abc import Sequence
from typing import Literal

from clausio.infer.abduce import AbductiveSolution, abduce_missing_facts
from clausio.infer.backward import BackwardChainer, InferenceResult
from clausio.infer.consistency import ConsistencyIssue, ConsistencyReport, check_consistency
from clausio.infer.counterfactual import (
    CounterfactualResult,
    FactChange,
    find_minimal_counterfactual,
)
from clausio.infer.defeasible import Derivation, resolve_defeasible
from clausio.infer.forward import DerivedFactRecord, ForwardChainer, ForwardState
from clausio.infer.proof import DefeatRecord, ProofNode, render_proof_text
from clausio.infer.solver import RequirementResult, solve_numeric_requirement
from clausio.infer.tabling import TableCache
from clausio.infer.terms import (
    RTAtom,
    RTCompound,
    RTNum,
    RTPredicateAtom,
    RTStr,
    RTTerm,
    RTVar,
    format_rt_atom,
    format_rt_term,
    to_kb_atom,
    to_kb_term,
    to_rt_atom,
    to_rt_term,
)
from clausio.infer.unify import (
    Subst,
    apply_subst,
    apply_subst_atom,
    occurs_in,
    rename_rule,
    unify,
    unify_atoms,
    walk,
)
from clausio.infer.whynot import RuleFailureReason, WhyNotReport, explain_why_not
from clausio.kb.ontology import Ontology
from clausio.kb.schema import Fact, PredicateAtom
from clausio.kb.store import KBStore


class Engine:
    """Unified high-level inference engine over a KBStore and optional Ontology."""

    def __init__(
        self,
        kb: KBStore,
        ontology: Ontology | None = None,
        askable_predicates: set[str] | None = None,
        max_depth: int = 64,
    ) -> None:
        self.kb = kb
        self.ontology = ontology
        self.askable_predicates = askable_predicates
        self.backward = BackwardChainer(kb, ontology=ontology, max_depth=max_depth)
        self.forward = ForwardChainer(kb, ontology=ontology)

    def ask(
        self,
        goal: PredicateAtom,
        facts: Sequence[Fact] = (),
        mode: Literal["backward", "forward"] = "backward",
    ) -> InferenceResult:
        """Query `goal` under optional scenario `facts` using backward or forward chaining."""
        if mode == "forward":
            return self.forward.query(goal, extra_facts=facts)
        return self.backward.solve(goal, extra_facts=facts)

    def why_not(self, goal: PredicateAtom, facts: Sequence[Fact] = ()) -> WhyNotReport:
        """Explain why `goal` failed or was defeated."""
        return explain_why_not(self.kb, goal, extra_facts=facts, ontology=self.ontology)

    def abduce(
        self,
        goal: PredicateAtom,
        facts: Sequence[Fact] = (),
        max_solutions: int = 10,
    ) -> list[AbductiveSolution]:
        """Find minimal sets of missing askable facts needed to prove `goal`."""
        return abduce_missing_facts(
            self.kb,
            goal,
            extra_facts=facts,
            ontology=self.ontology,
            askable_predicates=self.askable_predicates,
            max_solutions=max_solutions,
        )

    def counterfactual(
        self,
        goal: PredicateAtom,
        facts: Sequence[Fact],
        max_changes: int = 2,
    ) -> CounterfactualResult | None:
        """Find minimal edit to `facts` that flips the verdict for `goal`."""
        return find_minimal_counterfactual(
            self.kb,
            goal,
            facts,
            ontology=self.ontology,
            max_changes=max_changes,
        )

    def solve_requirement(
        self,
        goal: PredicateAtom,
        target_predicate: str,
        facts: Sequence[Fact] = (),
        domain: tuple[float, float] = (0.0, 100.0),
    ) -> RequirementResult:
        """Solve numeric requirement (min/max feasible value) for `target_predicate`."""
        return solve_numeric_requirement(
            self.kb,
            goal,
            target_predicate,
            user_facts=facts,
            ontology=self.ontology,
            domain=domain,
        )

    def check_consistency(self) -> ConsistencyReport:
        """Run full KB consistency audit (contradictions, overlaps, cycles, unreachable)."""
        return check_consistency(self.kb)


__all__ = [
    "AbductiveSolution",
    "BackwardChainer",
    "ConsistencyIssue",
    "ConsistencyReport",
    "CounterfactualResult",
    "DefeatRecord",
    "Derivation",
    "DerivedFactRecord",
    "Engine",
    "FactChange",
    "ForwardChainer",
    "ForwardState",
    "InferenceResult",
    "ProofNode",
    "RTAtom",
    "RTCompound",
    "RTNum",
    "RTPredicateAtom",
    "RTStr",
    "RTTerm",
    "RTVar",
    "RequirementResult",
    "RuleFailureReason",
    "Subst",
    "TableCache",
    "WhyNotReport",
    "abduce_missing_facts",
    "apply_subst",
    "apply_subst_atom",
    "check_consistency",
    "explain_why_not",
    "find_minimal_counterfactual",
    "format_rt_atom",
    "format_rt_term",
    "occurs_in",
    "rename_rule",
    "render_proof_text",
    "resolve_defeasible",
    "solve_numeric_requirement",
    "to_kb_atom",
    "to_kb_term",
    "to_rt_atom",
    "to_rt_term",
    "unify",
    "unify_atoms",
    "walk",
]
