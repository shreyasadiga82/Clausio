"""Deterministic per-intent answer text templates and proof step formatting."""

from __future__ import annotations

from clausio.infer.proof import ProofNode
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb.schema import Term


def format_solution_value(solutions: list[dict[str, Term]]) -> str:
    """Render bound query solution terms into a concise human-readable value string."""
    if not solutions:
        return ""
    rendered_items: list[str] = []
    for sol in solutions[:5]:
        if not sol:
            continue
        vals = [format_rt_term(to_rt_term(v)) for v in sol.values()]
        rendered_items.append(", ".join(vals))
    # Deduplicate preserving order
    unique = list(dict.fromkeys(rendered_items))
    return "; ".join(unique)


def proof_to_steps(proofs: list[ProofNode]) -> list[str]:
    """Flatten ProofNode trees into numbered deterministic reasoning steps."""
    steps: list[str] = []
    seen: set[str] = set()

    def _walk(node: ProofNode) -> None:
        for child in node.children:
            _walk(child)
        src = (
            f" (Source: {node.source.doc_id or 'doc'} Clause {node.source.clause_id}, p.{node.source.page})"
            if node.source and node.source.clause_id
            else ""
        )
        rule_tag = f" via rule {node.rule_id}" if node.rule_id else ""
        if node.status == "fact":
            step = f"Fact: {node.goal}{src}"
        elif node.status == "builtin":
            step = f"Check: {node.goal}"
        elif node.status == "naf":
            step = f"Verified absence: {node.goal}"
        else:
            step = f"Concluded: {node.goal}{rule_tag}{src}"
        if step not in seen:
            seen.add(step)
            steps.append(step)

    for p in proofs:
        _walk(p)
    return steps


def render_one_line_answer(
    intent: str,
    verdict: str,
    solution_text: str,
    missing_prompt: str | None = None,
) -> str:
    """Format a deterministic one-line answer per intent and verdict."""
    if verdict == "abstain":
        return "Not found in the document."
    if verdict == "need_info":
        return missing_prompt or "Additional information is needed to answer this question."
    if verdict == "conflict":
        return f"Conflicting clauses apply ({solution_text}); see contradictions and proof details."

    if intent == "yes_no_eligibility":
        if verdict == "yes":
            return "Yes, the eligibility conditions are satisfied."
        if verdict == "no":
            return "No, the eligibility conditions are not satisfied."
    if intent in {"what_if", "what_happens_if"}:
        if solution_text:
            return f"Under this scenario, the outcome is: {solution_text}."
        return f"Under this scenario, the outcome is {verdict}."
    if intent == "why":
        return f"Derived because: {solution_text or verdict}."
    if intent == "why_not":
        return f"Not satisfied: {solution_text or 'conditions not met'}."
    if intent == "requirement":
        return f"Required condition: {solution_text}."
    if intent == "comparison":
        return f"Comparison result: {solution_text or verdict}."
    if intent == "aggregation":
        return f"Computed result: {solution_text or verdict}."
    if intent == "definition":
        return f"Definition: {solution_text or verdict}."
    if intent == "list_all":
        return f"Matching entries: {solution_text or verdict}."

    # Default lookup / numeric
    if solution_text:
        return solution_text
    if verdict in {"yes", "no"}:
        return "Yes." if verdict == "yes" else "No."
    return verdict
