"""Slot filling and logical query compilation from normalized questions and concepts."""

from __future__ import annotations

import re
from collections.abc import Sequence
from typing import Any

from pydantic import BaseModel, Field

from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    Atom,
    AtomTerm,
    Fact,
    NegLiteral,
    Num,
    PosLiteral,
    PredicateAtom,
    StrTerm,
    Term,
    Var,
    VarTerm,
)
from clausio.kb.store import KBStore
from clausio.question.fuzzy import damerau_levenshtein, fuzzy_match_concepts
from clausio.question.intents import IntentCandidate, IntentSpec, classify_intent
from clausio.question.normalize import normalize_question
from clausio.question.querylang import QueryMode, format_console_query
from clausio.question.trie import ConceptTrie, TrieMatch
from clausio.question.units import ExtractedQuantity, extract_quantities

_NEG_PREFIX_RE = re.compile(
    r"\b(?:no|not|without|zero|never|lack(?:ing)?)\s+(?:the\s+|a\s+|an\s+)?$",
    re.IGNORECASE,
)
_ZERO_COUNT_PREFIX_RE = re.compile(
    r"\b(?:zero|no|clear(?:ed)?(?:\s+all)?)\s+(?:the\s+|a\s+|an\s+|active\s+)?$",
    re.IGNORECASE,
)
_SCORE_PAIR_RE = re.compile(r"\b(\d+(?:\.\d+)?)\s*/\s*(\d+(?:\.\d+)?)\b")
_DENOMINATOR_RE = re.compile(r"\bout\s+of\s+(\d+(?:\.\d+)?)\b", re.IGNORECASE)
_FROM_TO_BASELINE_RE = re.compile(
    r"\bfrom\s+(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)\s+(?:\S+\s+){0,2}?to\s+(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_INSTEAD_OF_NUM_RE = re.compile(
    r"\binstead\s+of\s+(?:(?:INR|Rs\.?)\s*)?(\d[\d,]*(?:\.\d+)?)",
    re.IGNORECASE,
)
_WHICH_UNMAPPED_RE = re.compile(
    r"^\s*which\s+([a-z][a-z\s]{1,35}?)\s+(?:should|must|can|is|are|do|does|will|would)\b",
    re.IGNORECASE,
)
_FOR_MOD_STUDENT_RE = re.compile(
    r"\bfor\s+([a-z]+(?:\s+[a-z]+){0,2})\s+students?\b",
    re.IGNORECASE,
)
_ALLOWED_GENERIC_QUALIFIERS = frozenset(
    {
        "all",
        "any",
        "every",
        "each",
        "a",
        "the",
        "new",
        "regular",
        "enrolled",
        "eligible",
        "domestic",
        "continuing",
        "returning",
        "graduating",
    }
)
_SEGMENT_SPLIT_RE = re.compile(r"(?:[,;—]|\band\b|\bbut\b)", re.IGNORECASE)
_SCENARIO_CUE_RE = re.compile(
    r"\b(?:with|without|if|assuming|suppose|given|when|during|after|before|my|who|has|have|had|having|won|i\s+have|i\s+scored|i\s+got|i\s+am|student\s+with|student\s+has|scored|obtains|pays|withdraws|commits|returns|maintains|files|exceeds)\b",
    re.IGNORECASE,
)
_GENERIC_TOPIC_STOPS = frozenset(
    {
        "what",
        "which",
        "who",
        "whom",
        "whose",
        "when",
        "where",
        "why",
        "how",
        "is",
        "are",
        "was",
        "were",
        "am",
        "be",
        "been",
        "being",
        "do",
        "does",
        "did",
        "can",
        "could",
        "will",
        "would",
        "shall",
        "should",
        "may",
        "might",
        "must",
        "the",
        "a",
        "an",
        "of",
        "for",
        "to",
        "in",
        "on",
        "at",
        "by",
        "from",
        "with",
        "about",
        "as",
        "into",
        "this",
        "that",
        "these",
        "those",
        "there",
        "if",
        "and",
        "or",
        "not",
        "many",
        "much",
        "any",
        "all",
        "allowed",
        "permitted",
        "prohibited",
        "forbidden",
        "required",
        "restricted",
        "allocated",
    }
)
_UNIVERSAL_FACT_PREDS = frozenset(
    {
        "document_property",
        "numeric_limit",
        "table_fact",
        "prohibited_action",
        "mandatory_rule",
    }
)


def _det_stem(tok: str) -> str:
    """Deterministic suffix stemmer (zero external NLP libraries)."""
    if len(tok) <= 3:
        return tok
    if tok.endswith("ies") and len(tok) > 4:
        return tok[:-3] + "y"
    if tok.endswith(("ing", "ied")) and len(tok) > 5:
        return tok[:-3]
    if tok.endswith("ed") and len(tok) > 4:
        return tok[:-2]
    if tok.endswith("es") and len(tok) > 4:
        return tok[:-2]
    if tok.endswith("s") and not tok.endswith("ss") and len(tok) > 3:
        return tok[:-1]
    return tok


def _token_overlap(q_stems: list[str], target_tokens: list[str]) -> tuple[int, int]:
    """Return (exact_matches, fuzzy_matches) using deterministic stems + Damerau-Levenshtein <= 1."""
    t_stems = {_det_stem(t) for t in target_tokens if len(t) >= 2}
    exact = 0
    fuzzy = 0
    for qs in q_stems:
        if qs in t_stems:
            exact += 1
        elif len(qs) >= 5 and any(
            len(ts) >= 5 and damerau_levenshtein(qs, ts) <= 1 for ts in t_stems
        ):
            fuzzy += 1
    return exact, fuzzy


def _match_generic_kb_goal(
    tokens: list[str],
    raw_question: str,
    kb: KBStore | None,
) -> tuple[PredicateAtom, str, list[TrieMatch]] | None:
    """Match arbitrary document facts/rules in KB via deterministic keyword/key overlap (zero NLP/RAG)."""
    if kb is None or (not kb.facts and not kb.rules):
        return None
    q_terms = [_det_stem(t) for t in tokens if len(t) >= 2 and t not in _GENERIC_TOPIC_STOPS]
    if not q_terms:
        return None

    q_lower = raw_question.lower()
    is_polar_modal = any(
        w in q_lower
        for w in (
            "allowed",
            "permitted",
            "prohibited",
            "forbidden",
            "used",
            "can ",
            "are ",
            "must ",
            "required",
        )
    )
    is_numeric_q = any(
        w in q_lower
        for w in (
            "how many",
            "maximum",
            "minimum",
            "max ",
            "min ",
            "marks",
            "pages",
            "score",
            "fee",
            "limit",
            "restrict",
        )
    )

    best_score = 0.0
    best_fact: Fact | None = None
    best_rule_pred: str | None = None
    best_surface = ""

    for f in kb.facts.values():
        if f.predicate not in _UNIVERSAL_FACT_PREDS or not f.args:
            continue
        key_parts: list[str] = []
        if isinstance(f.args[0], AtomTerm):
            key_parts.extend(re.findall(r"[a-z0-9]+", f.args[0].value.lower()))
        if f.predicate == "table_fact" and len(f.args) >= 2 and isinstance(f.args[1], AtomTerm):
            key_parts.extend(re.findall(r"[a-z0-9]+", f.args[1].value.lower()))
        key_parts = [p for p in key_parts if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS]

        span_src = f.source.span_text
        if not span_src:
            span_src = " ".join(str(a.value) for a in f.args if isinstance(a, (AtomTerm, StrTerm)))
        span_parts = [
            p
            for p in re.findall(r"[a-z0-9]+", span_src.lower())
            if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS
        ]

        ex_k, fz_k = _token_overlap(q_terms, key_parts)
        ex_s, _ = _token_overlap(q_terms, span_parts)
        key_hits = ex_k + fz_k
        if key_hits == 0:
            continue
        matched_q_count = len(
            {qs for qs in q_terms if qs in {_det_stem(p) for p in key_parts + span_parts}}
        )
        total_cov = matched_q_count / max(1, len(q_terms))
        key_cov = key_hits / max(1, len(key_parts)) if key_parts else 0.0
        # Require strong query coverage AND key alignment so unanswerable partial overlaps abstain cleanly
        if total_cov < 0.60 and not (key_cov >= 0.75 and ex_k >= 2):
            continue

        score = 3.2 * ex_k + 2.0 * fz_k + 1.2 * ex_s + 2.5 * total_cov + 1.5 * key_cov
        if f.predicate == "document_property" and ex_k >= 1:
            score += 1.0
        elif f.predicate in {"prohibited_action", "mandatory_rule"} and is_polar_modal:
            score += 1.4
        elif f.predicate in {"numeric_limit", "table_fact"} and is_numeric_q:
            score += 1.3

        if score > best_score:
            best_score = score
            best_fact = f
            best_rule_pred = None
            best_surface = " ".join(key_parts or q_terms)

    for r in kb.rules.values():
        pred_parts = [
            _det_stem(p)
            for p in r.head.predicate.lower().split("_")
            if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS
        ]
        ex_k, fz_k = _token_overlap(q_terms, pred_parts)
        if ex_k + fz_k == 0 or not pred_parts:
            continue
        if (ex_k + fz_k) / len(q_terms) < 0.60:
            continue
        score = 3.0 * ex_k + 2.0 * fz_k
        if score > best_score:
            best_score = score
            best_fact = None
            best_rule_pred = r.head.predicate
            best_surface = r.head.predicate.replace("_", " ")

    if best_score < 3.8:
        return None

    if best_fact is not None:
        if best_fact.predicate == "table_fact" and len(best_fact.args) >= 3:
            g = PredicateAtom(
                predicate="table_fact",
                args=[best_fact.args[0], best_fact.args[1], Var("X")],
            )
        else:
            tail_vars = [
                Var(f"X{i}" if i > 1 else "X") for i in range(1, max(2, len(best_fact.args)))
            ]
            g = PredicateAtom(
                predicate=best_fact.predicate,
                args=[best_fact.args[0], *tail_vars],
            )
        tm = TrieMatch(
            surface=best_surface,
            concept_ids=[best_fact.predicate],
            start_token=0,
            end_token=len(tokens),
            score=min(1.0, best_score / 6.0),
            match_type="exact",
        )
        return g, best_fact.predicate, [tm]

    if best_rule_pred is not None:
        g = _build_goal_for_predicate(best_rule_pred, "applicable", kb)
        tm = TrieMatch(
            surface=best_surface,
            concept_ids=[best_rule_pred],
            start_token=0,
            end_token=len(tokens),
            score=min(1.0, best_score / 6.0),
            match_type="exact",
        )
        return g, best_rule_pred, [tm]

    return None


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
    kb: KBStore | None = None,
) -> tuple[list[Fact], set[str]]:
    """Bind numeric and boolean matched concepts to scenario Facts when explicit values appear."""
    facts: list[Fact] = []
    consumed_concept_ids: set[str] = set()
    used_qty_idx: set[int] = set()

    # Map token character span approximations against raw_lower so punctuation stays aligned
    norm_text = " ".join(tokens)
    raw_lower = raw_text.lower()
    raw_tok_starts: list[int] = []
    norm_tok_starts: list[int] = []
    rpos = 0
    npos = 0
    for tok in tokens:
        nidx = norm_text.find(tok, npos)
        norm_tok_starts.append(max(0, nidx))
        npos = max(0, nidx) + len(tok)
        ridx = raw_lower.find(tok, rpos)
        if ridx >= 0:
            raw_tok_starts.append(ridx)
            rpos = ridx + len(tok)
        else:
            raw_tok_starts.append(rpos)

    seg_bounds = [m.start() for m in _SEGMENT_SPLIT_RE.finditer(raw_lower)]

    def _segment_id(char_pos: int) -> int:
        return sum(1 for b in seg_bounds if b <= char_pos)

    # Skip denominator quantities ("out of 100", Y in "X/Y") and baseline X in "from X to Y"
    denom_spans = [(dm.start(), dm.end()) for dm in _DENOMINATOR_RE.finditer(raw_lower)]
    for fm in _SCORE_PAIR_RE.finditer(raw_lower):
        denom_spans.append((fm.start(2), fm.end(2)))
    for ftm in _FROM_TO_BASELINE_RE.finditer(raw_lower):
        denom_spans.append((ftm.start(1), ftm.end(1)))
    for iom in _INSTEAD_OF_NUM_RE.finditer(raw_lower):
        denom_spans.append((iom.start(1), iom.end(1)))
    for qi, q in enumerate(quantities):
        if q.is_ordinal or any(ds <= q.start <= de for ds, de in denom_spans):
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

        m_char_start = raw_tok_starts[m.start_token] if m.start_token < len(raw_tok_starts) else 0
        m_char_end = (
            raw_tok_starts[m.end_token - 1] + len(tokens[m.end_token - 1])
            if m.end_token - 1 < len(raw_tok_starts)
            else m_char_start
        )
        m_norm_start = norm_tok_starts[m.start_token] if m.start_token < len(norm_tok_starts) else 0

        # Boolean / entity attribute fact (e.g. "approved Medical Leave", "final-year student", "department topper")
        if val_type in {"boolean", "entity"} and concept is not None and concept.askable:
            prefix_raw = raw_lower[max(0, m_char_start - 25) : m_char_start]
            prefix_norm = norm_text[max(0, m_norm_start - 25) : m_norm_start]
            is_neg = bool(_NEG_PREFIX_RE.search(prefix_raw) or _NEG_PREFIX_RE.search(prefix_norm))
            # Avoid treating generic "student" as a scenario assertion unless subtype like final_year_student
            if cid == "student":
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

        # Enum attribute fact when surface matches known concept synonyms or rule-bound enum values
        if val_type == "enum" and concept is not None and concept.askable:
            enum_candidates: list[str] = []
            for syn in concept.synonyms:
                enum_candidates.extend(re.findall(r"[a-z0-9_]+", syn.lower()))
            if kb is not None:
                for rule in kb.rules.values():
                    for lit in rule.body:
                        atom = getattr(lit, "atom", None)
                        if atom and atom.predicate == pred and len(atom.args) >= 2:
                            v = getattr(atom.args[-1], "value", None)
                            if isinstance(v, str):
                                enum_candidates.append(v.lower())
            span_toks = set(tokens[m.start_token : m.end_token])
            surf_tok = next((w for w in enum_candidates if w in span_toks), None)
            if surf_tok is not None:
                facts.append(
                    Fact(
                        id=f"sf_{pred}_{len(facts) + 1}",
                        predicate=pred,
                        args=[Atom(subject), Atom(surf_tok)],
                        truth="true",
                        origin="user",
                    )
                )
                consumed_concept_ids.add(cid)
            continue

        # Numeric / currency / duration concepts: only askable concepts bind as user scenario facts
        if val_type in {"numeric", "currency", "duration"} and (concept is None or concept.askable):
            # Handle "zero active backlogs" / "clear all backlogs" -> 0
            prefix_raw = raw_lower[max(0, m_char_start - 20) : m_char_start]
            prefix_norm = norm_text[max(0, m_norm_start - 20) : m_norm_start]
            if _ZERO_COUNT_PREFIX_RE.search(prefix_raw) or _ZERO_COUNT_PREFIX_RE.search(
                prefix_norm
            ):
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

            # Find closest unused quantity adjacent to this concept mention, strongly favoring same clause segment
            best_qi: int | None = None
            best_score = 9999
            m_seg = _segment_id(m_char_start)
            for qi, q in enumerate(quantities):
                if qi in used_qty_idx:
                    continue
                if val_type == "currency" and q.canonical_unit is None and q.raw.isalpha():
                    continue
                if (
                    concept is not None
                    and concept.unit in {"INR", "%", "days", "hours"}
                    and q.canonical_unit is not None
                    and q.canonical_unit != concept.unit
                ):
                    continue
                dist = min(
                    abs(q.start - m_char_start),
                    abs(q.end - m_char_start),
                    abs(q.start - m_char_end),
                )
                if dist <= 36:
                    seg_pen = 40 if _segment_id(q.start) != m_seg else 0
                    cand_score = dist + seg_pen
                    if cand_score < best_score:
                        closer_to_other = False
                        for other_idx, om in enumerate(sorted_matches):
                            if other_idx == m_idx:
                                continue
                            ocid = om.concept_ids[0]
                            oconcept = ontology.concepts.get(ocid) if ontology else None
                            if oconcept and oconcept.value_type in {
                                "numeric",
                                "currency",
                                "duration",
                            }:
                                o_start = (
                                    raw_tok_starts[om.start_token]
                                    if om.start_token < len(raw_tok_starts)
                                    else 0
                                )
                                o_seg_pen = (
                                    40 if _segment_id(q.start) != _segment_id(o_start) else 0
                                )
                                if abs(q.start - o_start) + o_seg_pen + 3 < cand_score:
                                    closer_to_other = True
                                    break
                        if not closer_to_other:
                            best_score = cand_score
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
        question_text, norm.tokens, all_matches, quantities, ontology, subject, kb=kb
    )

    # Select goal concept and optional requirement target_predicate
    goal: PredicateAtom | None = None
    target_predicate: str | None = None
    missing_slots: list[str] = []

    match_by_cid: dict[str, TrieMatch] = {}
    for m in all_matches:
        if m.concept_ids:
            cid0 = m.concept_ids[0]
            if cid0 not in match_by_cid:
                match_by_cid[cid0] = m

    non_entity_cids = [
        m.concept_ids[0]
        for m in all_matches
        if m.concept_ids
        and not m.concept_ids[0].startswith("entity:")
        and (
            ontology is None
            or m.concept_ids[0] not in ontology.concepts
            or ontology.concepts[m.concept_ids[0]].value_type != "entity"
        )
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
                1 if (cid in ontology.concepts and ontology.concepts[cid].askable) else 0,
                -(
                    (match_by_cid[cid].end_token - match_by_cid[cid].start_token)
                    if cid in match_by_cid
                    else 1
                ),
            )
        )

    def _infer_goal_from_kb() -> PredicateAtom | None:
        if kb is None or not provided_facts:
            return None
        prov_preds = {f.predicate for f in provided_facts}
        best_pred: str | None = None
        best_score = (0.0, 0, -999)
        for r in kb.rules.values():
            hp = r.head.predicate
            if hp in prov_preds:
                continue
            body_preds = {
                lit.atom.predicate
                for lit in r.body
                if isinstance(lit, (PosLiteral, NegLiteral)) and lit.atom.predicate != "student"
            }
            if not body_preds:
                continue
            overlap = len(body_preds & prov_preds)
            if overlap == 0:
                continue
            ratio = overlap / len(body_preds)
            polar_bonus = (
                1
                if (
                    r.head.args
                    and isinstance(getattr(r.head.args[-1], "value", None), str)
                    and getattr(r.head.args[-1], "value", None) == "yes"
                )
                else 0
            )
            score = (ratio, overlap, polar_bonus * 10 + r.priority)
            if score > best_score:
                best_score = score
                best_pred = hp
        if best_pred is None:
            return None
        is_polar = top_intent.intent in {"yes_no_eligibility", "why_not"}
        return _build_goal_for_predicate(best_pred, subject, kb, polar_yes=is_polar)

    # Check unmapped WH target NP or unknown student qualifier scope to prevent false positives
    vocab_words = {w for surf in active_trie.vocabulary for w in surf.split()}
    which_m = _WHICH_UNMAPPED_RE.match(question_text)
    if which_m is not None and top_intent.intent in {"lookup", "numeric"}:
        wh_np_tokens = set(normalize_question(which_m.group(1)).tokens)
        matched_tokens: set[str] = set()
        for m in all_matches:
            matched_tokens.update(norm.tokens[m.start_token : m.end_token])
        if wh_np_tokens and not (wh_np_tokens & matched_tokens):
            outcome_cids = []
            non_entity_cids = []
            missing_slots.append("unmapped_wh_target")

    for_m = _FOR_MOD_STUDENT_RE.search(question_text)
    if for_m is not None and top_intent.intent in {"lookup", "numeric"} and not provided_facts:
        mod_words = [
            w
            for w in normalize_question(for_m.group(1)).tokens
            if w not in _ALLOWED_GENERIC_QUALIFIERS
        ]
        if mod_words and all(w not in vocab_words for w in mod_words):
            outcome_cids = []
            non_entity_cids = []
            missing_slots.append("unmapped_qualifier")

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
        elif (
            "unmapped_wh_target" not in missing_slots and "unmapped_qualifier" not in missing_slots
        ):
            inferred = _infer_goal_from_kb()
            if inferred is not None:
                goal = inferred
            elif non_entity_cids:
                g_pred = _concept_predicate(non_entity_cids[-1], ontology)
                goal = _build_goal_for_predicate(g_pred, subject, kb)
    elif outcome_cids:
        g_cid = outcome_cids[0]
        g_pred = _concept_predicate(g_cid, ontology)
        concept = ontology.concepts.get(g_cid) if ontology else None
        is_bool = bool(concept and concept.value_type == "boolean")
        is_num = bool(concept and concept.value_type in {"numeric", "currency", "duration"})
        is_polar_yes = (not is_num) and (
            (mode in {"why", "why_not"} and top_intent.intent == "why_not")
            or (mode == "ask" and top_intent.intent == "yes_no_eligibility")
        )
        goal = _build_goal_for_predicate(
            g_pred, subject, kb, boolean_concept=is_bool, polar_yes=is_polar_yes
        )
        if (
            mode == "why_not"
            and is_num
            and goal is not None
            and len(goal.args) >= 2
            and isinstance(goal.args[-1], VarTerm)
            and g_cid in match_by_cid
        ):
            gm = match_by_cid[g_cid]
            gm_surf = norm.tokens[gm.start_token : gm.end_token]
            for q in quantities:
                if str(int(q.canonical_value)) in gm_surf or (
                    abs(q.start - question_text.lower().find(" ".join(gm_surf[:2]))) <= 25
                ):
                    goal = PredicateAtom(
                        predicate=goal.predicate,
                        args=[*goal.args[:-1], Num(q.canonical_value, q.canonical_unit)],
                    )
                    break
    elif "unmapped_wh_target" not in missing_slots and "unmapped_qualifier" not in missing_slots:
        inferred = _infer_goal_from_kb()
        if inferred is not None:
            goal = inferred
        elif non_entity_cids:
            fallback_cids = [
                c for c in non_entity_cids if c not in consumed_cids
            ] or non_entity_cids
            g_cid = fallback_cids[0]
            g_pred = _concept_predicate(g_cid, ontology)
            goal = _build_goal_for_predicate(g_pred, subject, kb)

    if (
        goal is None
        and "unmapped_qualifier" not in missing_slots
        and "unmapped_wh_target" not in missing_slots
    ):
        generic_hit = _match_generic_kb_goal(norm.tokens, question_text, kb)
        if generic_hit is not None:
            goal, _g_pred, extra_matches = generic_hit
            all_matches = [*all_matches, *extra_matches]
            missing_slots = [s for s in missing_slots if s != "concept"]
            ambiguous = False
        elif "concept" not in missing_slots:
            missing_slots.append("concept")
    elif goal is None and "concept" not in missing_slots:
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
