"""Knowledge Base, Rule Studio, Extraction Report, and Review Queue endpoints."""

from __future__ import annotations

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Request

from clausio.answer import AnswerCard, compose_answer
from clausio.api.deps import require_admin, require_user
from clausio.api.schemas import (
    KBViewResponse,
    ReviewActionRequest,
    ReviewActionResponse,
    RulesListResponse,
    RulesUpdateRequest,
    RulesUpdateResponse,
    RuleTestRequest,
    RuleTestResponse,
    TeachRuleRequest,
    TeachRuleResponse,
)
from clausio.api.state import AppState
from clausio.api.storage import UserRecord
from clausio.extract import ExtractedItem, ExtractionReport
from clausio.infer import Engine
from clausio.infer.terms import format_rt_term, to_rt_term
from clausio.kb import (
    DSLParseError,
    Fact,
    KBStore,
    format_rules,
    parse_program,
    parse_rules,
    validate_kb,
)
from clausio.question import ConceptTrie, compile_question, parse_console_query

router = APIRouter(tags=["kb"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


@router.get("/kb/askable")
def get_askable_concepts(
    request: Request,
    _user: Annotated[UserRecord, Depends(require_user)],
) -> dict[str, Any]:
    """Return user-safe workspace summary and askable/active concepts without exposing raw rule internals."""
    state = _state(request)
    active_preds = {r.head.predicate for r in state.kb.rules.values()} | {
        f.predicate for f in state.kb.facts.values()
    }
    goal_preds = sorted({r.head.predicate for r in state.kb.rules.values()})
    concepts_out = [
        {
            "id": c.id,
            "label": c.label,
            "askable": c.askable,
            "value_type": c.value_type,
            "unit": c.unit,
            "predicate": c.predicate or c.id,
            "synonyms": list(c.synonyms),
            "active": c.id in active_preds,
        }
        for c in state.kb.concepts.values()
        if c.askable or c.id in active_preds
    ]
    return {
        "version": state.kb.version,
        "documents_count": len(state.documents),
        "rules_count": len(state.kb.rules),
        "facts_count": len(state.kb.facts),
        "sync_revision": state.sync.revision,
        "active_goal_predicates": goal_preds,
        "askable_concepts": concepts_out,
    }


@router.get("/kb", response_model=KBViewResponse)
def get_kb(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> KBViewResponse:
    """Return full Knowledge Base contents (facts, rules, concepts, change history)."""
    state = _state(request)
    return KBViewResponse(
        version=state.kb.version,
        doc_ids=sorted(state.kb.doc_ids),
        facts=list(state.kb.facts.values()),
        rules=list(state.kb.rules.values()),
        concepts=list(state.kb.concepts.values()),
        history=list(state.kb.history[-100:]),
    )


@router.get("/rules", response_model=RulesListResponse)
def get_rules(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> RulesListResponse:
    """Return all rules and formatted Rule DSL text."""
    state = _state(request)
    rules = list(state.kb.rules.values())
    return RulesListResponse(
        version=state.kb.version,
        rules=rules,
        dsl_text=format_rules(rules),
    )


@router.put("/rules", response_model=RulesUpdateResponse)
def update_rules(
    payload: RulesUpdateRequest,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> RulesUpdateResponse:
    """Parse, validate, and apply edited Rule DSL text to the Knowledge Base."""
    state = _state(request)
    try:
        parsed_rules = parse_rules(payload.dsl_text)
    except DSLParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    prev_kb = KBStore()
    prev_kb.version = state.kb.version
    prev_kb.facts = dict(state.kb.facts)
    prev_kb.rules = dict(state.kb.rules)

    candidate_kb = KBStore()
    candidate_kb.facts = dict(state.kb.facts)
    if not payload.replace_all:
        candidate_kb.rules = dict(state.kb.rules)
    for r in parsed_rules:
        candidate_kb.rules[r.id] = r

    report = validate_kb(candidate_kb)
    if not report.valid:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Rule validation failed",
                "errors": [e.model_dump() for e in report.errors],
            },
        )

    if payload.replace_all:
        for old_id in list(state.kb.rules.keys()):
            state.kb.delete_rule(old_id, actor="rule_studio")
    for r in parsed_rules:
        if r.id in state.kb.rules:
            state.kb.update_rule(r, actor="rule_studio")
        else:
            state.kb.add_rule(r, actor="rule_studio")

    state.sessions.clear()
    diff = prev_kb.diff(state.kb)
    state.persist_kb_and_sync(
        "rule",
        f"Updated rules (KB v{state.kb.version}, {len(parsed_rules)} parsed)",
        route="/rules",
        actor_id=admin.id,
        actor_role="admin",
    )
    return RulesUpdateResponse(
        version=state.kb.version,
        rules_count=len(state.kb.rules),
        validation=report,
        diff=diff,
    )


@router.post("/rules/test", response_model=RuleTestResponse)
def test_rule_snippet(
    payload: RuleTestRequest,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> RuleTestResponse:
    """Validate and run an isolated test query against a Rule DSL snippet in Rule Studio."""
    try:
        rules, facts = parse_program(payload.dsl_text)
    except DSLParseError as exc:
        return RuleTestResponse(valid_syntax=False, error=str(exc))

    extra_facts: list[Fact] = list(facts)
    for idx, f_str in enumerate(payload.facts_dsl):
        try:
            pq = parse_console_query(f"?- {f_str.strip().rstrip('.')}.")
            extra_facts.append(
                Fact(
                    id=f"test_f_{idx}",
                    predicate=pq.goal.predicate,
                    args=pq.goal.args,
                    truth="true",
                    origin="user",
                )
            )
        except Exception as exc:
            return RuleTestResponse(valid_syntax=False, error=f"Invalid test fact '{f_str}': {exc}")

    try:
        parsed_q = parse_console_query(payload.goal_query)
    except Exception as exc:
        return RuleTestResponse(valid_syntax=False, error=f"Invalid goal query: {exc}")

    temp_kb = KBStore()
    temp_kb.load_bulk(facts=[*extra_facts, *parsed_q.facts], rules=rules)
    res = Engine(temp_kb).ask(parsed_q.goal)
    formatted_sols: list[dict[str, Any]] = [
        {k: format_rt_term(to_rt_term(v)) for k, v in sol.items()} for sol in res.solutions
    ]
    return RuleTestResponse(
        valid_syntax=True,
        answer=res.answer,
        solutions=formatted_sols,
        proofs=res.proofs,
    )


@router.post("/rules/teach", response_model=TeachRuleResponse)
def teach_rule_and_reask(
    payload: TeachRuleRequest,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> TeachRuleResponse:
    """Author a new Rule DSL rule, validate it, apply to KB, and return before/after AnswerCard diff."""
    state = _state(request)
    q_str = payload.question.strip()
    if not q_str:
        raise HTTPException(status_code=422, detail="Active question cannot be empty.")

    scoped_sid = f"{admin.id}:{payload.session_id}"
    session_facts = state.sessions[scoped_sid].current_facts() if scoped_sid in state.sessions else []

    def _eval_question() -> AnswerCard:
        eng = state.engine()
        if q_str.startswith(("?-", "WHY ", "WHY_NOT ", "WHAT_IF ", "ABDUCE ", "REQUIRE(")):
            pq = parse_console_query(q_str)
            merged_f = [*pq.facts, *session_facts]
            from clausio.question import CompiledQuery, TrieMatch

            cq = CompiledQuery(
                raw_question=q_str,
                normalized_question=q_str.lower(),
                intent=pq.mode if pq.mode != "ask" else "lookup",
                mode=pq.mode,
                goal=pq.goal,
                target_predicate=pq.target_predicate,
                provided_facts=merged_f,
                matched_concepts=[
                    TrieMatch(
                        surface=pq.goal.predicate,
                        concept_ids=[pq.goal.predicate],
                        start_token=0,
                        end_token=1,
                    )
                ],
                query_text=q_str,
            )
        else:
            trie = ConceptTrie.from_ontology_and_kb(ontology=state.ontology, kb=state.kb)
            cq = compile_question(
                q_str,
                ontology=state.ontology,
                intent_specs=state.intent_specs,
                kb=state.kb,
                trie=trie,
                use_fuzzy=state.settings.use_fuzzy,
            )
            if session_facts:
                by_pred = {f.predicate: f for f in cq.provided_facts}
                for sf in session_facts:
                    by_pred.setdefault(sf.predicate, sf)
                cq.provided_facts = list(by_pred.values())
        return compose_answer(cq, eng, abstention_threshold=state.settings.abstention_threshold)

    before_card = _eval_question()

    try:
        parsed_rules = parse_rules(payload.dsl_text)
    except DSLParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    if not parsed_rules:
        raise HTTPException(status_code=422, detail="No valid Rule DSL statements found.")

    candidate_kb = KBStore()
    candidate_kb.facts = dict(state.kb.facts)
    candidate_kb.rules = dict(state.kb.rules)
    for r in parsed_rules:
        candidate_kb.rules[r.id] = r
    validation = validate_kb(candidate_kb)
    if not validation.valid:
        raise HTTPException(
            status_code=422,
            detail={
                "message": "Rule validation failed",
                "errors": [e.model_dump() for e in validation.errors],
            },
        )

    added_ids: list[str] = []
    for r in parsed_rules:
        if r.id in state.kb.rules:
            state.kb.update_rule(r, actor="teach_clausio")
        else:
            state.kb.add_rule(r, actor="teach_clausio")
        added_ids.append(r.id)
        if r.head.predicate and r.head.predicate not in state.ontology.concepts:
            from clausio.kb.schema import Concept

            state.ontology.concepts[r.head.predicate] = Concept(
                id=r.head.predicate,
                label=r.head.predicate.replace("_", " ").title(),
                synonyms=[r.head.predicate.replace("_", " ").lower()],
                predicate=r.head.predicate,
                askable=False,
            )

    if scoped_sid in state.sessions:
        state.sessions[scoped_sid].trie = ConceptTrie.from_ontology_and_kb(
            ontology=state.ontology, kb=state.kb
        )
    state.persist_kb_and_sync(
        "rule",
        f"Taught rule(s) {', '.join(added_ids)} (KB v{state.kb.version})",
        route="/rules/teach",
        actor_id=admin.id,
        actor_role="admin",
    )

    after_card = _eval_question()
    changed = (
        before_card.verdict != after_card.verdict
        or before_card.one_line_answer != after_card.one_line_answer
    )
    return TeachRuleResponse(
        version=state.kb.version,
        rules_added=added_ids,
        validation=validation,
        before_card=before_card,
        after_card=after_card,
        changed=changed,
    )


@router.get("/extraction/report", response_model=dict[str, ExtractionReport])
def get_extraction_reports(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, ExtractionReport]:
    """Return extraction reports and coverage metrics for all ingested documents."""
    state = _state(request)
    return state.extraction_reports


@router.get("/review", response_model=list[ExtractedItem])
def list_review_queue(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> list[ExtractedItem]:
    """Return all items currently in the extraction human review queue."""
    state = _state(request)
    return list(state.review_queue.items.values())


@router.get("/kb/export")
def export_kb(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Export current Knowledge Base snapshot as JSON."""
    state = _state(request)
    return {
        "version": state.kb.version,
        "facts": [f.model_dump() for f in state.kb.facts.values()],
        "rules": [r.model_dump() for r in state.kb.rules.values()],
        "concepts": [c.model_dump() for c in state.kb.concepts.values()],
    }


@router.post("/kb/import")
def import_kb(
    payload: dict[str, Any],
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Import facts and rules JSON snapshot into the live KBStore."""
    state = _state(request)
    from clausio.kb import Rule

    try:
        facts = [Fact.model_validate(f) for f in payload.get("facts", [])]
        rules = [Rule.model_validate(r) for r in payload.get("rules", [])]
    except Exception as exc:
        raise HTTPException(status_code=422, detail=f"Invalid KB JSON: {exc}") from exc

    state.kb = KBStore()
    for c in state.ontology.concepts.values():
        state.kb.concepts[c.id] = c
    state.kb.load_bulk(facts=facts, rules=rules, actor="kb_import")
    state.sessions.clear()
    state.persist_kb_and_sync(
        "kb",
        f"Imported KB snapshot ({len(rules)} rules, {len(facts)} facts)",
        route="/kb",
        actor_id=admin.id,
        actor_role="admin",
    )
    return {"version": state.kb.version, "rules": len(rules), "facts": len(facts)}


@router.post("/workspace/reset")
def reset_workspace(
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Reset the workspace to an empty KB and clear uploaded documents."""
    state = _state(request)
    state.reset_workspace(actor_id=admin.id)
    return {"status": "reset", "kb_version": state.kb.version}


@router.post("/workspace/load-samples")
def load_sample_workspace(
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Load the bundled sample regulatory corpus into the workspace."""
    state = _state(request)
    stats = state.load_sample_corpus(actor_id=admin.id)
    return {"status": "loaded", **stats}


@router.post("/review/{item_id}", response_model=ReviewActionResponse)
def review_extracted_item(
    item_id: str,
    payload: ReviewActionRequest,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> ReviewActionResponse:
    """Accept, reject, or edit an extracted item in the human review queue."""
    state = _state(request)
    try:
        if payload.action == "accept":
            item = state.review_queue.accept(item_id)
        elif payload.action == "reject":
            item = state.review_queue.reject(item_id)
            if item.item_type == "rule" and item.rule is not None:
                state.kb.delete_rule(item.rule.id, actor="review_queue")
            elif item.item_type == "fact" and item.fact is not None:
                state.kb.delete_fact(item.fact.id, actor="review_queue")
        else:
            if not payload.dsl_text:
                raise HTTPException(
                    status_code=400, detail="dsl_text is required for 'edit' action"
                )
            item = state.review_queue.edit_rule(item_id, payload.dsl_text)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=f"Review item '{item_id}' not found") from exc
    except DSLParseError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    if payload.action in {"accept", "edit"}:
        state.review_queue.apply_to_store(state.kb)
        if state.accepted_pack_path is not None:
            state.review_queue.export_manual_rules(state.accepted_pack_path)
    state.sessions.clear()
    state.persist_kb_and_sync(
        "review",
        f"Review action '{payload.action}' on {item_id}",
        route="/rules",
        actor_id=admin.id,
        actor_role="admin",
    )
    return ReviewActionResponse(item=item, kb_version=state.kb.version)
