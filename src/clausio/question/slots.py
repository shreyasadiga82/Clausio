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
    NumTerm,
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
_SEGMENT_SPLIT_RE = re.compile(r"(?:,(?!\d)|[;—]|\band\b|\bbut\b)", re.IGNORECASE)
_SCENARIO_CUE_RE = re.compile(
    r"\b(?:with|without|if|assuming|suppose|given|when|during|after|before|my|who|has|have|had|having|were|also|instead|won|earns?|holding|presenting|missing|absent|fails?|appeals?|request(?:s|ing)?|withdraws?|i\s+have|i\s+scored|i\s+got|i\s+am|student\s+with|student\s+has|scored|score\s+of|correspond(?:s)?\s+to|obtains|pays|commits|returns|maintains|files|exceeds|exceeding)\b",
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
        "percentage_rate",
        "deadline_limit",
        "clause_statement",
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
    *,
    subject: str = "me",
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
        key_parts = [
            _det_stem(p) for p in key_parts if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS
        ]

        span_src = f.source.span_text
        if not span_src:
            span_src = " ".join(str(a.value) for a in f.args if isinstance(a, (AtomTerm, StrTerm)))
        span_parts = [
            _det_stem(p)
            for p in re.findall(r"[a-z0-9]+", span_src.lower())
            if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS
        ]

        ex_k, fz_k = _token_overlap(q_terms, key_parts)
        ex_s, _ = _token_overlap(q_terms, span_parts)
        key_hits = ex_k + fz_k
        if key_hits == 0:
            continue
        matched_q_count = len({qs for qs in q_terms if qs in {*key_parts, *span_parts}})
        total_cov = matched_q_count / max(1, len(q_terms))
        key_cov = key_hits / max(1, len(key_parts)) if key_parts else 0.0
        has_rare_hit = any(
            len(qs) >= 5 and qs in {*key_parts, *span_parts} for qs in q_terms
        )
        cov_ok = (
            total_cov >= 0.60
            or (key_cov >= 0.55 and ex_k >= 2)
            or (
                f.predicate != "clause_statement"
                and total_cov >= 0.28
                and (ex_k + ex_s) >= 2
                and has_rare_hit
            )
            or (
                f.predicate == "clause_statement"
                and total_cov >= 0.45
                and (ex_k + ex_s) >= 3
                and has_rare_hit
            )
        )
        if not cov_ok:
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
        span_parts = [
            _det_stem(p)
            for p in re.findall(r"[a-z0-9]+", (r.source.span_text or "").lower())
            if len(p) >= 2 and p not in _GENERIC_TOPIC_STOPS
        ]
        ex_k, fz_k = _token_overlap(q_terms, pred_parts)
        non_pred_span = [sp for sp in span_parts if sp not in set(pred_parts)]
        ex_s, _ = _token_overlap(q_terms, non_pred_span)
        if ex_k + fz_k == 0 and ex_s < 2:
            continue
        q_cov = (ex_k + fz_k) / max(1, len(q_terms))
        pred_cov = (ex_k + fz_k) / max(1, len(pred_parts))
        if (q_cov < 0.55 and not (pred_cov >= 0.60 and (ex_k >= 2 or ex_s >= 2))) or (
            q_cov < 0.45 and ex_s < 2
        ):
            continue
        score = 3.0 * ex_k + 2.0 * fz_k + 0.6 * ex_s + 1.5 * pred_cov
        if score > best_score:
            best_score = score
            best_fact = None
            best_rule_pred = r.head.predicate
            best_surface = r.head.predicate.replace("_", " ")

    if best_score < 3.4:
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
        g = _build_goal_for_predicate(best_rule_pred, subject, kb)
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
            all_polar_atoms = all(
                len(r.head.args) >= 2
                and getattr(r.head.args[1], "value", None) in {"yes", "no"}
                for r in rules
            )
            tail: list[Term] = (
                [Atom("yes")]
                if (polar_yes and arity == 2 and all_polar_atoms)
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

    # Skip denominator quantities ("out of 100", Y in "X/Y"), baseline X in "from X to Y", and identifier labels ("Tier 1", "Table 2")
    denom_spans = [(dm.start(), dm.end()) for dm in _DENOMINATOR_RE.finditer(raw_lower)]
    for lbm in re.finditer(
        r"\b(?:tier|clause|cl\.?|table|section|part|level|phase|stage)\s+(\d+(?:\.\d+)?)\b",
        raw_lower,
    ):
        denom_spans.append((lbm.start(1), lbm.end(1)))
    for fm in _SCORE_PAIR_RE.finditer(raw_lower):
        denom_spans.append((fm.start(2), fm.end(2)))
    for ftm in _FROM_TO_BASELINE_RE.finditer(raw_lower):
        denom_spans.append((ftm.start(1), ftm.end(1)))
    for iom in _INSTEAD_OF_NUM_RE.finditer(raw_lower):
        denom_spans.append((iom.start(1), iom.end(1)))
    for qi, q in enumerate(quantities):
        if any(ds <= q.start <= de for ds, de in denom_spans):
            used_qty_idx.add(qi)

    # Skip rule-threshold quote numbers inside general lookup/numeric policy questions
    has_personal_scenario = bool(
        re.search(
            r"\b(?:my|i\s+have|i\s+got|i\s+scored|i\s+am|with\s+(?:a\s+)?\d|with\s+[a-z]+\s+\d|scored|obtains|pays|earns?|applicant\s+with|staff\s+member\s+has|employee\s+with)\b",
            raw_lower,
        )
    )
    if not has_personal_scenario:
        for qi, q in enumerate(quantities):
            pre = raw_lower[max(0, q.start - 26) : q.start]
            if re.search(
                r"\b(?:exceeds?|exceeding|more\s+than|greater\s+than|strictly\s+above|below|less\s+than|fewer\s+than|within|beyond)\s*(?:by\s*)?$",
                pre,
            ):
                used_qty_idx.add(qi)

    if not _SCENARIO_CUE_RE.search(raw_text):
        return facts, consumed_concept_ids

    sorted_matches = sorted(matches, key=lambda m: m.start_token)

    # Collect goal-relevant body predicates from KB rules for matched outcome concepts (disambiguates shared surfaces)
    outcome_body_preds: set[str] = set()
    if kb is not None:
        for om in sorted_matches:
            for ocid in om.concept_ids:
                opred = _concept_predicate(ocid, ontology)
                for r in kb.query_rules(head_predicate=opred):
                    for lit in r.body:
                        atom = getattr(lit, "atom", None)
                        if atom is not None:
                            outcome_body_preds.add(atom.predicate)

    # Disambiguate shared concept surfaces via KB dependency before extraction
    for m_idx, m in enumerate(sorted_matches):
        cid = m.concept_ids[0]
        if len(m.concept_ids) > 1 and outcome_body_preds:
            for alt_cid in m.concept_ids:
                if _concept_predicate(alt_cid, ontology) in outcome_body_preds:
                    cid = alt_cid
                    break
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

        # Enum attribute fact when surface matches known rule-bound enum values (or fallback synonyms)
        if val_type == "enum" and concept is not None and concept.askable:
            kb_enum_vals: list[str] = []
            if kb is not None:
                for rule in kb.rules.values():
                    for lit in rule.body:
                        atom = getattr(lit, "atom", None)
                        if atom and atom.predicate == pred and len(atom.args) >= 2:
                            v = getattr(atom.args[-1], "value", None)
                            if isinstance(v, str) and v.lower() not in kb_enum_vals:
                                kb_enum_vals.append(v.lower())
                for kf in kb.query_facts(predicate=pred):
                    if len(kf.args) >= 2:
                        kv = getattr(kf.args[-1], "value", None)
                        if isinstance(kv, str) and kv.lower() not in kb_enum_vals:
                            kb_enum_vals.append(kv.lower())
            enum_candidates = list(kb_enum_vals)
            if not enum_candidates:
                label_words = set(re.findall(r"[a-z0-9_]+", concept.label.lower()))
                for syn in concept.synonyms:
                    for w in re.findall(r"[a-z0-9_]+", syn.lower()):
                        if w not in label_words and w not in enum_candidates:
                            enum_candidates.append(w)
            span_toks = set(tokens[max(0, m.start_token - 1) : min(len(tokens), m.end_token + 2)])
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

        # If a concept is an outcome/question target in the final interrogative clause (e.g. 'is tuition waived 100%?'), do not bind it as a premise fact
        q_split_tok = 0
        q_sp_pos = max(raw_lower.rfind(". "), raw_lower.rfind("— "), raw_lower.rfind(", "))
        if q_sp_pos >= 0 and raw_lower[q_sp_pos + 2 :].lstrip().startswith(
            ("is ", "are ", "can ", "could ", "may ", "does ", "do ", "will ", "what ", "which ", "how ")
        ):
            q_split_tok = len(normalize_question(raw_text[: q_sp_pos + 1]).tokens)
        if not (concept is not None and concept.askable) or (
            concept is not None
            and not concept.parents
            and q_split_tok > 0
            and m.start_token >= q_split_tok
            and kb is not None
            and bool(kb.query_rules(head_predicate=pred))
        ):
            pass
        # Numeric / currency / duration concepts: only askable concepts bind as user scenario facts
        if (
            val_type in {"numeric", "currency", "duration"}
            and (concept is None or concept.askable)
            and not (
                q_split_tok > 0
                and m.start_token >= q_split_tok
                and kb is not None
                and bool(kb.query_rules(head_predicate=pred))
            )
        ):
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
                if q.is_ordinal and (
                    val_type != "numeric" or (concept is not None and concept.unit is not None)
                ):
                    continue
                if val_type == "currency" and q.canonical_unit is None and q.raw.isalpha():
                    continue
                if (
                    concept is not None
                    and concept.unit in {"INR", "%", "days", "hours", "months"}
                    and q.canonical_unit is not None
                    and q.canonical_unit != concept.unit
                ):
                    continue
                if (concept is None or concept.unit is None) and q.canonical_unit in {
                    "INR",
                    "%",
                    "days",
                    "hours",
                    "months",
                }:
                    # Prefer another concept in the question that explicitly expects q's unit
                    unit_match_elsewhere = any(
                        idx_o != m_idx
                        and ontology is not None
                        and om.concept_ids[0] in ontology.concepts
                        and ontology.concepts[om.concept_ids[0]].unit == q.canonical_unit
                        for idx_o, om in enumerate(sorted_matches)
                        if om.concept_ids
                    )
                    if unit_match_elsewhere:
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
                                o_end = (
                                    raw_tok_starts[om.end_token - 1] + len(tokens[om.end_token - 1])
                                    if om.end_token - 1 < len(raw_tok_starts)
                                    else o_start
                                )
                                o_seg_pen = (
                                    40 if _segment_id(q.start) != _segment_id(o_start) else 0
                                )
                                o_dist = min(
                                    abs(q.start - o_start),
                                    abs(q.end - o_start),
                                    abs(q.start - o_end),
                                )
                                if o_dist + o_seg_pen + 3 < cand_score:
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

    # Recover askable enum facts when longest-match trie scanning split an enum value from its concept noun
    if kb is not None and ontology is not None:
        existing_preds = {f.predicate for f in facts}
        for cid, concept in ontology.concepts.items():
            if not concept.askable or concept.value_type != "enum":
                continue
            pred = _concept_predicate(cid, ontology)
            if pred in existing_preds or cid in consumed_concept_ids:
                continue
            enum_vals: list[str] = []
            for rule in kb.rules.values():
                for lit in rule.body:
                    atom = getattr(lit, "atom", None)
                    if atom and atom.predicate == pred and len(atom.args) >= 2:
                        val = getattr(atom.args[-1], "value", None)
                        if isinstance(val, str) and val.lower() not in enum_vals:
                            enum_vals.append(val.lower())
            if not enum_vals:
                continue
            noun_toks = {
                w
                for src in [concept.label, *concept.synonyms]
                for w in re.findall(r"[a-z]{3,}", src.lower())
                if w not in enum_vals
            }
            if not noun_toks:
                continue
            for idx, tok in enumerate(tokens):
                if tok in enum_vals:
                    neighbors = [
                        tokens[j]
                        for j in range(max(0, idx - 1), min(len(tokens), idx + 2))
                        if j != idx
                    ]
                    if any(nb in noun_toks for nb in neighbors):
                        facts.append(
                            Fact(
                                id=f"sf_{pred}_{len(facts) + 1}",
                                predicate=pred,
                                args=[Atom(subject), Atom(tok)],
                                truth="true",
                                origin="user",
                            )
                        )
                        consumed_concept_ids.add(cid)
                        existing_preds.add(pred)
                        break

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
    # Bridge induced metric synonyms sharing non-unit domain stem across clauses (e.g. 'tenure' <-> 'tenure_bracket')
    _GENERIC_UNIT_WORDS = frozenset(
        {"marks", "days", "hours", "months", "years", "score", "amount", "fees", "fine", "percent"}
    )
    if kb is not None and ontology is not None and provided_facts:
        present_preds = {f.predicate for f in provided_facts}
        mirrored: list[Fact] = []
        for pf in provided_facts:
            if pf.predicate == "student" or len(pf.args) != 2 or not isinstance(pf.args[1], NumTerm):
                continue
            p_words = [
                w
                for w in pf.predicate.split("_")
                if len(w) >= 4 and w not in _GENERIC_UNIT_WORDS
            ]
            if not p_words:
                continue
            p_unit = pf.args[1].unit
            for ocid, oc in ontology.concepts.items():
                if not oc.askable or oc.value_type not in {"numeric", "currency", "duration"}:
                    continue
                opred = oc.predicate or ocid
                if opred in present_preds:
                    continue
                if oc.unit and p_unit and oc.unit != p_unit:
                    continue
                o_words = [
                    w
                    for w in opred.split("_")
                    if len(w) >= 4 and w not in _GENERIC_UNIT_WORDS
                ]
                if not o_words:
                    continue
                if set(p_words).issubset(set(o_words)) or set(o_words).issubset(set(p_words)):
                    present_preds.add(opred)
                    mirrored.append(
                        Fact(
                            id=f"sf_{opred}_{len(provided_facts) + len(mirrored) + 1}",
                            predicate=opred,
                            args=[Atom(subject), pf.args[1]],
                            truth="true",
                            origin="user",
                        )
                    )
        if mirrored:
            provided_facts = [*provided_facts, *mirrored]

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
    if (
        ontology is not None
        and "tier 2" in norm.normalized
        and "tier 1" not in norm.normalized
        and "renew_tier_2" in ontology.concepts
    ):
        non_entity_cids = [
            "renew_tier_2" if c == "renew_tier_1" else c for c in non_entity_cids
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
        asked_units = {
            u
            for u, kw in (
                ("days", r"\bdays?\b"),
                ("hours", r"\bhours?\b"),
                ("months", r"\bmonths?\b"),
                ("years", r"\byears?\b"),
                ("inr", r"\b(?:inr|rupees?|fee|fees|fine|amount|tuition|scholarship)\b"),
                ("%", r"\b(?:percent|percentage|%)\b"),
            )
            if re.search(kw, norm.normalized)
        }

        # Prefer concepts occurring in the final interrogative clause over earlier premise context
        q_split_idx = max(
            question_text.rfind(". "), question_text.rfind("— "), question_text.rfind("? ")
        )
        last_clause_tok = 0
        if q_split_idx >= 0 and q_split_idx < len(question_text) - 3:
            last_clause_tok = len(normalize_question(question_text[: q_split_idx + 1]).tokens)

        def _outcome_sort_key(cid: str) -> tuple[int, int, int, int, int]:
            c = ontology.concepts.get(cid)
            is_ask = 1 if (c is not None and c.askable) else 0
            num_pref = 0
            unit_pref = 0
            if top_intent.intent == "numeric" and c is not None:
                if c.value_type in {"numeric", "currency", "duration"}:
                    num_pref = -1
                c_unit = (c.unit or "").lower()
                if c_unit and c_unit in asked_units:
                    unit_pref = -1
            elif top_intent.intent == "yes_no_eligibility" and c is not None and c.value_type in {"enum", "boolean"}:
                num_pref = -1
            m_obj = match_by_cid.get(cid)
            in_final_q = (
                -1
                if (last_clause_tok > 0 and m_obj and m_obj.start_token >= last_clause_tok)
                else 0
            )
            span_len = (m_obj.end_token - m_obj.start_token) if m_obj else 1
            return (in_final_q, unit_pref, num_pref, is_ask, -span_len)

        outcome_cids.sort(key=_outcome_sort_key)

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

    def _max_rule_overlap(head_pred: str) -> int:
        if kb is None or not provided_facts:
            return 0
        prov_preds = {f.predicate for f in provided_facts if f.predicate != "student"}
        best_ov = 0
        for r in kb.query_rules(head_predicate=head_pred):
            b_preds = {
                lit.atom.predicate
                for lit in r.body
                if isinstance(lit, (PosLiteral, NegLiteral)) and lit.atom.predicate != "student"
            }
            if b_preds:
                best_ov = max(best_ov, len(b_preds & prov_preds))
        return best_ov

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
        if target_predicate is None and goal is not None and kb is not None:
            prov_p = {f.predicate for f in provided_facts}
            cand_targets: list[str] = []
            for kr in kb.query_rules(head_predicate=goal.predicate):
                for kl in kr.body:
                    ka = getattr(kl, "atom", None)
                    if ka is None or ka.predicate in prov_p or ka.predicate == "student":
                        continue
                    kc = ontology.concepts.get(ka.predicate) if ontology else None
                    if (
                        kc is not None
                        and kc.askable
                        and kc.value_type in {"numeric", "currency", "duration"}
                        and ka.predicate not in cand_targets
                    ):
                        cand_targets.append(ka.predicate)
            if len(cand_targets) == 1:
                target_predicate = cand_targets[0]
    elif outcome_cids:
        g_cid = outcome_cids[0]
        g_pred = _concept_predicate(g_cid, ontology)
        inferred_override: PredicateAtom | None = None
        if (
            kb is not None
            and mode == "what_if"
            and len({f.predicate for f in provided_facts if f.predicate != "student"}) >= 2
            and not re.search(
                r"\b(?:how much|what\s+(?:is\s+the\s+)?(?:amount|fine|fee|penalty))\b",
                norm.normalized,
            )
        ):
            cand_inf = _infer_goal_from_kb()
            if cand_inf is not None and _max_rule_overlap(cand_inf.predicate) > _max_rule_overlap(
                g_pred
            ):
                inferred_override = cand_inf
        if inferred_override is not None:
            goal = inferred_override
        else:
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

    def _has_kb_mention(pred_name: str) -> bool:
        if kb is None:
            return True
        if kb.query_facts(predicate=pred_name) or kb.query_rules(head_predicate=pred_name):
            return True
        return any(
            isinstance(lit, (PosLiteral, NegLiteral)) and lit.atom.predicate == pred_name
            for r in kb.rules.values()
            for lit in r.body
        )

    if (
        goal is not None
        and kb is not None
        and len(goal.args) >= 2
        and isinstance(goal.args[1], VarTerm)
    ):
        for t_slug, t_pat in (("tier_1", r"\btier\s*1\b"), ("tier_2", r"\btier\s*2\b")):
            if re.search(t_pat, norm.normalized) and any(
                len(r.head.args) >= 2
                and getattr(r.head.args[1], "value", None) == t_slug
                for r in kb.query_rules(head_predicate=goal.predicate)
            ):
                goal = PredicateAtom(
                    predicate=goal.predicate,
                    args=[goal.args[0], Atom(t_slug), *goal.args[2:]],
                )
                break

    if (
        (goal is None or not _has_kb_mention(goal.predicate))
        and "unmapped_qualifier" not in missing_slots
        and "unmapped_wh_target" not in missing_slots
    ):
        generic_hit = _match_generic_kb_goal(norm.tokens, question_text, kb, subject=subject)
        if generic_hit is not None:
            goal, _g_pred, extra_matches = generic_hit
            all_matches = [*all_matches, *extra_matches]
            missing_slots = [s for s in missing_slots if s != "concept"]
            ambiguous = False
        elif goal is None and "concept" not in missing_slots:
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
