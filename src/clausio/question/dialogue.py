"""Multi-turn dialogue state: fact accumulation, retraction, last-subject memory, and clarifications."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from clausio.kb.ontology import Ontology
from clausio.kb.schema import Atom, Fact, Num, PredicateAtom, Var
from clausio.kb.store import KBStore
from clausio.question.intents import IntentSpec
from clausio.question.normalize import normalize_question
from clausio.question.querylang import format_console_query
from clausio.question.slots import CompiledQuery, compile_question
from clausio.question.trie import ConceptTrie, TrieMatch

_RETRACT_RE = re.compile(r"\b(?:forget|retract|clear|remove)\s+(?:my\s+)?(.+)$", re.IGNORECASE)
_FOLLOWUP_SUBJ_RE = re.compile(r"\b(?:it|that|this|what if it|same|were)\b", re.IGNORECASE)
_FOLLOWUP_TURN_RE = re.compile(
    r"^\s*(?:and\s+(?:if|with|suppose|what\s+if)|what\s+if\s+(?:i|my|it)\s+(?:also|instead|have|were)|suppose\s+(?:instead|also)|if\s+instead|now\s+what\s+if)\b",
    re.IGNORECASE,
)


class DialogueTurn(BaseModel):
    """Single user turn recorded in dialogue history."""

    turn_index: int
    user_text: str
    compiled_query: CompiledQuery | None = None
    clarification_requested: bool = False
    clarification_prompt: str | None = None


class DialogueResponse(BaseModel):
    """Output of processing one turn inside a DialogueSession."""

    compiled: CompiledQuery
    accumulated_facts: list[Fact] = Field(default_factory=list)
    needs_clarification: bool = False
    clarification_question: str | None = None
    clarification_options: list[str] = Field(default_factory=list)
    retracted_predicates: list[str] = Field(default_factory=list)
    understood_summary: dict[str, object] = Field(default_factory=dict)


class DialogueSession:
    """Stateful multi-turn question understanding session."""

    def __init__(
        self,
        ontology: Ontology | None,
        intent_specs: Sequence[IntentSpec],
        kb: KBStore | None = None,
        *,
        default_subject: str = "me",
        use_fuzzy: bool = True,
        allow_clarification: bool = True,
    ) -> None:
        self.ontology = ontology
        self.intent_specs = list(intent_specs)
        self.kb = kb
        self.trie = ConceptTrie.from_ontology_and_kb(ontology=ontology, kb=kb)
        self.default_subject = default_subject
        self.last_subject: str = default_subject
        self.last_goal_predicate: str | None = None
        self.last_metric_predicate: str | None = None
        self.last_intent: str | None = None
        self.use_fuzzy = use_fuzzy
        self.allow_clarification = allow_clarification
        # Keyed by (predicate, subject) so new user facts overwrite stale values cleanly
        self.facts: dict[tuple[str, str], Fact] = {}
        self.history: list[DialogueTurn] = []

    def add_fact(self, fact: Fact) -> None:
        """Upsert a user fact in session memory."""
        subj = (
            str(getattr(fact.args[0], "value", self.default_subject))
            if fact.args
            else self.default_subject
        )
        self.facts[(fact.predicate, subj)] = fact

    def retract_fact(self, predicate: str, subject: str | None = None) -> bool:
        """Remove a stored fact by predicate (and optional subject); returns True if removed."""
        subj = subject or self.last_subject
        if (predicate, subj) in self.facts:
            del self.facts[(predicate, subj)]
            return True
        removed = False
        for key in [k for k in self.facts if k[0] == predicate]:
            del self.facts[key]
            removed = True
        return removed

    def clear_facts(self) -> None:
        """Reset all accumulated session facts."""
        self.facts.clear()

    def current_facts(self) -> list[Fact]:
        """Return all currently active session facts."""
        return list(self.facts.values())

    def process_turn(self, user_text: str) -> DialogueResponse:
        """Process one user turn: handle retractions, accumulate facts, inherit context, or clarify."""
        norm = normalize_question(user_text)

        # 1. Handle explicit fact retraction ("forget my attendance", "reset all facts")
        if norm.normalized in {"reset", "clear all", "forget all"}:
            retracted = [k[0] for k in self.facts]
            self.clear_facts()
            empty_q = CompiledQuery(
                raw_question=user_text,
                normalized_question=norm.normalized,
                intent="lookup",
                query_text="?- session_cleared.",
                understood_summary={"action": "cleared_facts", "retracted": retracted},
            )
            return DialogueResponse(
                compiled=empty_q,
                accumulated_facts=[],
                retracted_predicates=retracted,
                understood_summary=empty_q.understood_summary,
            )

        if ret_m := _RETRACT_RE.match(norm.normalized):
            phrase = ret_m.group(1).strip()
            matches = self.trie.longest_match_scan(phrase.split())
            retracted_preds: list[str] = []
            for m in matches:
                for cid in m.concept_ids:
                    pred = (
                        self.ontology.concepts[cid].predicate or cid
                        if self.ontology and cid in self.ontology.concepts
                        else cid
                    )
                    if self.retract_fact(pred):
                        retracted_preds.append(pred)
            empty_q = CompiledQuery(
                raw_question=user_text,
                normalized_question=norm.normalized,
                intent="lookup",
                query_text="?- retracted.",
                understood_summary={"action": "retracted", "predicates": retracted_preds},
            )
            return DialogueResponse(
                compiled=empty_q,
                accumulated_facts=self.current_facts(),
                retracted_predicates=retracted_preds,
                understood_summary=empty_q.understood_summary,
            )

        # 2. Compile current turn
        compiled = compile_question(
            user_text,
            ontology=self.ontology,
            intent_specs=self.intent_specs,
            kb=self.kb,
            trie=self.trie,
            subject=self.last_subject,
            use_fuzzy=self.use_fuzzy,
        )

        is_followup_turn = bool(_FOLLOWUP_TURN_RE.search(user_text))

        # 3. Follow-up inheritance ("what if it is 78%?", "and if my attendance were 80?")
        if (
            not compiled.provided_facts
            and compiled.quantities
            and self.last_metric_predicate is not None
            and (_FOLLOWUP_SUBJ_RE.search(norm.normalized) or is_followup_turn)
        ):
            q = compiled.quantities[0]
            c_unit = q.canonical_unit
            if c_unit is None and self.ontology and self.last_metric_predicate in self.ontology.concepts:
                c_unit = self.ontology.concepts[self.last_metric_predicate].unit
            compiled.provided_facts.append(
                Fact(
                    id=f"sf_{self.last_metric_predicate}_followup",
                    predicate=self.last_metric_predicate,
                    args=[Atom(self.last_subject), Num(q.canonical_value, c_unit)],
                    truth="true",
                    origin="user",
                )
            )

        # Inherit last goal predicate if current turn is a follow-up update ("and if my attendance were 80?", "what if I also have 0 backlogs?")
        prov_preds_turn = {f.predicate for f in compiled.provided_facts}
        goal_is_only_premise = compiled.goal is not None and compiled.goal.predicate in prov_preds_turn
        can_inherit_goal = bool(
            is_followup_turn
            or _FOLLOWUP_SUBJ_RE.search(norm.normalized)
            or compiled.provided_facts
        )
        if (
            self.last_goal_predicate is not None
            and can_inherit_goal
            and (
                compiled.goal is None
                or (is_followup_turn and (goal_is_only_premise or compiled.provided_facts))
            )
        ):
            if self.last_intent == "yes_no_eligibility" and not any(
                w in norm.normalized for w in ("how much", "how many", "what fine", "what fee", "what percentage")
            ):
                compiled.intent = "yes_no_eligibility"
            is_polar_prev = compiled.intent == "yes_no_eligibility"
            goal_args: list[Any] = [Atom(self.last_subject), Atom("yes") if is_polar_prev else Var("X")]
            if self.kb is not None:
                k_rules = self.kb.query_rules(head_predicate=self.last_goal_predicate)
                if k_rules:
                    arity = len(k_rules[0].head.args)
                    all_polar = all(
                        len(r.head.args) >= 2 and getattr(r.head.args[1], "value", None) in {"yes", "no"}
                        for r in k_rules
                    )
                    if arity == 2 and is_polar_prev and all_polar:
                        goal_args = [Atom(self.last_subject), Atom("yes")]
                    else:
                        goal_args = [Atom(self.last_subject), *[Var(f"X{i}" if i > 0 else "X") for i in range(max(0, arity - 1))]]
            compiled.goal = PredicateAtom(
                predicate=self.last_goal_predicate,
                args=goal_args,
            )
            if not compiled.matched_concepts:
                compiled.matched_concepts.append(
                    TrieMatch(
                        surface=self.last_goal_predicate.replace("_", " "),
                        concept_ids=[self.last_goal_predicate],
                        start_token=0,
                        end_token=1,
                        score=0.95,
                        match_type="exact",
                    )
                )

        # 4. Accumulate newly extracted facts into session state
        for f in compiled.provided_facts:
            self.add_fact(f)
            if len(f.args) >= 2:
                self.last_metric_predicate = f.predicate

        if compiled.goal is not None:
            self.last_goal_predicate = compiled.goal.predicate
            self.last_intent = compiled.intent

        # Update compiled query's provided_facts & query_text with full accumulated session facts
        merged_facts = self.current_facts()
        compiled.provided_facts = merged_facts
        compiled.query_text = format_console_query(
            goal=compiled.goal,
            facts=merged_facts,
            mode=compiled.mode,
            target_predicate=compiled.target_predicate,
        )
        compiled.understood_summary["compiled_query"] = compiled.query_text
        compiled.understood_summary["session_facts"] = [
            f"{f.predicate}({', '.join(str(getattr(a, 'value', a)) for a in f.args)})={f.truth}"
            for f in merged_facts
        ]

        # 5. Clarification trigger on ambiguity
        needs_clarification = False
        clarification_question: str | None = None
        clarification_options: list[str] = []
        if self.allow_clarification and compiled.ambiguous and compiled.ambiguity_candidates:
            needs_clarification = True
            clarification_options = compiled.ambiguity_candidates
            clarification_question = (
                "Your question could mean multiple interpretations. Please clarify which you intended: "
                + " OR ".join(clarification_options)
            )

        self.history.append(
            DialogueTurn(
                turn_index=len(self.history) + 1,
                user_text=user_text,
                compiled_query=compiled,
                clarification_requested=needs_clarification,
                clarification_prompt=clarification_question,
            )
        )

        return DialogueResponse(
            compiled=compiled,
            accumulated_facts=merged_facts,
            needs_clarification=needs_clarification,
            clarification_question=clarification_question,
            clarification_options=clarification_options,
            understood_summary=compiled.understood_summary,
        )
