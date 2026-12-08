"""Pydantic v2 request and response schemas for the Clausio REST API."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, Field

from clausio.answer import AnswerCard
from clausio.answer.llm_adapter import LLMConfig
from clausio.extract import ExtractedItem, ExtractionReport
from clausio.infer import (
    AbductiveSolution,
    CounterfactualResult,
    ProofNode,
    WhyNotReport,
)
from clausio.ingest import Document
from clausio.kb import Concept, Fact, KBChangeEntry, KBDiff, Rule, ValidationReport


class DocumentSummary(BaseModel):
    """Lightweight metadata summary for an ingested document."""

    id: str
    title: str
    pages: int
    clauses_count: int
    tables_count: int
    warnings_count: int


class DocumentUploadResponse(BaseModel):
    """Response from POST /documents after ingestion and extraction."""

    document: Document
    extraction: ExtractionReport
    kb_version: int


class KBViewResponse(BaseModel):
    """Full Knowledge Base view for KB Explorer and Rule Studio."""

    version: int
    doc_ids: list[str]
    facts: list[Fact]
    rules: list[Rule]
    concepts: list[Concept]
    history: list[KBChangeEntry]


class RulesListResponse(BaseModel):
    """Response from GET /rules."""

    version: int
    rules: list[Rule]
    dsl_text: str


class RulesUpdateRequest(BaseModel):
    """Request body for PUT /rules to replace or upsert rules via DSL text."""

    dsl_text: str
    replace_all: bool = False


class RulesUpdateResponse(BaseModel):
    """Response from PUT /rules with validation report and version diff."""

    version: int
    rules_count: int
    validation: ValidationReport
    diff: KBDiff


class RuleTestRequest(BaseModel):
    """Request to test a rule DSL snippet against sample facts."""

    dsl_text: str
    goal_query: str
    facts_dsl: list[str] = Field(default_factory=list)


class RuleTestResponse(BaseModel):
    """Result of testing a single rule in Rule Studio."""

    valid_syntax: bool
    error: str | None = None
    answer: str | None = None
    solutions: list[dict[str, Any]] = Field(default_factory=list)
    proofs: list[ProofNode] = Field(default_factory=list)


class AskRequest(BaseModel):
    """Question request supporting natural language, querylang, and multi-turn session_id."""

    question: str
    session_id: str = "default"
    doc_id: str | None = None
    extra_facts: list[Fact] = Field(default_factory=list)


class AskResponse(BaseModel):
    """Structured answer response including clarification state and session facts."""

    session_id: str
    answer_card: AnswerCard
    needs_clarification: bool = False
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    session_facts: list[Fact] = Field(default_factory=list)
    query_text: str = ""
    turn_id: str | None = None


class ScenarioFactInput(BaseModel):
    """Simple key-value scenario fact submitted from What-If Simulator."""

    predicate: str
    subject: str = "me"
    value: float | str | bool | None = None
    unit: str | None = None


class WhatIfRequest(BaseModel):
    """Request for POST /whatif evaluating scenario facts and minimal counterfactual flip."""

    goal_predicate: str
    subject: str = "me"
    target_outcome: str = "yes"
    scenario_facts: list[ScenarioFactInput] = Field(default_factory=list)
    compute_counterfactual: bool = True


class WhatIfResponse(BaseModel):
    """Response from POST /whatif."""

    answer: str
    solutions: list[dict[str, Any]] = Field(default_factory=list)
    proofs: list[ProofNode] = Field(default_factory=list)
    defeated: list[str] = Field(default_factory=list)
    conflicts: list[str] = Field(default_factory=list)
    counterfactual: CounterfactualResult | None = None


class ExplainRequest(BaseModel):
    """Request for POST /explain (why / why-not / abduction)."""

    goal_predicate: str
    subject: str = "me"
    expected_outcome: str = "yes"
    mode: Literal["why", "why_not", "abduce"] = "why_not"
    scenario_facts: list[ScenarioFactInput] = Field(default_factory=list)


class ExplainResponse(BaseModel):
    """Response from POST /explain."""

    mode: str
    why_not: WhyNotReport | None = None
    abduction: list[AbductiveSolution] = Field(default_factory=list)
    proofs: list[ProofNode] = Field(default_factory=list)


class RuleWhyNotRequest(BaseModel):
    """Request for POST /explain/rule inspecting why a specific rule fired, failed, or was defeated."""

    rule_id: str
    goal_predicate: str | None = None
    subject: str = "me"
    expected_outcome: str | None = None
    session_id: str = "default"
    scenario_facts: list[ScenarioFactInput] = Field(default_factory=list)


class RuleWhyNotSibling(BaseModel):
    """Sibling rule evaluation status for the same goal predicate."""

    rule_id: str
    clause_id: str
    doc_id: str
    priority: int
    status: Literal["fired", "defeated", "failed_premise", "other"]
    failing_premise: str | None = None
    defeated_by: str | None = None
    explanation: str = ""
    dsl_text: str = ""


class RuleWhyNotResponse(BaseModel):
    """Detailed explanation for why a rule fired, failed a premise, or was defeated."""

    rule_id: str
    goal_predicate: str
    clause_id: str
    doc_id: str
    status: Literal["fired", "defeated", "failed_premise", "other"]
    failing_premise: str | None = None
    defeated_by: str | None = None
    explanation: str
    dsl_text: str
    siblings: list[RuleWhyNotSibling] = Field(default_factory=list)


class TeachRuleRequest(BaseModel):
    """Request for POST /rules/teach to author a Rule DSL rule and compare before/after answer."""

    dsl_text: str
    question: str
    session_id: str = "default"


class TeachRuleResponse(BaseModel):
    """Result of authoring a rule and re-evaluating the active question."""

    version: int
    rules_added: list[str] = Field(default_factory=list)
    validation: ValidationReport
    before_card: AnswerCard
    after_card: AnswerCard
    changed: bool = False


class RequirementRequest(BaseModel):
    """Request for POST /requirement numeric solver."""

    goal_predicate: str
    target_predicate: str
    subject: str = "me"
    expected_outcome: str = "yes"
    domain_min: float = 0.0
    domain_max: float = 100.0
    scenario_facts: list[ScenarioFactInput] = Field(default_factory=list)


class ReviewActionRequest(BaseModel):
    """Request for POST /review/{item_id}."""

    action: Literal["accept", "reject", "edit"]
    dsl_text: str | None = None


class ReviewActionResponse(BaseModel):
    """Response from POST /review/{item_id}."""

    item: ExtractedItem
    kb_version: int


class AppSettings(BaseModel):
    """User-configurable runtime settings (LLM is OFF by default)."""

    abstention_threshold: float = Field(default=0.45, ge=0.0, le=1.0)
    use_fuzzy: bool = True
    allow_clarification: bool = True
    llm: LLMConfig = Field(default_factory=LLMConfig)
