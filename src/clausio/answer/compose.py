"""Deterministic AnswerCard composition, proof citations, and fail-safe abstention."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from clausio.answer.confidence import ConfidenceScore, compute_confidence
from clausio.answer.templates import (
    format_solution_value,
    proof_to_steps,
    render_one_line_answer,
)
from clausio.infer import Engine, InferenceResult, ProofNode
from clausio.kb.schema import Provenance
from clausio.question.slots import CompiledQuery


class AnswerCard(BaseModel):
    """Structured explainable answer returned to CLI, API, and UI."""

    verdict: Literal["yes", "no", "value", "conflict", "need_info", "abstain"]
    one_line_answer: str
    step_by_step_reasoning: list[str] = Field(default_factory=list)
    citations: list[Provenance] = Field(default_factory=list)
    applicable_exceptions: list[str] = Field(default_factory=list)
    assumptions_made: list[str] = Field(default_factory=list)
    alternatives_considered: list[str] = Field(default_factory=list)
    confidence: ConfidenceScore
    abstained: bool = False
    missing_facts_prompt: str | None = None
    understood_summary: dict[str, Any] = Field(default_factory=dict)
    proof_trees: list[ProofNode] = Field(default_factory=list)
    llm_rephrased: str | None = None
    llm_label: str = "LLM-rephrased (not part of reasoning)"


def _collect_citations(proofs: list[ProofNode]) -> list[Provenance]:
    seen: set[tuple[str, int, str]] = set()
    citations: list[Provenance] = []
    for p in proofs:
        for src in p.collect_sources():
            key = (src.doc_id, src.page, src.clause_id)
            if key not in seen:
                seen.add(key)
                citations.append(src)
    return citations


def compose_answer(
    compiled: CompiledQuery,
    engine: Engine,
    *,
    abstention_threshold: float = 0.45,
    allow_abstention: bool = True,
) -> AnswerCard:
    """Execute reasoning for a CompiledQuery and compose a deterministic AnswerCard."""
    # 1. Fail safe when no concept or goal mapped
    if (compiled.goal is None or not compiled.matched_concepts) and allow_abstention:
        conf = compute_confidence([], [], engine.kb, abstained=True)
        return AnswerCard(
            verdict="abstain",
            one_line_answer="Not found in the document.",
            confidence=conf,
            abstained=True,
            understood_summary=compiled.understood_summary,
        )

    goal = compiled.goal
    facts = compiled.provided_facts

    # 2. Requirement solver path
    if compiled.mode == "requirement" and goal is not None and compiled.target_predicate:
        req_res = engine.solve_requirement(
            goal=goal,
            target_predicate=compiled.target_predicate,
            facts=facts,
        )
        if (
            req_res.feasible
            and req_res.min_value is not None
            and req_res.supporting_clauses
            and req_res.binding_constraints
        ):
            sol_str = f"{compiled.target_predicate} >= {req_res.min_value:g}" + (
                f" (and <= {req_res.max_value:g})" if req_res.max_value is not None else ""
            )
            fake_proof = ProofNode(
                goal=sol_str,
                status="proved",
                source=req_res.supporting_clauses[0] if req_res.supporting_clauses else None,
            )
            conf = compute_confidence(compiled.matched_concepts, [fake_proof], engine.kb)
            return AnswerCard(
                verdict="value",
                one_line_answer=render_one_line_answer("requirement", "value", sol_str),
                step_by_step_reasoning=req_res.binding_constraints,
                citations=req_res.supporting_clauses,
                confidence=conf,
                abstained=False,
                understood_summary=compiled.understood_summary,
                proof_trees=[fake_proof],
            )

    # 3. Why-Not path
    if compiled.mode == "why_not" and goal is not None:
        wn = engine.why_not(goal, facts=facts)
        if not wn.proved and wn.reasons:
            steps = [r.explanation for r in wn.reasons]
            cits = [r.source for r in wn.reasons if r.source and r.source.clause_id]
            if not cits and allow_abstention:
                conf_empty = compute_confidence(
                    compiled.matched_concepts, [], engine.kb, abstained=True
                )
                return AnswerCard(
                    verdict="abstain",
                    one_line_answer="Not found in the document.",
                    confidence=conf_empty,
                    abstained=True,
                    understood_summary=compiled.understood_summary,
                )
            fake_p = ProofNode(
                goal=wn.goal,
                status="failed",
                source=cits[0] if cits else None,
            )
            conf = compute_confidence(compiled.matched_concepts, [fake_p], engine.kb)
            return AnswerCard(
                verdict="no",
                one_line_answer=render_one_line_answer("why_not", "no", steps[0]),
                step_by_step_reasoning=steps,
                citations=cits,
                confidence=conf,
                abstained=False,
                understood_summary=compiled.understood_summary,
                proof_trees=[fake_p],
            )

    # 4. Standard / What-If / Why inference path
    if goal is None:
        conf = compute_confidence([], [], engine.kb, abstained=True)
        return AnswerCard(
            verdict="abstain",
            one_line_answer="Not found in the document.",
            confidence=conf,
            abstained=True,
            understood_summary=compiled.understood_summary,
        )

    inf_res: InferenceResult = engine.ask(goal, facts=facts, mode="backward")
    citations = _collect_citations(inf_res.proofs)
    steps = proof_to_steps(inf_res.proofs)
    exceptions = [
        f"{d.defeated_by_rule_id} defeated {d.defeated_rule_id} ({d.reason})"
        for d in inf_res.defeated
    ]

    if inf_res.answer == "conflict":
        sol_text = format_solution_value(inf_res.solutions) or "; ".join(inf_res.conflicts)
        conf = compute_confidence(
            compiled.matched_concepts,
            inf_res.proofs,
            engine.kb,
            defeated=inf_res.defeated,
            has_conflict=True,
        )
        return AnswerCard(
            verdict="conflict",
            one_line_answer=render_one_line_answer(compiled.intent, "conflict", sol_text),
            step_by_step_reasoning=steps,
            citations=citations,
            applicable_exceptions=exceptions,
            alternatives_considered=inf_res.conflicts,
            confidence=conf,
            abstained=False,
            understood_summary=compiled.understood_summary,
            proof_trees=inf_res.proofs,
        )

    if inf_res.answer in {"true", "false"}:
        sol_text = format_solution_value(inf_res.solutions)
        if inf_res.answer == "true":
            if sol_text in {"yes", "no"}:
                verdict: Literal["yes", "no", "value"] = "yes" if sol_text == "yes" else "no"
            elif compiled.intent == "yes_no_eligibility" and not sol_text:
                verdict = "yes"
            elif sol_text:
                verdict = "value"
            else:
                verdict = "yes"
        else:
            verdict = "no"

        conf = compute_confidence(
            compiled.matched_concepts,
            inf_res.proofs,
            engine.kb,
            defeated=inf_res.defeated,
        )
        if allow_abstention and conf.score < abstention_threshold:
            return AnswerCard(
                verdict="abstain",
                one_line_answer="Not found in the document.",
                confidence=conf,
                abstained=True,
                understood_summary=compiled.understood_summary,
            )

        # Require KB citations for non-abstained answers (do not echo pure user facts without KB grounding)
        if not citations:
            for r in engine.kb.query_rules(head_predicate=goal.predicate):
                if r.source.clause_id:
                    citations.append(r.source)
                    break
        if not citations:
            for r in engine.kb.rules.values():
                if r.source.clause_id and any(
                    hasattr(lit, "atom") and lit.atom.predicate == goal.predicate for lit in r.body
                ):
                    citations.append(r.source)
                    break
        if not citations and allow_abstention:
            conf_no_cit = compute_confidence(
                compiled.matched_concepts, [], engine.kb, abstained=True
            )
            return AnswerCard(
                verdict="abstain",
                one_line_answer="Not found in the document.",
                confidence=conf_no_cit,
                abstained=True,
                understood_summary=compiled.understood_summary,
            )

        return AnswerCard(
            verdict=verdict,
            one_line_answer=render_one_line_answer(compiled.intent, verdict, sol_text),
            step_by_step_reasoning=steps,
            citations=citations,
            applicable_exceptions=exceptions,
            confidence=conf,
            abstained=False,
            understood_summary=compiled.understood_summary,
            proof_trees=inf_res.proofs,
        )

    # 5. Unknown -> try abduction to see if required askable facts are missing
    abduced = engine.abduce(goal, facts=facts, max_solutions=3)
    if abduced and allow_abstention:
        missing_list = abduced[0].missing_facts
        missing_prompt = "I need the following information: " + ", ".join(missing_list)
        conf = compute_confidence(
            compiled.matched_concepts,
            [],
            engine.kb,
            assumptions_count=len(missing_list),
        )
        return AnswerCard(
            verdict="need_info",
            one_line_answer=render_one_line_answer(
                compiled.intent, "need_info", "", missing_prompt=missing_prompt
            ),
            step_by_step_reasoning=[
                f"To prove {goal.predicate}, supply: {', '.join(missing_list)}"
            ],
            citations=abduced[0].sources,
            assumptions_made=missing_list,
            alternatives_considered=[", ".join(a.missing_facts) for a in abduced[1:]],
            confidence=conf,
            abstained=True,
            missing_facts_prompt=missing_prompt,
            understood_summary=compiled.understood_summary,
        )

    # 6. No match at all -> abstain cleanly
    conf = compute_confidence(compiled.matched_concepts, [], engine.kb, abstained=True)
    return AnswerCard(
        verdict="abstain",
        one_line_answer="Not found in the document.",
        confidence=conf,
        abstained=True,
        understood_summary=compiled.understood_summary,
    )
