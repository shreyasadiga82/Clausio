"""Question answering, What-If simulator, Explanation, Requirement Solver, and Consistency endpoints."""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Request

from clausio.answer import AnswerCard, compose_answer
from clausio.answer.llm_adapter import rephrase_answer_card
from clausio.api.schemas import (
    AskRequest,
    AskResponse,
    ExplainRequest,
    ExplainResponse,
    RequirementRequest,
    WhatIfRequest,
    WhatIfResponse,
)
from clausio.api.state import AppState, scenario_inputs_to_facts
from clausio.infer import ConsistencyReport, RequirementResult
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb import Atom, PredicateAtom, Var
from clausio.question import CompiledQuery, TrieMatch, parse_console_query

router = APIRouter(tags=["qa"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


@router.post("/ask", response_model=AskResponse)
def ask_question(payload: AskRequest, request: Request) -> AskResponse:
    """Answer a natural language or typed querylang question with proof tree and citations."""
    state = _state(request)
    eng = state.engine()
    q_str = payload.question.strip()

    # Power-user typed querylang path (e.g. "?- exam_eligible(me, X) WITH ...")
    if q_str.startswith(("?-", "WHY ", "WHY_NOT ", "WHAT_IF ", "ABDUCE ", "REQUIRE(")):
        try:
            pq = parse_console_query(q_str)
        except ValueError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        merged_facts = [*pq.facts, *payload.extra_facts]
        compiled = CompiledQuery(
            raw_question=q_str,
            normalized_question=q_str.lower(),
            intent=pq.mode if pq.mode != "ask" else "lookup",
            mode=pq.mode,
            goal=pq.goal,
            target_predicate=pq.target_predicate,
            provided_facts=merged_facts,
            matched_concepts=[
                TrieMatch(
                    surface=pq.goal.predicate,
                    concept_ids=[pq.goal.predicate],
                    start_token=0,
                    end_token=1,
                )
            ],
            query_text=q_str,
            understood_summary={"intent": pq.mode, "compiled_query": q_str, "querylang": True},
        )
        card = compose_answer(
            compiled,
            eng,
            abstention_threshold=state.settings.abstention_threshold,
        )
        if state.settings.llm.enabled:
            card.llm_rephrased = rephrase_answer_card(card, state.settings.llm)
        state.record_activity("ask", f"Answered querylang: {q_str[:64]}", "/ask")
        return AskResponse(
            session_id=payload.session_id,
            answer_card=card,
            session_facts=merged_facts,
            query_text=q_str,
        )

    # Multi-turn natural question path
    session = state.get_session(payload.session_id)
    for f in payload.extra_facts:
        session.add_fact(f)
    d_resp = session.process_turn(q_str)

    if d_resp.needs_clarification:
        from clausio.answer.confidence import compute_confidence

        clar_card = AnswerCard(
            verdict="need_info",
            one_line_answer=d_resp.clarification_question or "Please clarify your question.",
            confidence=compute_confidence([], [], state.kb, abstained=True),
            abstained=True,
            missing_facts_prompt=d_resp.clarification_question,
            alternatives_considered=d_resp.clarification_options,
            understood_summary=d_resp.understood_summary,
        )
        return AskResponse(
            session_id=payload.session_id,
            answer_card=clar_card,
            needs_clarification=True,
            clarification_question=d_resp.clarification_question,
            clarification_options=d_resp.clarification_options,
            session_facts=d_resp.accumulated_facts,
            query_text=d_resp.compiled.query_text,
        )

    card = compose_answer(
        d_resp.compiled,
        eng,
        abstention_threshold=state.settings.abstention_threshold,
    )
    if state.settings.llm.enabled:
        card.llm_rephrased = rephrase_answer_card(card, state.settings.llm)
    state.record_activity("ask", f"Answered: {q_str[:64]} ({card.verdict})", "/ask")
    return AskResponse(
        session_id=payload.session_id,
        answer_card=card,
        session_facts=d_resp.accumulated_facts,
        query_text=d_resp.compiled.query_text,
    )


@router.post("/ask/session/{session_id}/retract")
def retract_session_fact(
    session_id: str,
    payload: dict[str, str],
    request: Request,
) -> dict[str, Any]:
    """Retract a fact by predicate from an active dialogue session."""
    state = _state(request)
    pred = (payload.get("predicate") or "").strip()
    if not pred:
        raise HTTPException(status_code=422, detail="predicate is required")
    session = state.get_session(session_id)
    retracted = session.retract_fact(pred)
    return {
        "session_id": session_id,
        "retracted": retracted,
        "session_facts": [f.model_dump() for f in session.current_facts()],
    }


@router.post("/whatif", response_model=WhatIfResponse)
def run_whatif(payload: WhatIfRequest, request: Request) -> WhatIfResponse:
    """Evaluate scenario facts and optionally compute minimal counterfactual flip."""
    state = _state(request)
    eng = state.engine()
    facts = scenario_inputs_to_facts(payload.scenario_facts)
    goal = PredicateAtom(
        predicate=payload.goal_predicate,
        args=[Atom(payload.subject), Var("Outcome")],
    )
    res = eng.ask(goal, facts=facts, mode="backward")
    cf = None
    if payload.compute_counterfactual and facts:
        target_goal = PredicateAtom(
            predicate=payload.goal_predicate,
            args=[Atom(payload.subject), Atom(payload.target_outcome)],
        )
        cf = eng.counterfactual(target_goal, facts=facts)

    sols_fmt: list[dict[str, Any]] = [
        {k: format_rt_term(to_rt_term(v)) for k, v in s.items()} for s in res.solutions
    ]
    return WhatIfResponse(
        answer=res.answer,
        solutions=sols_fmt,
        proofs=res.proofs,
        defeated=[f"{d.defeated_by_rule_id} defeated {d.defeated_rule_id}" for d in res.defeated],
        conflicts=res.conflicts,
        counterfactual=cf,
    )


@router.post("/explain", response_model=ExplainResponse)
def explain_goal(payload: ExplainRequest, request: Request) -> ExplainResponse:
    """Explain why, why-not, or abduce missing facts for a goal."""
    state = _state(request)
    eng = state.engine()
    facts = scenario_inputs_to_facts(payload.scenario_facts)
    goal = PredicateAtom(
        predicate=payload.goal_predicate,
        args=[Atom(payload.subject), Atom(payload.expected_outcome)],
    )
    if payload.mode == "why":
        res = eng.ask(goal, facts=facts)
        return ExplainResponse(mode="why", proofs=res.proofs)
    if payload.mode == "abduce":
        sols = eng.abduce(goal, facts=facts)
        return ExplainResponse(mode="abduce", abduction=sols)
    wn = eng.why_not(goal, facts=facts)
    return ExplainResponse(mode="why_not", why_not=wn)


@router.post("/requirement", response_model=RequirementResult)
def solve_requirement(payload: RequirementRequest, request: Request) -> RequirementResult:
    """Compute minimum/maximum numeric requirement for `target_predicate` to achieve goal."""
    state = _state(request)
    eng = state.engine()
    facts = scenario_inputs_to_facts(payload.scenario_facts)
    goal = PredicateAtom(
        predicate=payload.goal_predicate,
        args=[Atom(payload.subject), Atom(payload.expected_outcome)],
    )
    return eng.solve_requirement(
        goal=goal,
        target_predicate=payload.target_predicate,
        facts=facts,
        domain=(payload.domain_min, payload.domain_max),
    )


@router.get("/consistency", response_model=ConsistencyReport)
def get_consistency(request: Request) -> ConsistencyReport:
    """Audit Knowledge Base for contradictions, overlapping thresholds, cycles, and unreachable rules."""
    state = _state(request)
    return state.engine().check_consistency()
