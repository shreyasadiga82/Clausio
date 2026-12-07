"""Slot filling and logical query compilation from normalized questions and concepts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from clausio.kb.ontology import Ontology
from clausio.kb.schema import Atom, Fact, Num, PredicateAtom, Term, Var, VarTerm
from clausio.kb.store import KBStore
from clausio.question.fuzzy import fuzzy_match_concepts
from clausio.question.intents import IntentCandidate, IntentSpec, classify_intent
from clausio.question.normalize import normalize_question
from clausio.question.querylang import QueryMode, format_console_query
from clausio.question.trie import ConceptTrie, TrieMatch
from clausio.question.units import ExtractedQuantity, extract_quantities

_NEG_PREFIX_RE = re.compile(r"\b(?:no|not|without|zero|never|lack(?:ing)?)\s+$", re.IGNORECASE)
_SCORE_PAIR_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\b")
_DENOMINATOR_RE = re.compile(r"\bout\s+of\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_SCENARIO_CUE_RE = re.compile(
    r"\b(?:with|if|assuming|suppose|given|when|my|i\s+have|i\s+scored|i\s+got|student\s+with|student\s+has|scored|obtains|pays|withdraws|commits|returns)\b",
    re.IGNORECASE,
)


class CompiledQuery(BaseModel):
    """Compiled logical query and 'How I understood your question' explanation."""

    raw_question: str
    normalized_question: str
    intent: str
    intent_candidates: list[IntentCandidate] = Field(default_factory=list)
    mode: QueryMode = "ask"
    subject: str = "me"
    goal: PredicateAtom | None = None
    target_predicate: str | None = None
    provided_facts: list[Fact] = Field(default_factory=list)
    matched_concepts: list[TrieMatch] = Field(default_factory=list)
    quantities: list[ExtractedQuantity] = Field(default_factory=list)
    query_text: str = "?- <unmapped_query>."
    ambiguous: bool = False
    ambiguity_candidates: list[str] = Field(default_factory=list)
    missing_slots: list[str] = Field(default_factory=list)
    understood_summary: dict[str, Any] = Field(default_factory=dict)


def _intent_to_mode(intent: str) -> QueryMode:
    mapping: dict[str, QueryMode] = {
        "lookup": "ask",
        "numeric": "ask",
        "yes_no_eligibility": "ask",
        "what_if": "what_if",
        "what_happens_if": "what_if",
        "why": "why",
        "why_not": "why_not",
        "requirement": "requirement",
        "comparison": "comparison",
        "aggregation": "aggregation",
        "definition": "definition",
        "list_all": "list_all",
    }
    return mapping.get(intent, "ask")


def _build_goal_for_predicate(
    pred: str,
    subject: str,
    kb: KBStore | None,
    *,
    boolean_concept: bool = False,
    polar_yes: bool = False,
) -> PredicateAtom:
    """Build a PredicateAtom matching the KB's actual arity and subject convention for `pred`."""
    if kb is not None:
        rules = kb.query_rules(head_predicate=pred)
        if rules:
            head_args = rules[0].head.args
            arity = len(head_args)
            if arity == 0:
                return PredicateAtom(predicate=pred, args=[])
            if arity == 1:
                return PredicateAtom(predicate=pred, args=[Atom(subject)])
            tail: list[Term] = (
                [Atom("yes")]
                if (polar_yes and arity == 2)
                else [Var(f"X{i}" if i > 0 else "X") for i in range(arity - 1)]
            )
            first: Term = Atom(subject) if isinstance(head_args[0], VarTerm) else Var("S")
            return PredicateAtom(predicate=pred, args=[first, *tail])

        facts = kb.query_facts(predicate=pred)
        if facts:
            arity = len(facts[0].args)
            if arity == 0:
                return PredicateAtom(predicate=pred, args=[])
            return PredicateAtom(
                predicate=pred,
                args=[Var(f"X{i}" if i > 0 else "X") for i in range(arity)],
            )

    if boolean_concept:
        return PredicateAtom(predicate=pred, args=[Atom(subject)])
    if polar_yes:
        return PredicateAtom(predicate=pred, args=[Atom(subject), Atom("yes")])
    return PredicateAtom(predicate=pred, args=[Atom(subject), Var("X")])


def _concept_predicate(cid: str, ontology: Ontology | None) -> str:
    if cid.startswith("entity:"):
        return cid.split(":", 1)[1]
    if ontology is not None and cid in ontology.concepts:
        return ontology.concepts[cid].predicate or cid
    return cid


def _extract_scenario_facts(
    raw_text: str,
    tokens: list[str],
    matches: list[TrieMatch],
    quantities: list[ExtractedQuantity],
    ontology: Ontology | None,
    subject: str,
) -> tuple[list[Fact], set[str]]:
    """Bind numeric and boolean matched concepts to scenario Facts when explicit values appear."""
    facts: list[Fact] = []
    consumed_concept_ids: set[str] = set()
    used_qty_idx: set[int] = set()

    # Map token character span approximations to match quantities cleanly
    # Build token start char offsets in normalized text
    norm_text = " ".join(tokens)
    tok_char_starts: list[int] = []
    pos = 0
    for tok in tokens:
        idx = norm_text.find(tok, pos)
        tok_char_starts.append(max(0, idx))
        pos = max(0, idx) + len(tok)

    # First check fraction-style scores like "18/40 in CIA"
    raw_lower = raw_text.lower()
    frac_nums: dict[int, float] = {}
    for fm in _SCORE_PAIR_RE.finditer(raw_lower):
        for qi, q in enumerate(quantities):
            if abs(q.value - float(fm.group(1))) <= 1e-6 and abs(q.start - fm.start()) <= 2:
                frac_nums[qi] = float(fm.group(1))
    # Skip denominator quantities like "out of 100" when binding scenario facts
    denom_spans = [(dm.start(), dm.end()) for dm in _DENOMINATOR_RE.finditer(raw_lower)]
    for qi, q in enumerate(quantities):
        if any(ds <= q.start <= de for ds, de in denom_spans):
            used_qty_idx.add(qi)

    if not _SCENARIO_CUE_RE.search(raw_text):
        return facts, consumed_concept_ids

    # Sort matches by token position
    sorted_matches = sorted(matches, key=lambda m: m.start_token)
    for m_idx, m in enumerate(sorted_matches):
        cid = m.concept_ids[0]
        if cid.startswith("entity:"):
            continue
        concept = ontology.concepts.get(cid) if ontology else None
        pred = _concept_predicate(cid, ontology)
        val_type = concept.value_type if concept else "entity"

        m_char_start = tok_char_starts[m.start_token] if m.start_token < len(tok_char_starts) else 0
        m_char_end = (
            tok_char_starts[m.end_token - 1] + len(tokens[m.end_token - 1])
            if m.end_token - 1 < len(tok_char_starts)
            else m_char_start
        )

        # Boolean / entity attribute fact (e.g. "approved Medical Leave", "final-year student", "department topper")
        if val_type in {"boolean", "entity"} and concept is not None and concept.askable:
            prefix_slice = norm_text[max(0, m_char_start - 20) : m_char_start]
            is_neg = bool(_NEG_PREFIX_RE.search(prefix_slice))
            # Avoid treating subject "student" as a scenario assertion unless subtype like final_year_student
            if cid == "student" and m.start_token < 5:
                continue
            facts.append(
                Fact(
                    id=f"sf_{pred}_{len(facts) + 1}",
                    predicate=pred,
                    args=[Atom(subject)],
                    truth="false" if is_neg else "true",
                    origin="user",
                )
            )
            consumed_concept_ids.add(cid)
            continue

        # Numeric / currency / duration concepts: look for nearby quantity within +/- 28 chars
        if val_type in {"numeric", "currency", "duration"}:
            # Handle "zero active backlogs" -> 0
            prefix_slice = norm_text[max(0, m_char_start - 12) : m_char_start]
            if re.search(r"\b(?:zero|no)\s+$", prefix_slice):
                facts.append(
                    Fact(
                        id=f"sf_{pred}_{len(facts) + 1}",
                        predicate=pred,
                        args=[Atom(subject), Num(0.0, concept.unit if concept else None)],
                        truth="true",
                        origin="user",
                    )
                )
                consumed_concept_ids.add(cid)
                continue

            # Find closest unused quantity adjacent to this concept mention
            best_qi: int | None = None
            best_dist = 9999
            for qi, q in enumerate(quantities):
                if qi in used_qty_idx:
                    continue
                # Compare against raw text roughly using normalized positions
                # Also allow matching by position relative to next/prev concept
                dist = min(abs(q.start - m_char_start), abs(q.start - m_char_end))
                # Also check token window fallback if raw text offsets differ slightly due to hyphens
                if dist <= 32 and dist < best_dist:
                    # Ensure quantity isn't much closer to an adjacent numeric concept
                    closer_to_other = False
                    for other_idx, om in enumerate(sorted_matches):
                        if other_idx == m_idx:
                            continue
                        ocid = om.concept_ids[0]
                        oconcept = ontology.concepts.get(ocid) if ontology else None
                        if oconcept and oconcept.value_type in {"numeric", "currency", "duration"}:
                            o_start = (
                                tok_char_starts[om.start_token]
                                if om.start_token < len(tok_char_starts)
                                else 0
                            )
                            if abs(q.start - o_start) + 3 < dist:
                                closer_to_other = True
                                break
                    if not closer_to_other:
                        best_dist = dist
                        best_qi = qi

            if best_qi is not None:
                used_qty_idx.add(best_qi)
                q = quantities[best_qi]
                unit = q.canonical_unit or (concept.unit if concept else None)
                facts.append(
                    Fact(
                        id=f"sf_{pred}_{len(facts) + 1}",
                        predicate=pred,
                        args=[Atom(subject), Num(q.canonical_value, unit)],
                        truth="true",
                        origin="user",
                    )
                )
                consumed_concept_ids.add(cid)

    return facts, consumed_concept_ids


def compile_question(
    question_text: str,
    ontology: Ontology | None,
    intent_specs: Sequence[IntentSpec],
    kb: KBStore | None = None,
    *,
    trie: ConceptTrie | None = None,
    subject: str = "me",
    use_fuzzy: bool = True,
    ambiguity_margin: float = 1.5,
) -> CompiledQuery:
    """Compile a natural language question into a structured logical query without NLP."""
    norm = normalize_question(question_text)
    quantities = extract_quantities(question_text)
    active_trie = trie or ConceptTrie.from_ontology_and_kb(ontology=ontology, kb=kb)

    exact_matches = active_trie.longest_match_scan(norm.tokens)
    if use_fuzzy:
        fuzzy_matches = fuzzy_match_concepts(norm.tokens, active_trie.vocabulary, exact_matches)
        all_matches = sorted([*exact_matches, *fuzzy_matches], key=lambda m: m.start_token)
    else:
        all_matches = exact_matches

    extra_vocab = {w for surf in active_trie.vocabulary for w in surf.split() if len(w) >= 4}
    intent_cands = classify_intent(
        question_text,
        intent_specs,
        use_fuzzy=use_fuzzy,
        extra_vocab=extra_vocab,
    )
    top_intent = intent_cands[0]
    mode = _intent_to_mode(top_intent.intent)

    # Check intent ambiguity (close scores between two genuinely competing intents)
    ambiguous = False
    ambiguity_candidates: list[str] = []
    if (
        len(intent_cands) >= 2
        and (intent_cands[0].score - intent_cands[1].score) <= ambiguity_margin
        and intent_cands[0].score < 10.0
    ):
        ambiguous = True
        ambiguity_candidates = [c.intent for c in intent_cands[:2]]

    # Check concept ambiguity (single short surface matching multiple distinct non-synonym concepts)
    for m in all_matches:
        if len(m.concept_ids) > 1 and len(all_matches) == 1:
            ambiguous = True
            ambiguity_candidates.extend(m.concept_ids)

    provided_facts, consumed_cids = _extract_scenario_facts(
        question_text, norm.tokens, all_matches, quantities, ontology, subject
    )

    # Select goal concept and optional requirement target_predicate
    goal: PredicateAtom | None = None
    target_predicate: str | None = None
    missing_slots: list[str] = []

    non_entity_cids = [
        m.concept_ids[0]
        for m in all_matches
        if m.concept_ids and not m.concept_ids[0].startswith("entity:")
    ]

    # Prefer non-askable outcome concepts ahead of askable numeric concepts for the query goal
    outcome_cids = [
        cid
        for cid in non_entity_cids
        if cid not in consumed_cids
        and (
            ontology is None
            or cid not in ontology.concepts
            or not ontology.concepts[cid].askable
            or ontology.concepts[cid].value_type in {"enum", "currency", "numeric"}
        )
    ]
    if ontology is not None:
        outcome_cids.sort(
            key=lambda cid: (
                1 if (cid in ontology.concepts and ontology.concepts[cid].askable) else 0
            )
        )

    if mode == "requirement":
        # For "what minimum score in ESE do I need to pass": target_predicate is ESE, goal is outcome/pass
        askable_num = [
            cid
            for cid in non_entity_cids
            if cid not in consumed_cids
            and ontology is not None
            and cid in ontology.concepts
            and ontology.concepts[cid].value_type in {"numeric", "currency", "duration"}
        ]
        if askable_num:
            target_predicate = _concept_predicate(askable_num[0], ontology)
        goal_cids = [c for c in outcome_cids if c != (askable_num[0] if askable_num else "")]
        if goal_cids:
            g_pred = _concept_predicate(goal_cids[0], ontology)
            goal = _build_goal_for_predicate(g_pred, subject, kb, polar_yes=True)
        elif non_entity_cids:
            g_pred = _concept_predicate(non_entity_cids[-1], ontology)
            goal = _build_goal_for_predicate(g_pred, subject, kb)
    elif outcome_cids:
        g_cid = outcome_cids[0]
        g_pred = _concept_predicate(g_cid, ontology)
        concept = ontology.concepts.get(g_cid) if ontology else None
        is_bool = bool(concept and concept.value_type == "boolean")
        is_polar_yes = (mode in {"why", "why_not"} and top_intent.intent == "why_not") or (
            mode == "ask" and top_intent.intent == "yes_no_eligibility"
        )
        goal = _build_goal_for_predicate(
            g_pred, subject, kb, boolean_concept=is_bool, polar_yes=is_polar_yes
        )
    elif non_entity_cids:
        g_cid = non_entity_cids[0]
        g_pred = _concept_predicate(g_cid, ontology)
        goal = _build_goal_for_predicate(g_pred, subject, kb)
    else:
        missing_slots.append("concept")

    if not all_matches:
        ambiguous = False  # No concept matched -> clean abstention, not clarification

    query_text = format_console_query(
        goal=goal,
        facts=provided_facts,
        mode=mode,
        target_predicate=target_predicate,
    )

    understood_summary: dict[str, Any] = {
        "intent": top_intent.intent,
        "intent_score": top_intent.score,
        "mode": mode,
        "matched_concepts": [
            {
                "surface": m.surface,
                "concepts": m.concept_ids,
                "match_type": m.match_type,
                "score": m.score,
            }
            for m in all_matches
        ],
        "scenario_facts": [
            f"{f.predicate}({', '.join(str(getattr(a, 'value', a)) for a in f.args)})={f.truth}"
            for f in provided_facts
        ],
        "compiled_query": query_text,
    }

    return CompiledQuery(
        raw_question=question_text,
        normalized_question=norm.normalized,
        intent=top_intent.intent,
        intent_candidates=intent_cands,
        mode=mode,
        subject=subject,
        goal=goal,
        target_predicate=target_predicate,
        provided_facts=provided_facts,
        matched_concepts=all_matches,
        quantities=quantities,
        query_text=query_text,
        ambiguous=ambiguous,
        ambiguity_candidates=list(dict.fromkeys(ambiguity_candidates)),
        missing_slots=missing_slots,
        understood_summary=understood_summary,
    )
