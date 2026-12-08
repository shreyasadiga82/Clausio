"""Deterministic AnswerCard composition, proof citations, KB inspection, and abstention."""

from __future__ import annotations

import re
from typing import Any, Literal

from pydantic import BaseModel, Field

from clausio.answer.confidence import ConfidenceScore, compute_confidence
from clausio.answer.templates import (
    format_solution_value,
    proof_to_steps,
    render_one_line_answer,
)
from clausio.infer import Engine, InferenceResult, ProofNode
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb.dsl import format_atom, format_literal
from clausio.kb.schema import (
    Atom,
    AtomTerm,
    BetweenLiteral,
    CompareLiteral,
    Fact,
    NumTerm,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    StrTerm,
    Var,
)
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


def _dedup_citations(cits: list[Provenance]) -> list[Provenance]:
    seen: set[tuple[str, int, str]] = set()
    out: list[Provenance] = []
    for c in cits:
        if not c.clause_id:
            continue
        key = (c.doc_id, c.page, c.clause_id)
        if key not in seen:
            seen.add(key)
            out.append(c)
    return out


def _concept_predicates(compiled: CompiledQuery, engine: Engine) -> list[str]:
    preds: list[str] = []
    for m in compiled.matched_concepts:
        for cid in m.concept_ids:
            if cid.startswith("entity:"):
                continue
            p = (
                engine.ontology.concepts[cid].predicate or cid
                if engine.ontology and cid in engine.ontology.concepts
                else cid
            )
            if p not in preds:
                preds.append(p)
    if compiled.goal and compiled.goal.predicate not in preds:
        preds.insert(0, compiled.goal.predicate)
    return preds


def _describe_rule(rule: Rule) -> str:
    head_s = format_atom(rule.head)
    conds = [format_literal(lit) for lit in rule.body]
    if conds:
        return (
            f"Rule {rule.id} (Cl. {rule.source.clause_id}): IF {' AND '.join(conds)} THEN {head_s}"
        )
    return f"Rule {rule.id} (Cl. {rule.source.clause_id}): {head_s}"


def _extract_numeric_highlights(rule: Rule) -> list[float]:
    nums: list[float] = []
    for arg in rule.head.args:
        if isinstance(arg, NumTerm):
            nums.append(arg.value)
    for lit in rule.body:
        if isinstance(lit, CompareLiteral) and isinstance(lit.right, NumTerm):
            nums.append(lit.right.value)
        elif isinstance(lit, BetweenLiteral):
            if isinstance(lit.low, NumTerm):
                nums.append(lit.low.value)
            if isinstance(lit.high, NumTerm):
                nums.append(lit.high.value)
    return nums


def _has_polar_tail(question_text: str) -> bool:
    """Return True if the question or its final clause asks a yes/no polar question."""
    q = question_text.strip().lower()
    if q.startswith(
        ("is ", "are ", "am ", "can ", "could ", "may ", "do ", "does ", "will ", "did ")
    ):
        return True
    parts = [p.strip() for p in re.split(r"[.?—]\s*", q) if p.strip()]
    if parts:
        last = parts[-1]
        if last.startswith(
            ("is ", "are ", "am ", "can ", "could ", "may ", "do ", "does ", "will ", "did ")
        ):
            return True
    return False


def _inspect_kb_policy(
    compiled: CompiledQuery,
    engine: Engine,
    *,
    allow_abstention: bool,
) -> AnswerCard | None:
    """Domain-agnostic KB inspection for general policy lookup, definition, comparison, and aggregation."""
    preds = _concept_predicates(compiled, engine)
    if not preds:
        return None
    primary_pred = preds[0]
    q_lower = compiled.normalized_question

    # 1. Definition lookup via `defined_term` facts
    if compiled.intent == "definition":
        def_facts = engine.kb.query_facts(predicate="defined_term")
        for m in compiled.matched_concepts:
            surf_snake = m.surface.replace(" ", "_")
            for df in def_facts:
                if (
                    df.args
                    and isinstance(df.args[0], AtomTerm)
                    and (df.args[0].value == surf_snake or df.args[0].value in m.concept_ids)
                ):
                    defn_text = (
                        df.args[1].value
                        if len(df.args) > 1 and isinstance(df.args[1], StrTerm)
                        else str(df.args)
                    )
                    pnode = ProofNode(
                        goal=format_atom(PredicateAtom(predicate=df.predicate, args=df.args)),
                        status="fact",
                        source=df.source,
                    )
                    conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
                    return AnswerCard(
                        verdict="value",
                        one_line_answer=render_one_line_answer("definition", "value", defn_text),
                        step_by_step_reasoning=[
                            f"Defined term ({df.source.clause_id}): {defn_text}"
                        ],
                        citations=_dedup_citations([df.source]),
                        confidence=conf,
                        understood_summary=compiled.understood_summary,
                        proof_trees=[pnode],
                    )

    # 1.5 Universal arbitrary-document grounded KB inspection (runs BEFORE generic count aggregation!)
    if (
        compiled.goal is not None
        and compiled.goal.predicate
        in {
            "document_property",
            "numeric_limit",
            "table_fact",
            "prohibited_action",
            "mandatory_rule",
            "clause_statement",
        }
        and compiled.goal.args
        and isinstance(compiled.goal.args[0], AtomTerm)
    ):
        g_pred = compiled.goal.predicate
        key0 = compiled.goal.args[0]
        cands = [
            f for f in engine.kb.query_facts(predicate=g_pred, arg0=key0) if f.source.clause_id
        ]
        if (
            g_pred == "table_fact"
            and len(compiled.goal.args) >= 2
            and isinstance(compiled.goal.args[1], AtomTerm)
        ):
            key1 = compiled.goal.args[1].value
            exact_rows = [
                f
                for f in cands
                if len(f.args) >= 2 and isinstance(f.args[1], AtomTerm) and f.args[1].value == key1
            ]
            if exact_rows:
                cands = exact_rows
        if cands:
            fact = cands[0]
            pnode = ProofNode(
                goal=format_atom(PredicateAtom(predicate=fact.predicate, args=fact.args)),
                status="fact",
                source=fact.source,
            )
            conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
            cits = _dedup_citations([fact.source])
            step = (
                f"Fact from {fact.source.doc_id or 'document'} "
                f"(Clause {fact.source.clause_id}, p.{fact.source.page}): {fact.source.span_text}"
            )
            is_polar_q = compiled.intent == "yes_no_eligibility" or _has_polar_tail(
                compiled.raw_question
            )
            if g_pred == "prohibited_action":
                clause_txt = (
                    fact.args[1].value
                    if len(fact.args) >= 2 and isinstance(fact.args[1], StrTerm)
                    else fact.source.span_text
                )
                asks_perm = (
                    any(
                        w in q_lower
                        for w in ("allowed", "permitted", "can i", "may i", "are ", "is ")
                    )
                    and "prohibited" not in q_lower
                    and "forbidden" not in q_lower
                )
                v_proh: Literal["yes", "no", "value"] = (
                    "no" if (is_polar_q and asks_perm) else "yes"
                )
                ans_txt = f"No — prohibited ({clause_txt})" if v_proh == "no" else clause_txt
                return AnswerCard(
                    verdict=v_proh,
                    one_line_answer=ans_txt,
                    step_by_step_reasoning=[step],
                    citations=cits,
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )
            if g_pred == "mandatory_rule":
                clause_txt = (
                    fact.args[1].value
                    if len(fact.args) >= 2 and isinstance(fact.args[1], StrTerm)
                    else fact.source.span_text
                )
                v_mand: Literal["yes", "no", "value"] = "yes" if is_polar_q else "value"
                ans_txt = f"Yes — required ({clause_txt})" if v_mand == "yes" else clause_txt
                return AnswerCard(
                    verdict=v_mand,
                    one_line_answer=ans_txt,
                    step_by_step_reasoning=[step],
                    citations=cits,
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )
            if g_pred == "numeric_limit" and len(fact.args) >= 3:
                op_val = fact.args[1].value if isinstance(fact.args[1], AtomTerm) else "=="
                num_term = fact.args[2]
                val_rendered = format_rt_term(to_rt_term(num_term))
                prefix = "Maximum " if op_val == "<=" else "Minimum " if op_val == ">=" else ""
                ans_txt = f"{prefix}{val_rendered}"
                return AnswerCard(
                    verdict="value",
                    one_line_answer=ans_txt,
                    step_by_step_reasoning=[step],
                    citations=cits,
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )
            # document_property / table_fact / clause_statement
            bound_term = fact.args[-1]
            val_rendered = (
                bound_term.value
                if isinstance(bound_term, StrTerm)
                else format_rt_term(to_rt_term(bound_term))
            )
            return AnswerCard(
                verdict="value",
                one_line_answer=val_rendered,
                step_by_step_reasoning=[step],
                citations=cits,
                confidence=conf,
                understood_summary=compiled.understood_summary,
                proof_trees=[pnode],
            )

    # 2. Aggregation over KB facts/rules (count / sum)
    if compiled.intent == "aggregation":
        # Check if summing multiple fee/numeric facts matched in question
        if any(w in q_lower for w in ("total", "sum", "combined")):
            fact_vals: list[float] = []
            fact_cits: list[Provenance] = []
            fact_steps: list[str] = []
            for p in preds:
                for f in engine.kb.query_facts(predicate=p):
                    if f.source.clause_id and f.args and isinstance(f.args[0], NumTerm):
                        fact_vals.append(f.args[0].value)
                        fact_cits.append(f.source)
                        fact_steps.append(
                            f"{p}: {format_rt_term(to_rt_term(f.args[0]))} (Cl. {f.source.clause_id})"
                        )
                if p == "offence_fine":
                    for r in engine.kb.query_rules(head_predicate=p):
                        if len(r.head.args) >= 2 and isinstance(r.head.args[1], NumTerm):
                            fact_vals.append(r.head.args[1].value)
                            fact_cits.append(r.source)
                            fact_steps.append(_describe_rule(r))
            if fact_vals:
                total_v = sum(fact_vals)
                pnode = ProofNode(
                    goal=f"sum({preds}) = {total_v:g}",
                    status="builtin",
                    source=fact_cits[0] if fact_cits else None,
                )
                conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("aggregation", "value", f"{total_v:g}"),
                    step_by_step_reasoning=fact_steps,
                    citations=_dedup_citations(fact_cits),
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )

        # Count over table rules / facts
        for p in preds:
            rules = engine.kb.query_rules(head_predicate=p)
            facts = engine.kb.query_facts(predicate=p)
            if rules:
                filtered_rules = rules
                if "passing" in q_lower:
                    filtered_rules = [
                        r
                        for r in rules
                        if len(r.head.args) >= 2
                        and isinstance(r.head.args[1], AtomTerm)
                        and r.head.args[1].value not in {"f", "dx"}
                    ]
                cnt = len(filtered_rules)
                cits = _dedup_citations([r.source for r in filtered_rules])
                pnode = ProofNode(
                    goal=f"count({p}) = {cnt}",
                    status="builtin",
                    source=cits[0] if cits else None,
                )
                conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("aggregation", "value", str(cnt)),
                    step_by_step_reasoning=[_describe_rule(r) for r in filtered_rules[:8]],
                    citations=cits,
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )
            if facts:
                cnt = len(facts)
                cits = _dedup_citations([f.source for f in facts])
                pnode = ProofNode(
                    goal=f"count({p}) = {cnt}",
                    status="builtin",
                    source=cits[0] if cits else None,
                )
                conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("aggregation", "value", str(cnt)),
                    step_by_step_reasoning=[
                        f"{f.predicate}({', '.join(format_rt_term(to_rt_term(a)) for a in f.args)})"
                        for f in facts[:8]
                    ],
                    citations=cits,
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )

    # 3. Gather candidate rules & facts matching any concept predicate (head OR body)
    matched_rules: list[Rule] = []
    matched_facts: list[Fact] = []
    seen_r: set[str] = set()
    seen_f: set[str] = set()

    for p in preds:
        for f in engine.kb.query_facts(predicate=p):
            if f.source.clause_id and f.id not in seen_f:
                seen_f.add(f.id)
                matched_facts.append(f)
        for r in engine.kb.query_rules(head_predicate=p):
            if r.source.clause_id and r.id not in seen_r:
                seen_r.add(r.id)
                matched_rules.append(r)

    # Also check rules referencing primary_pred in their body (e.g., lab_marks -> lab_passed)
    if not matched_rules and not matched_facts:
        for p in preds:
            for r in engine.kb.rules.values():
                if not r.source.clause_id or r.id in seen_r:
                    continue
                if any(isinstance(lit, PosLiteral) and lit.atom.predicate == p for lit in r.body):
                    seen_r.add(r.id)
                    matched_rules.append(r)

    if not matched_rules and not matched_facts:
        if allow_abstention:
            return None
        return None

    cits = _dedup_citations([f.source for f in matched_facts] + [r.source for r in matched_rules])
    steps: list[str] = []
    vals: list[str] = []

    for f in matched_facts[:6]:
        args_s = ", ".join(format_rt_term(to_rt_term(a)) for a in f.args)
        steps.append(f"Fact ({f.source.clause_id}): {f.predicate}({args_s})")
        vals.append(args_s)

    for r in matched_rules[:6]:
        steps.append(_describe_rule(r))
        r_nums = _extract_numeric_highlights(r)
        if r_nums:
            vals.extend(f"{v:g}" for v in r_nums)

    # Comparison arithmetic delta if two distinct amounts found
    if compiled.intent == "comparison":
        distinct_nums = sorted({float(v) for v in vals if re.fullmatch(r"-?\d+(?:\.\d+)?", v)})
        if len(distinct_nums) >= 2 and ("how much" in q_lower or "difference" in q_lower):
            diff_val = abs(distinct_nums[-1] - distinct_nums[0])
            vals.insert(0, f"{diff_val:g}")

    summary_text = "; ".join(dict.fromkeys(vals)) if vals else "; ".join(steps[:2])
    pnode = ProofNode(
        goal=f"policy_lookup({primary_pred})",
        status="proved" if matched_rules else "fact",
        rule_id=matched_rules[0].id if matched_rules else None,
        source=cits[0] if cits else None,
    )
    conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
    verdict: Literal["yes", "no", "value"] = "value"
    is_polar_q = compiled.intent == "yes_no_eligibility" or _has_polar_tail(compiled.raw_question)
    if is_polar_q and matched_facts:
        if any(
            mf.truth == "false"
            or (mf.args and isinstance(mf.args[-1], AtomTerm) and mf.args[-1].value == "no")
            for mf in matched_facts
        ):
            verdict = "no"
        elif any(
            mf.truth == "true"
            and mf.args
            and isinstance(mf.args[-1], AtomTerm)
            and mf.args[-1].value == "yes"
            for mf in matched_facts
        ):
            verdict = "yes"
    elif is_polar_q and matched_rules:
        top_r = max(matched_rules, key=lambda r: r.priority)
        if top_r.head.args and isinstance(top_r.head.args[-1], AtomTerm):
            if top_r.head.args[-1].value == "no":
                verdict = "no"
            elif top_r.head.args[-1].value == "yes":
                verdict = "yes"
    return AnswerCard(
        verdict=verdict,
        one_line_answer=render_one_line_answer(compiled.intent, verdict, summary_text),
        step_by_step_reasoning=steps,
        citations=cits,
        confidence=conf,
        abstained=False,
        understood_summary=compiled.understood_summary,
        proof_trees=[pnode],
    )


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
    facts = list(compiled.provided_facts)
    assumptions: list[str] = []

    # Add default student(me) assumption when rules for goal require student(S) and subject=="me"
    if goal is not None and not any(
        f.predicate in {"student", "ug_student", "pg_student", "final_year_student"} for f in facts
    ):
        needs_student = any(
            isinstance(lit, PosLiteral) and lit.atom.predicate == "student"
            for r in engine.kb.query_rules(head_predicate=goal.predicate)
            for lit in r.body
        )
        if needs_student:
            facts.append(
                Fact(
                    id="assump_stu",
                    predicate="student",
                    args=[Atom(compiled.subject)],
                    origin="user",
                )
            )
            assumptions.append(f"Assumed student({compiled.subject})")

    # 2. General KB inspection for definition/comparison/aggregation or scenario-free lookup/numeric/yes_no on universal facts
    has_scenario_facts = bool(compiled.provided_facts)
    is_universal_goal = bool(
        goal is not None
        and goal.predicate
        in {
            "document_property",
            "numeric_limit",
            "table_fact",
            "prohibited_action",
            "mandatory_rule",
            "clause_statement",
        }
    )
    if (
        compiled.intent in {"definition", "comparison", "aggregation"}
        or (compiled.intent in {"lookup", "numeric"} and not has_scenario_facts)
        or (is_universal_goal and not has_scenario_facts)
    ):
        inspected = _inspect_kb_policy(compiled, engine, allow_abstention=allow_abstention)
        if inspected is not None:
            return inspected

    # 3. Requirement solver path
    if compiled.mode == "requirement" and goal is not None:
        if compiled.target_predicate:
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
                    source=req_res.supporting_clauses[0],
                )
                conf = compute_confidence(compiled.matched_concepts, [fake_proof], engine.kb)
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("requirement", "value", sol_str),
                    step_by_step_reasoning=req_res.binding_constraints,
                    citations=req_res.supporting_clauses,
                    assumptions_made=assumptions,
                    confidence=conf,
                    abstained=False,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[fake_proof],
                )
        else:
            abduced_req = engine.abduce(goal, facts=facts, max_solutions=3)
            if abduced_req and abduced_req[0].sources:
                req_str = ", ".join(abduced_req[0].missing_facts)
                fake_p_req = ProofNode(
                    goal=req_str,
                    status="proved",
                    source=abduced_req[0].sources[0],
                )
                conf_req = compute_confidence(compiled.matched_concepts, [fake_p_req], engine.kb)
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("requirement", "value", req_str),
                    step_by_step_reasoning=[
                        f"Required conditions: {'; '.join(abduced_req[0].missing_facts)}"
                    ],
                    citations=abduced_req[0].sources,
                    assumptions_made=assumptions,
                    confidence=conf_req,
                    abstained=False,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[fake_p_req],
                )
        # Fallback to rule/threshold inspection for general requirement queries ("what do I need to...")
        inspected_req = _inspect_kb_policy(compiled, engine, allow_abstention=allow_abstention)
        if inspected_req is not None:
            return inspected_req

    # 4. Why-Not path
    if compiled.mode == "why_not" and goal is not None:
        wn = engine.why_not(goal, facts=facts)
        if not wn.proved and wn.reasons:
            steps = [r.explanation for r in wn.reasons]
            cits = _dedup_citations(
                [r.source for r in wn.reasons if r.source and r.source.clause_id]
            )
            if not cits:
                inspected_wn = _inspect_kb_policy(
                    compiled, engine, allow_abstention=allow_abstention
                )
                if inspected_wn is not None:
                    inspected_wn.verdict = "no"
                    return inspected_wn
                if allow_abstention:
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
                assumptions_made=assumptions,
                confidence=conf,
                abstained=False,
                understood_summary=compiled.understood_summary,
                proof_trees=[fake_p],
            )

    if goal is None:
        conf = compute_confidence([], [], engine.kb, abstained=True)
        return AnswerCard(
            verdict="abstain",
            one_line_answer="Not found in the document.",
            confidence=conf,
            abstained=True,
            understood_summary=compiled.understood_summary,
        )

    # 5. Standard / What-If / Why inference path
    # If goal uses ("yes") or similar constant and returns false/unknown, probe Outcome variable to get exact defeating rule
    inf_res: InferenceResult = engine.ask(goal, facts=facts, mode="backward")
    if (
        inf_res.answer in {"unknown", "false"}
        and len(goal.args) >= 2
        and isinstance(goal.args[-1], AtomTerm)
        and goal.args[-1].value == "yes"
    ):
        probe_goal = PredicateAtom(predicate=goal.predicate, args=[*goal.args[:-1], Var("Outcome")])
        probe_res = engine.ask(probe_goal, facts=facts, mode="backward")
        if probe_res.answer in {"true", "conflict"}:
            inf_res = probe_res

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
            assumptions_count=len(assumptions),
            defeated=inf_res.defeated,
            has_conflict=True,
        )
        return AnswerCard(
            verdict="conflict",
            one_line_answer=render_one_line_answer(compiled.intent, "conflict", sol_text),
            step_by_step_reasoning=steps,
            citations=citations,
            applicable_exceptions=exceptions,
            assumptions_made=assumptions,
            alternatives_considered=inf_res.conflicts,
            confidence=conf,
            abstained=False,
            understood_summary=compiled.understood_summary,
            proof_trees=inf_res.proofs,
        )

    if inf_res.answer in {"true", "false"}:
        sol_text = format_solution_value(inf_res.solutions)
        if inf_res.answer == "true":
            is_polar = compiled.intent == "yes_no_eligibility" or _has_polar_tail(
                compiled.raw_question
            )
            if sol_text in {"yes", "no"}:
                verdict: Literal["yes", "no", "value"] = "yes" if sol_text == "yes" else "no"
            elif sol_text.startswith("no_") or sol_text == "denied":
                verdict = "no"
            elif is_polar:
                if (
                    sol_text.split("[")[0].strip() == "0"
                    and " any " in f" {compiled.raw_question.lower()} "
                ):
                    verdict = "no"
                else:
                    verdict = "no" if sol_text.startswith("no") else "yes"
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
            assumptions_count=len(assumptions),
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

        if not citations:
            for r in engine.kb.query_rules(head_predicate=goal.predicate):
                if r.source.clause_id:
                    citations.append(r.source)
                    break
        if not citations:
            for r in engine.kb.rules.values():
                if r.source.clause_id and any(
                    isinstance(lit, PosLiteral) and lit.atom.predicate == goal.predicate
                    for lit in r.body
                ):
                    citations.append(r.source)
                    break
        if not citations:
            inspected_fb = _inspect_kb_policy(compiled, engine, allow_abstention=allow_abstention)
            if inspected_fb is not None:
                return inspected_fb
            if allow_abstention:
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
            assumptions_made=assumptions,
            confidence=conf,
            abstained=False,
            understood_summary=compiled.understood_summary,
            proof_trees=inf_res.proofs,
        )

    # 6. Unknown -> if scenario facts contradicted an applicable rule, return verdict="no" via why_not
    if has_scenario_facts:
        wn_unk = engine.why_not(goal, facts=facts)
        prov_pred_set = {f.predicate for f in facts if f.predicate != "student"}
        contra_reasons = [
            r
            for r in wn_unk.reasons
            if r.source
            and r.source.clause_id
            and (
                r.status in {"defeated", "conflict"}
                or (
                    r.failing_premise is not None
                    and (
                        any(
                            op in r.failing_premise
                            for op in ("<", ">", "==", "!=", "between", "NOT")
                        )
                        or any(p in r.failing_premise for p in prov_pred_set)
                    )
                )
            )
        ]
        if contra_reasons:
            c_cits = _dedup_citations(
                [r.source for r in contra_reasons if r.source and r.source.clause_id]
            )
            c_steps = [r.explanation for r in contra_reasons]
            fake_p = ProofNode(
                goal=wn_unk.goal,
                status="failed",
                source=c_cits[0] if c_cits else None,
            )
            conf_wn = compute_confidence(compiled.matched_concepts, [fake_p], engine.kb)
            return AnswerCard(
                verdict="no",
                one_line_answer=render_one_line_answer(compiled.intent, "no", c_steps[0]),
                step_by_step_reasoning=c_steps,
                citations=c_cits,
                assumptions_made=assumptions,
                confidence=conf_wn,
                abstained=False,
                understood_summary=compiled.understood_summary,
                proof_trees=[fake_p],
            )

    if compiled.mode == "why" and not has_scenario_facts:
        inspected_why = _inspect_kb_policy(compiled, engine, allow_abstention=allow_abstention)
        if inspected_why is not None:
            return inspected_why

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

    inspected_last = _inspect_kb_policy(compiled, engine, allow_abstention=allow_abstention)
    if inspected_last is not None:
        return inspected_last

    conf = compute_confidence(compiled.matched_concepts, [], engine.kb, abstained=True)
    return AnswerCard(
        verdict="abstain",
        one_line_answer="Not found in the document.",
        confidence=conf,
        abstained=True,
        understood_summary=compiled.understood_summary,
    )
