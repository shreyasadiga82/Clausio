"""Question answering, What-If simulator, Explanation, Requirement Solver, and Consistency endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from clausio.answer import AnswerCard, compose_answer
from clausio.answer.llm_adapter import rephrase_answer_card
from clausio.api.deps import require_admin, require_user
from clausio.api.schemas import (
    AskRequest,
    AskResponse,
    ExplainRequest,
    ExplainResponse,
    RequirementRequest,
    RuleWhyNotRequest,
    RuleWhyNotResponse,
    RuleWhyNotSibling,
    WhatIfRequest,
    WhatIfResponse,
)
from clausio.api.state import AppState, scenario_inputs_to_facts
from clausio.api.storage import UserRecord
from clausio.infer import ConsistencyReport, RequirementResult
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb import Atom, Fact, PredicateAtom, Var, format_rule
from clausio.question import CompiledQuery, TrieMatch, parse_console_query

router = APIRouter(tags=["qa"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


@router.post("/ask", response_model=AskResponse)
def ask_question(
    payload: AskRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
) -> AskResponse:
    """Answer a natural language or typed querylang question with proof tree and citations."""
    state = _state(request)
    eng = state.engine()
    q_str = payload.question.strip()
    scoped_sid = f"{user.id}:{payload.session_id}"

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
        turn = state.storage.add_qa_turn(
            user_id=user.id,
            session_id=payload.session_id,
            question=q_str,
            verdict=card.verdict,
            confidence=card.confidence.score,
            answer_dict=card.model_dump(),
            query_text=q_str,
        )
        state.record_activity(
            "ask",
            f"Answered querylang: {q_str[:64]}",
            "/ask",
            actor_id=user.id,
            actor_role=user.role,
            sync=False,
        )
        return AskResponse(
            session_id=payload.session_id,
            answer_card=card,
            session_facts=merged_facts,
            query_text=q_str,
            turn_id=str(turn["id"]),
        )

    # Multi-turn natural question path
    session = state.get_session(scoped_sid)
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
    turn = state.storage.add_qa_turn(
        user_id=user.id,
        session_id=payload.session_id,
        question=q_str,
        verdict=card.verdict,
        confidence=card.confidence.score,
        answer_dict=card.model_dump(),
        query_text=d_resp.compiled.query_text,
    )
    state.record_activity(
        "ask",
        f"Answered: {q_str[:64]} ({card.verdict})",
        "/ask",
        actor_id=user.id,
        actor_role=user.role,
        sync=False,
    )
    return AskResponse(
        session_id=payload.session_id,
        answer_card=card,
        session_facts=d_resp.accumulated_facts,
        query_text=d_resp.compiled.query_text,
        turn_id=str(turn["id"]),
    )


@router.get("/history")
def list_user_history(
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
    limit: int = 100,
) -> list[dict[str, Any]]:
    """Return authenticated user's persisted question-answering history."""
    state = _state(request)
    return state.storage.list_qa_history(user.id, limit=min(250, max(1, limit)))


@router.post("/history/{turn_id}/bookmark")
def toggle_history_bookmark(
    turn_id: str,
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
) -> dict[str, Any]:
    """Toggle bookmark star on a user's own saved QA turn."""
    state = _state(request)
    res = state.storage.toggle_qa_bookmark(user.id, turn_id)
    if res is None:
        raise HTTPException(status_code=404, detail="History item not found")
    return {"id": turn_id, "bookmarked": res}


@router.post("/ask/session/{session_id}/retract")
def retract_session_fact(
    session_id: str,
    payload: dict[str, str],
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
) -> dict[str, Any]:
    """Retract a fact by predicate from an active dialogue session."""
    state = _state(request)
    pred = (payload.get("predicate") or "").strip()
    if not pred:
        raise HTTPException(status_code=422, detail="predicate is required")
    session = state.get_session(f"{user.id}:{session_id}")
    retracted = session.retract_fact(pred)
    return {
        "session_id": session_id,
        "retracted": retracted,
        "session_facts": [f.model_dump() for f in session.current_facts()],
    }


@router.post("/whatif", response_model=WhatIfResponse)
def run_whatif(
    payload: WhatIfRequest,
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> WhatIfResponse:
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
def explain_goal(
    payload: ExplainRequest,
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> ExplainResponse:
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


@router.post("/explain/rule", response_model=RuleWhyNotResponse)
def explain_specific_rule(
    payload: RuleWhyNotRequest,
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
) -> RuleWhyNotResponse:
    """Explain why a specific KB rule fired, failed a premise, or was defeated by an exception."""
    state = _state(request)
    rule = state.kb.rules.get(payload.rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail=f"Rule '{payload.rule_id}' not found")

    eng = state.engine()
    scoped_sid = f"{user.id}:{payload.session_id}"
    session_facts = state.sessions[scoped_sid].current_facts() if scoped_sid in state.sessions else []
    extra_facts = scenario_inputs_to_facts(payload.scenario_facts)
    merged = [*session_facts, *extra_facts]
    goal_pred = payload.goal_predicate or rule.head.predicate
    if not any(
        f.predicate in {"student", "ug_student", "pg_student", "final_year_student"} for f in merged
    ) and any(
        (lit_atom := getattr(lit, "atom", None)) is not None and lit_atom.predicate == "student"
        for r in state.kb.query_rules(head_predicate=goal_pred)
        for lit in r.body
    ):
        merged.append(
                Fact(
                    id="assump_explain_stu",
                    predicate="student",
                    args=[Atom(payload.subject)],
                    origin="user",
                )
            )
    if payload.expected_outcome and payload.expected_outcome != "any":
        goal = PredicateAtom(
            predicate=goal_pred,
            args=[Atom(payload.subject), Atom(payload.expected_outcome)],
        )
    else:
        tail_args: list[Any] = [Var(f"X{i}" if i > 0 else "X") for i in range(max(0, len(rule.head.args) - 1))]
        goal = PredicateAtom(predicate=goal_pred, args=[Atom(payload.subject), *tail_args] if rule.head.args else [])

    ask_res = eng.ask(goal, facts=merged)
    wn_res = eng.why_not(goal, facts=merged)

    def _collect_fired_ids(nodes: list[Any]) -> set[str]:
        ids: set[str] = set()
        for n in nodes:
            if n.rule_id and n.status == "proved":
                ids.add(n.rule_id)
            ids.update(_collect_fired_ids(n.children))
        return ids

    fired_ids = _collect_fired_ids(ask_res.proofs)
    defeat_map = {d.defeated_rule_id: d for d in ask_res.defeated}
    wn_map = {r.rule_id: r for r in wn_res.reasons}

    def _status_for(rid: str) -> tuple[Any, str | None, str | None, str]:
        if rid in defeat_map:
            dr = defeat_map[rid]
            return "defeated", None, dr.defeated_by_rule_id, dr.reason
        if rid in fired_ids:
            return "fired", None, None, f"Rule {rid} fired and contributed to the proved derivation."
        if rid in wn_map:
            wr = wn_map[rid]
            return (
                wr.status if wr.status in {"defeated", "failed_premise"} else "other",
                wr.failing_premise,
                wr.defeated_by,
                wr.explanation,
            )
        r_obj = state.kb.rules[rid]
        if r_obj.head.predicate != goal_pred:
            return "other", None, None, f"Concludes '{r_obj.head.predicate}', not '{goal_pred}'."
        return (
            "failed_premise",
            None,
            None,
            f"Rule {rid} did not unify with goal outcome '{goal}' or lacked matching facts.",
        )

    st_main, fp_main, db_main, exp_main = _status_for(rule.id)
    siblings: list[RuleWhyNotSibling] = []
    for sr in sorted(
        state.kb.query_rules(head_predicate=goal_pred),
        key=lambda x: (-x.priority, x.source.clause_id, x.id),
    ):
        st_s, fp_s, db_s, exp_s = _status_for(sr.id)
        siblings.append(
            RuleWhyNotSibling(
                rule_id=sr.id,
                clause_id=sr.source.clause_id or "N/A",
                doc_id=sr.source.doc_id or "doc",
                priority=sr.priority,
                status=st_s,
                failing_premise=fp_s,
                defeated_by=db_s,
                explanation=exp_s,
                dsl_text=format_rule(sr),
            )
        )

    return RuleWhyNotResponse(
        rule_id=rule.id,
        goal_predicate=goal_pred,
        clause_id=rule.source.clause_id or "N/A",
        doc_id=rule.source.doc_id or "doc",
        status=st_main,
        failing_premise=fp_main,
        defeated_by=db_main,
        explanation=exp_main,
        dsl_text=format_rule(rule),
        siblings=siblings,
    )


@router.post("/requirement", response_model=RequirementResult)
def solve_requirement(
    payload: RequirementRequest,
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> RequirementResult:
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
def get_consistency(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> ConsistencyReport:
    """Audit Knowledge Base for contradictions, overlapping thresholds, cycles, and unreachable rules."""
    state = _state(request)
    return state.engine().check_consistency()
