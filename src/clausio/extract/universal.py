"""Domain-agnostic Universal Clause Compiler (zero NLP, zero RAG, zero per-document patterns)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Literal, cast

from clausio.extract.numeric import (
    ParsedNumber,
    ParsedRange,
    extract_numbers,
    extract_ranges,
    parse_comparator_phrase,
)
from clausio.ingest.structure import Clause
from clausio.kb.dsl import format_rule
from clausio.kb.ontology import Ontology
from clausio.kb.schema import (
    Atom,
    BetweenLiteral,
    BodyLiteral,
    CompareLiteral,
    Fact,
    NegLiteral,
    Num,
    PosLiteral,
    PredicateAtom,
    Provenance,
    Rule,
    Str,
    Var,
    VarTerm,
)

# ---------- Normative Grammar Patterns (purely structural, domain-independent) ----------

_DEF_MEANS_RE = re.compile(
    r"""^\s*['"\u2018\u201c]?([A-Za-z][A-Za-z0-9\s/\-]{1,48})['"\u2019\u201d]?\s+(?:means|is\s+defined\s+as|refers\s+to)\s+(.+?)\.?$""",
    re.IGNORECASE,
)

_CLAUSE_REF_LINK_RE = re.compile(
    r"\b(?P<rel>notwithstanding|subject\s+to|as\s+per|in\s+accordance\s+with|in\s+addition\s+to|except\s+(?:as\s+provided\s+in|under))\s+"
    r"(?:Clauses?|Sections?|Rules?|Regulations?)\s+(?P<cid>\d+(?:\.\d+)*(?:\([a-z0-9]+\))?)",
    re.IGNORECASE,
)

_STRICT_MODIFIER_RE = re.compile(
    r"\b(?:under\s+no\s+circumstances|strictly\s+prohibited|strictly\s+forbidden|in\s+no\s+event|never\s+permitted)\b",
    re.IGNORECASE,
)

_NEG_OUTCOME_RE = re.compile(
    r"\b(?:shall\s+not\s+be\s+eligible|shall\s+not\s+be\s+permitted|shall\s+not\b|must\s+not\b|may\s+not\b|should\s+not\b|"
    r"is\s+not\s+eligible|are\s+not\s+eligible|is\s+ineligible|are\s+ineligible|ineligible|"
    r"is\s+not\s+permitted|are\s+not\s+permitted|is\s+prohibited|are\s+prohibited|is\s+forbidden|"
    r"are\s+forbidden|shall\s+forfeit|forfeits|disqualified|barred|cannot|rejected|revoked|suspended)\b",
    re.IGNORECASE,
)

_POS_OUTCOME_RE = re.compile(
    r"\b(?:shall\s+be\s+eligible|is\s+eligible|are\s+eligible|is\s+entitled\s+to|are\s+entitled\s+to|"
    r"qualifies\s+for|qualify\s+for|may\s+register|may\s+apply|may\s+borrow|may\s+sit|may\s+appear|"
    r"may\s+renew|may\s+access|may\b|is\s+permitted|are\s+permitted|is\s+approved|is\s+waived|"
    r"shall\s+receive|receives|must\b|shall\b|is\s+required\s+to|are\s+required\s+to|"
    r"incurs?|attracts?|escalates?\s+to|classified\s+(?:as|into)|assigned\s+(?:according|as)|"
    r"obtain|maintain|achieve|complete)\b",
    re.IGNORECASE,
)

_COND_SPLIT_RE = re.compile(
    r"\b(?:provided\s+that|in\s+case\s+of|subject\s+to\s+the\s+condition\s+that|if|when|where|unless|"
    r"who\s+(?:has|have)|whose|within\s+\d+|between\s+\d+)\b",
    re.IGNORECASE,
)

_METRIC_CMP_RE = re.compile(
    r"(?i)(?:\b(?P<metric>[A-Za-z][A-Za-z0-9\s/\-]{1,48}?)\s+(?:is|are|of|reaches|falls)?\s*)?"
    r"(?P<cmp>greater\s+than\s+or\s+equal\s+to|less\s+than\s+or\s+equal\s+to|"
    r"at\s+least|not\s+less\s+than|minimum\s+of|at\s+most|not\s+more\s+than|no\s+more\s+than|"
    r"does\s+not\s+exceed|do\s+not\s+exceed|not\s+exceed(?:ing|s)?|up\s+to|"
    r"strictly\s+below|below|less\s+than|fewer\s+than|under|"
    r"strictly\s+above|above|more\s+than|greater\s+than|exceeding|exceeds|exceed|over|>=|<=|>|<|==)\s+"
    r"(?:(?:INR|Rs\.?|\$)\s*)?(?P<val>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>%|percent(?:age)?|marks?|points?|credits?|days?|hours?|hrs?|weeks?|months?|years?|pages?|inr|rs\.?|lakhs?|crores?|kg)?(?:(?=\s|[.,;!?)]|$)|\b)"
)

_POSTFIX_CMP_RE = re.compile(
    r"(?i)(?:\b(?P<metric>[A-Za-z][A-Za-z0-9\s/\-]{1,36}?)\s+(?:of|is|are)?\s*)?"
    r"(?:(?:INR|Rs\.?|\$)\s*)?(?P<val>\d[\d,]*(?:\.\d+)?)\s*"
    r"(?P<unit>%|percent(?:age)?|marks?|points?|credits?|days?|hours?|hrs?|weeks?|months?|years?|pages?|inr|rs\.?|lakhs?|crores?)?\s+"
    r"(?P<tail>or\s+(?:more|above|higher|greater)|or\s+(?:less|below|lower|fewer))\b"
)

_WITHIN_DEADLINE_RE = re.compile(
    r"(?i)\b(?:within|not\s+later\s+than|no\s+later\s+than|at\s+most)\s+"
    r"(?P<num>\d+(?:\.\d+)?)\s+(?:(?:working|calendar|business)\s+)?(?P<unit>days?|hours?|hrs?|weeks?|months?|years?)\b"
    r"(?:\s+(?:of|from|after)\s+(?P<anchor>[A-Za-z0-9\s\-]{2,40}))?"
)

_PCT_OF_RE = re.compile(
    r"(?i)\b(?P<pct>\d+(?:\.\d+)?)\s*(?:%|percent)\s+of\s+(?:the\s+)?(?P<base>[A-Za-z][A-Za-z0-9\s\-]{2,40})"
)

_ENUM_ITEM_RE = re.compile(r"(?:\(([a-z0-9]+)\)\s*)")

_KV_CLAUSE_RE = re.compile(r"^([A-Za-z][A-Za-z0-9 /\-&()]{1,48}):\s+(.+)$")

_STOPWORDS = {
    "the",
    "a",
    "an",
    "of",
    "for",
    "in",
    "to",
    "on",
    "at",
    "by",
    "with",
    "as",
    "from",
    "or",
    "and",
    "whose",
    "who",
    "which",
    "that",
    "their",
    "his",
    "her",
    "its",
    "any",
    "all",
    "each",
    "such",
    "this",
    "be",
    "is",
    "are",
    "was",
    "were",
    "shall",
    "must",
    "may",
    "not",
    "only",
    "actual",
    "total",
    "minimum",
    "maximum",
}


@dataclass
class CompiledRuleDraft:
    """Intermediate output from universal clause compilation."""

    rules: list[Rule]
    facts: list[Fact]
    confidence: float
    pattern_id: str


def slugify_phrase(text: str, *, max_words: int = 5) -> str:
    """Convert natural phrase into a clean deterministic snake_case predicate identifier."""
    tokens = re.findall(r"[a-z0-9]+", text.lower())
    filtered = [t for t in tokens if t not in _STOPWORDS] or tokens
    slug = "_".join(filtered[:max_words])
    if not slug or slug[0].isdigit():
        slug = f"p_{slug}" if slug else "policy_item"
    return slug


def _canon_unit(raw: str | None) -> str | None:
    if not raw:
        return None
    u = raw.strip().lower().rstrip(".")
    mapping = {
        "percent": "%",
        "percentage": "%",
        "%": "%",
        "inr": "INR",
        "rs": "INR",
        "hr": "hours",
        "hrs": "hours",
        "hour": "hours",
        "hours": "hours",
        "day": "days",
        "days": "days",
        "week": "weeks",
        "weeks": "weeks",
        "month": "months",
        "months": "months",
        "year": "years",
        "years": "years",
        "mark": "marks",
        "marks": "marks",
        "credit": "credits",
        "credits": "credits",
        "page": "pages",
        "pages": "pages",
    }
    return mapping.get(u, raw.strip())


def _canonical_metric_name(raw: str, ontology: Ontology | None) -> str:
    """Resolve metric phrase via active Ontology synonyms if available, else induce clean snake_case."""
    cleaned = raw.strip()
    if re.search(r"\bwhose\b", cleaned, flags=re.I):
        cleaned = re.split(r"\bwhose\b", cleaned, maxsplit=1, flags=re.I)[-1].strip()
    cleaned = re.sub(
        r"^(?:under\s+no\s+circumstances\s+shall\s+)?(?:any|an|a|the)?\s*"
        r"(?:full-time\s+|part-time\s+|undergraduate\s+|postgraduate\s+)?"
        r"(?:employees?|staff\s+members?|applicants?|borrowers?|students?|candidates?|users?|members?)\s+"
        r"(?:with|who\s+has|who\s+have|whose)?\s*",
        "",
        cleaned,
        flags=re.I,
    )
    cleaned = re.sub(
        r"^(?:actual|minimum|maximum|total|net|gross)\s+", "", cleaned.strip(), flags=re.I
    )
    if ontology is not None:
        cids = ontology.resolve_synonym(cleaned)
        if not cids:
            parts = cleaned.split()
            if len(parts) > 2:
                cids = ontology.resolve_synonym(" ".join(parts[-2:]))
        if cids and cids[0] in ontology.concepts:
            c = ontology.concepts[cids[0]]
            return c.predicate or c.id
    return slugify_phrase(cleaned, max_words=4)


def _extract_outcome_predicate(sent: str, neg: bool) -> tuple[str, str]:
    """Derive a clean outcome predicate and outcome atom ('yes'|'no'|domain_val) from a normative sentence."""
    # Check consequence phrases (fee, penalty, fine, suspension, forfeiture, cancellation, escalation)
    cons_m = re.search(
        r"\b(?:requires?|incurs?|attracts?|subject\s+to|pays?|charged|escalates?\s+to|classified\s+as)\s+(?:a\s+|an\s+|flat\s+)?([A-Za-z][A-Za-z0-9\s\-]{2,36}?(?:fee|fine|penalty|surcharge|interest|deposit|offence|level))\b",
        sent,
        re.IGNORECASE,
    )
    if cons_m:
        return slugify_phrase(cons_m.group(1), max_words=4), "applicable"

    elig_m = re.search(
        r"\b(?:eligible|ineligible|entitled|qualifies?)\s+(?:to\s+(?:appear\s+in|sit\s+for|apply\s+for|take|renew|receive|use)\s+|for\s+)?([A-Za-z][A-Za-z0-9\s\-]{2,38})",
        sent,
        re.IGNORECASE,
    )
    if elig_m:
        tail = re.split(
            r"\b(?:if|when|unless|provided|where|except|notwithstanding)\b",
            elig_m.group(1),
            maxsplit=1,
            flags=re.I,
        )[0]
        pred_core = slugify_phrase(tail, max_words=3)
        if pred_core == "policy_item":
            pred_core = "eligibility"
        else:
            pred_core = f"{pred_core}_eligible" if not pred_core.endswith("eligible") else pred_core
        return pred_core, ("no" if neg else "yes")

    # Max / borrow / limit outcome ("may register for up to N credits", "may borrow up to N books")
    cap_m = re.search(
        r"\bmay\s+(?:register\s+for|borrow|hold|carry|claim|take)\s+(?:up\s+to|a\s+maximum\s+of)\s+\d+(?:\.\d+)?\s+([A-Za-z]+)",
        sent,
        re.IGNORECASE,
    )
    if cap_m:
        item_word = slugify_phrase(cap_m.group(1), max_words=2)
        return f"max_{item_word}", "applicable"

    # Generic modal action
    if "under no circumstances" in sent.lower() or "in no event" in sent.lower():
        perm_m = re.search(
            r"\bbe\s+(?:permitted|allowed|eligible|entitled)\s+(?:to\s+|for\s+)?([A-Za-z][A-Za-z0-9\s\-]{2,40})",
            sent,
            re.IGNORECASE,
        )
        if perm_m:
            act_slug = slugify_phrase(perm_m.group(1), max_words=4)
            if act_slug and act_slug != "policy_item":
                return act_slug, "no"

    modal_pos = _NEG_OUTCOME_RE.search(sent) if neg else _POS_OUTCOME_RE.search(sent)
    if modal_pos:
        after = sent[modal_pos.end() :].strip()
        after_head = re.split(
            r"[.;]|\b(?:if|when|unless|provided|where|except)\b",
            after,
            maxsplit=1,
            flags=re.I,
        )[0]
        act_slug = slugify_phrase(after_head, max_words=3)
        if act_slug and act_slug != "policy_item":
            return act_slug, ("no" if neg else "yes")

    return "policy_outcome", ("no" if neg else "yes")


def _extract_conditions_from_text(
    cond_text: str,
    ontology: Ontology | None,
) -> list[BodyLiteral]:
    """Parse conjunctive numeric, range, comparison, and boolean literals from condition text."""
    body: list[BodyLiteral] = []
    seen_preds: set[str] = set()

    # Protect "between X and Y" before splitting on "and"
    ranges: list[ParsedRange] = extract_ranges(cond_text)
    masked = cond_text
    for idx, rng in enumerate(ranges):
        masked = masked.replace(rng.raw, f"__RANGE_{idx}__", 1)

    parts = [
        p.strip()
        for p in re.split(r"\s*,\s*and\s+|\s+and\s+|;\s*", masked, flags=re.I)
        if p.strip()
    ]
    var_counter = 0
    last_metric: str | None = None
    metric_vars: dict[str, str] = {}

    for part in parts:
        # Expand range placeholder
        rng_m = re.search(r"__RANGE_(\d+)__", part)
        if rng_m:
            r_obj = ranges[int(rng_m.group(1))]
            prefix = part[: rng_m.start()].strip()
            metric_raw = re.split(
                r"\b(?:is|are|falls|between|from|with|whose)\b", prefix, flags=re.I
            )[0].strip()
            metric_name = _canonical_metric_name(metric_raw or (last_metric or "value"), ontology)
            last_metric = metric_name
            if metric_name in metric_vars:
                vname = metric_vars[metric_name]
            else:
                var_counter += 1
                vname = f"V{var_counter}"
                metric_vars[metric_name] = vname
                body.append(
                    PosLiteral(
                        atom=PredicateAtom(predicate=metric_name, args=[Var("S"), Var(vname)])
                    )
                )
                seen_preds.add(metric_name)
            body.append(
                BetweenLiteral(
                    value=Var(vname),
                    low=Num(r_obj.low, _canon_unit(r_obj.unit)),
                    high=Num(r_obj.high, _canon_unit(r_obj.unit)),
                )
            )
            continue

        # Check explicit metric comparator ("attendance is at least 75%", "and strictly below 75%")
        cm = _METRIC_CMP_RE.search(part)
        if cm:
            m_raw = (cm.group("metric") or "").strip()
            if m_raw.lower() in {
                "",
                "is",
                "are",
                "and",
                "or",
                "with",
                "of",
                "whose",
                "who",
                "it",
                "income",
                "does not",
                "do not",
            }:
                metric_name = (
                    _canonical_metric_name(m_raw, ontology)
                    if m_raw.lower() == "income"
                    else (last_metric or _canonical_metric_name(m_raw or "value", ontology))
                )
            else:
                metric_name = _canonical_metric_name(m_raw, ontology)
            op = parse_comparator_phrase(cm.group("cmp")) or "=="
            val_raw = float(cm.group("val").replace(",", ""))
            unit = _canon_unit(cm.group("unit"))
            if unit and cm.group("unit") and cm.group("unit").lower().startswith("lakh"):
                val_raw *= 100_000.0
                unit = "INR"
            elif unit and cm.group("unit") and cm.group("unit").lower().startswith("crore"):
                val_raw *= 10_000_000.0
                unit = "INR"
            last_metric = metric_name
            if metric_name in metric_vars:
                vname = metric_vars[metric_name]
            else:
                var_counter += 1
                vname = f"V{var_counter}"
                metric_vars[metric_name] = vname
                body.append(
                    PosLiteral(
                        atom=PredicateAtom(predicate=metric_name, args=[Var("S"), Var(vname)])
                    )
                )
                seen_preds.add(metric_name)
            body.append(
                CompareLiteral(
                    op=cast(Literal["<", "<=", ">", ">=", "==", "!="], op),
                    left=Var(vname),
                    right=Num(val_raw, unit),
                )
            )
            continue

        # Postfix comparator ("40% or more", "5 marks or higher")
        pm = _POSTFIX_CMP_RE.search(part)
        if pm:
            m_raw = (pm.group("metric") or "").strip()
            metric_name = _canonical_metric_name(m_raw or (last_metric or "value"), ontology)
            tail = pm.group("tail").lower()
            op_pf: Literal["<", "<=", ">", ">=", "==", "!="] = (
                ">=" if any(w in tail for w in ("more", "above", "higher", "greater")) else "<="
            )
            val_raw = float(pm.group("val").replace(",", ""))
            unit = _canon_unit(pm.group("unit"))
            last_metric = metric_name
            if metric_name in metric_vars:
                vname = metric_vars[metric_name]
            else:
                var_counter += 1
                vname = f"V{var_counter}"
                metric_vars[metric_name] = vname
                body.append(
                    PosLiteral(
                        atom=PredicateAtom(predicate=metric_name, args=[Var("S"), Var(vname)])
                    )
                )
                seen_preds.add(metric_name)
            body.append(CompareLiteral(op=op_pf, left=Var(vname), right=Num(val_raw, unit)))
            continue

        # Duration/deadline inside condition ("within 7 days")
        wm = _WITHIN_DEADLINE_RE.search(part)
        if wm:
            d_val = float(wm.group("num"))
            d_unit = _canon_unit(wm.group("unit"))
            pred_d = _canonical_metric_name(wm.group("anchor") or "elapsed_time", ontology)
            last_metric = pred_d
            if pred_d in metric_vars:
                vname = metric_vars[pred_d]
            else:
                var_counter += 1
                vname = f"V{var_counter}"
                metric_vars[pred_d] = vname
                body.append(
                    PosLiteral(atom=PredicateAtom(predicate=pred_d, args=[Var("S"), Var(vname)]))
                )
                seen_preds.add(pred_d)
            body.append(CompareLiteral(op="<=", left=Var(vname), right=Num(d_val, d_unit)))
            continue

        # Boolean or negated condition clause ("medical leave is approved", "no active backlogs", "unless exempted")
        is_neg = bool(
            re.search(
                r"\b(?:not|no|without|fails\s+to|lacks|missing|unapproved|unless)\b", part, re.I
            )
        )
        cleaned = re.sub(
            r"\b(?:if|when|where|unless|provided\s+that|in\s+case\s+of|not|no|without|has|have|is|are|the|a|an|student|applicant|employee|member|user)\b",
            " ",
            part,
            flags=re.I,
        )
        cond_slug = _canonical_metric_name(cleaned, ontology)
        if cond_slug and cond_slug not in {"policy_item", "item"} and cond_slug not in seen_preds:
            seen_preds.add(cond_slug)
            ont_concept = ontology.concepts.get(cond_slug) if ontology is not None else None
            if ont_concept is not None and ont_concept.value_type != "boolean":
                var_counter += 1
                vname = f"V{var_counter}"
                metric_vars[cond_slug] = vname
                atom = PredicateAtom(predicate=cond_slug, args=[Var("S"), Var(vname)])
            else:
                atom = PredicateAtom(predicate=cond_slug, args=[Var("S")])
            body.append(NegLiteral(atom=atom) if is_neg else PosLiteral(atom=atom))

    return body


def _split_disjunction_branches(sent: str) -> list[str]:
    """Split explicit enumerated or 'either ... or ...' alternatives into separate clauses."""
    # Enumerated list like "(a) foo; (b) bar; (c) baz"
    enum_matches = list(_ENUM_ITEM_RE.finditer(sent))
    if len(enum_matches) >= 2:
        prefix = sent[: enum_matches[0].start()].strip()
        branches: list[str] = []
        for idx, m in enumerate(enum_matches):
            end = enum_matches[idx + 1].start() if idx + 1 < len(enum_matches) else len(sent)
            item_txt = sent[m.end() : end].strip(" ;.")
            if item_txt:
                branches.append(f"{prefix} {item_txt}".strip())
        if len(branches) >= 2:
            return branches

    # "either A or B" (outside numeric ranges)
    either_m = re.search(r"\beither\s+(.{4,80}?)\s+or\s+(.{4,80})(?:\.|$)", sent, re.IGNORECASE)
    if either_m:
        head_prefix = sent[: either_m.start()].strip()
        return [
            f"{head_prefix} {either_m.group(1).strip()}".strip(),
            f"{head_prefix} {either_m.group(2).strip()}".strip(),
        ]
    return [sent]


def compile_universal_clause(
    doc_id: str,
    clause: Clause,
    seq_start: int,
    ontology: Ontology | None = None,
) -> CompiledRuleDraft:
    """Compile a single arbitrary policy clause into structured Facts/Rules with provenance."""
    text = clause.text.strip()
    if len(text) < 4:
        return CompiledRuleDraft(rules=[], facts=[], confidence=0.0, pattern_id="")

    safe_cid = re.sub(r"[^A-Za-z0-9_]", "_", clause.id)
    rules: list[Rule] = []
    facts: list[Fact] = []
    seq = seq_start

    # Split sentence by sentence while preserving clause provenance
    sentences = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if len(s.strip()) >= 4] or [
        text
    ]
    matched_pattern = ""

    for raw_sent in sentences:
        prov = Provenance(doc_id=doc_id, page=clause.page, clause_id=clause.id, span_text=raw_sent)

        # 1. Term definitions: "'X' means Y." / '"X" means Y.'
        if m_def := _DEF_MEANS_RE.match(raw_sent):
            term = slugify_phrase(m_def.group(1), max_words=4)
            defn = m_def.group(2).strip()
            seq += 1
            facts.append(
                Fact(
                    id=f"FU_{doc_id}_{safe_cid}_{seq}",
                    predicate="defined_term",
                    args=[Atom(term), Str(defn)],
                    truth="true",
                    source=prov,
                    confidence=0.95,
                    origin="extracted",
                )
            )
            matched_pattern = matched_pattern or "universal_definition"
            continue

        # 2. Structural cross-reference dependency metadata ("subject to Clause N", "notwithstanding Clause N")
        exc_target: str | None = None
        dep_clauses: list[str] = []
        for xm in _CLAUSE_REF_LINK_RE.finditer(raw_sent):
            rel = xm.group("rel").lower()
            ref_cid = xm.group("cid")
            if "notwithstanding" in rel or "except" in rel:
                exc_target = f"__clause__:{ref_cid}"
            else:
                dep_clauses.append(ref_cid)

        # 3. Direct Percentage-of-Amount Rule ("10% of the principal amount")
        if m_pct := _PCT_OF_RE.search(raw_sent):
            pct_val = float(m_pct.group("pct"))
            base_slug = _canonical_metric_name(m_pct.group("base"), ontology)
            seq += 1
            facts.append(
                Fact(
                    id=f"FU_{doc_id}_{safe_cid}_{seq}",
                    predicate="percentage_rate",
                    args=[
                        Atom(slugify_phrase(raw_sent, max_words=3)),
                        Num(pct_val, "%"),
                        Atom(base_slug),
                    ],
                    truth="true",
                    source=prov,
                    confidence=0.88,
                    origin="extracted",
                )
            )
            matched_pattern = matched_pattern or "universal_percentage_rate"

        # 4. Direct Key: Value metadata ONLY when value is short non-normative scalar;
        # otherwise strip named rule title prefix ("Title Label: Normative sentence...") and compile sentence!
        if m_kv := _KV_CLAUSE_RE.match(raw_sent):
            k_raw, v_raw = m_kv.group(1).strip(), m_kv.group(2).strip().rstrip(".")
            v_has_normative = bool(
                _NEG_OUTCOME_RE.search(v_raw)
                or _POS_OUTCOME_RE.search(v_raw)
                or _COND_SPLIT_RE.search(v_raw)
                or _CLAUSE_REF_LINK_RE.search(v_raw)
                or _STRICT_MODIFIER_RE.search(v_raw)
                or _METRIC_CMP_RE.search(v_raw)
            )
            if not v_has_normative and len(k_raw.split()) <= 7 and 0 < len(v_raw) <= 120:
                seq += 1
                facts.append(
                    Fact(
                        id=f"FU_{doc_id}_{safe_cid}_{seq}",
                        predicate="document_property",
                        args=[Atom(slugify_phrase(k_raw, max_words=6)), Str(v_raw)],
                        truth="true",
                        source=prov,
                        confidence=0.92,
                        origin="extracted",
                    )
                )
                matched_pattern = matched_pattern or "universal_kv"
                continue
            # Strip rule title prefix and re-check cross-references on the body sentence
            raw_sent = m_kv.group(2).strip()
            for xm in _CLAUSE_REF_LINK_RE.finditer(raw_sent):
                rel = xm.group("rel").lower()
                ref_cid = xm.group("cid")
                if "notwithstanding" in rel or "except" in rel:
                    exc_target = f"__clause__:{ref_cid}"
                elif ref_cid not in dep_clauses:
                    dep_clauses.append(ref_cid)

        # 5. Normative Conditional / Modal / Threshold Sentences
        is_strict = bool(_STRICT_MODIFIER_RE.search(raw_sent))
        is_neg = bool(_NEG_OUTCOME_RE.search(raw_sent))
        is_pos = bool(_POS_OUTCOME_RE.search(raw_sent))
        has_cond_kw = (
            bool(_COND_SPLIT_RE.search(raw_sent))
            or bool(_METRIC_CMP_RE.search(raw_sent))
            or bool(_POSTFIX_CMP_RE.search(raw_sent))
            or bool(extract_ranges(raw_sent))
        )
        nums_in_sent: list[ParsedNumber] = extract_numbers(raw_sent)

        # Standalone non-conditional scalar limits & prohibitions: preserve crisp grounded Facts
        simple_limit_m = re.match(
            r"(?i)^(?:minimum|maximum|max|min)\s+.{2,55}?\s+(?:is|are|shall\s+be)\s+\d",
            raw_sent,
        )
        if simple_limit_m and not has_cond_kw and nums_in_sent:
            continue

        has_explicit_cond_or_threshold = (
            bool(_COND_SPLIT_RE.search(raw_sent))
            or bool(_METRIC_CMP_RE.search(raw_sent))
            or bool(_POSTFIX_CMP_RE.search(raw_sent))
            or bool(extract_ranges(raw_sent))
            or bool(_CLAUSE_REF_LINK_RE.search(raw_sent))
        )
        if (
            is_neg
            and not is_strict
            and not has_explicit_cond_or_threshold
            and not [n for n in nums_in_sent if not n.is_ordinal]
        ):
            subj_m = _NEG_OUTCOME_RE.search(raw_sent)
            subj_raw = raw_sent[: subj_m.start()].strip() if subj_m else raw_sent
            subj_slug = slugify_phrase(subj_raw, max_words=6)
            seq += 1
            facts.append(
                Fact(
                    id=f"FU_{doc_id}_{safe_cid}_{seq}",
                    predicate="prohibited_action",
                    args=[Atom(subj_slug), Str(raw_sent)],
                    truth="true",
                    source=prov,
                    confidence=0.90,
                    origin="extracted",
                )
            )
            matched_pattern = matched_pattern or "universal_prohibition"
            continue

        if is_neg or is_pos or has_cond_kw:
            branches = _split_disjunction_branches(raw_sent)
            for branch in branches:
                b_neg = bool(_NEG_OUTCOME_RE.search(branch)) or is_neg or is_strict
                head_pred, outcome_val = _extract_outcome_predicate(branch, b_neg)
                body_lits = _extract_conditions_from_text(branch, ontology)

                # Ensure Datalog range safety: every rule head Var("S") must appear in a PosLiteral
                if body_lits and not any(
                    isinstance(lit, PosLiteral)
                    and any(isinstance(a, VarTerm) and a.name == "S" for a in lit.atom.args)
                    for lit in body_lits
                ):
                    body_lits = [
                        PosLiteral(atom=PredicateAtom(predicate="policy_subject", args=[Var("S")])),
                        *body_lits,
                    ]

                # Extract standalone "within N days" deadline fact if no rule body captured it
                if not body_lits and (wm := _WITHIN_DEADLINE_RE.search(branch)):
                    seq += 1
                    facts.append(
                        Fact(
                            id=f"FU_{doc_id}_{safe_cid}_{seq}",
                            predicate="deadline_limit",
                            args=[
                                Atom(slugify_phrase(wm.group("anchor") or head_pred, max_words=4)),
                                Num(float(wm.group("num")), _canon_unit(wm.group("unit"))),
                            ],
                            truth="true",
                            source=prov,
                            confidence=0.87,
                            origin="extracted",
                        )
                    )
                    matched_pattern = matched_pattern or "universal_deadline"

                # Only emit a Rule when we extracted at least one grounding condition literal!
                if body_lits:
                    # Also emit dependency edge fact for "subject to Clause N" / "as per Clause N"
                    for dep_cid in dep_clauses:
                        seq += 1
                        facts.append(
                            Fact(
                                id=f"FU_{doc_id}_{safe_cid}_{seq}",
                                predicate="depends_on_clause",
                                args=[Atom(head_pred), Atom(dep_cid)],
                                truth="true",
                                source=prov,
                                confidence=0.86,
                                origin="extracted",
                            )
                        )

                    rule_kind: Literal["strict", "defeasible"] = (
                        "strict" if is_strict else "defeasible"
                    )
                    prio = 12 if is_strict else (9 if exc_target is not None else 5)
                    seq += 1
                    rid = f"RU_{doc_id}_{safe_cid}_{seq}"
                    rules.append(
                        Rule(
                            id=rid,
                            head=PredicateAtom(
                                predicate=head_pred,
                                args=[Var("S"), Atom(outcome_val)],
                            ),
                            body=body_lits,
                            priority=prio,
                            exception_of=exc_target,
                            kind=rule_kind,
                            source=prov,
                            origin="extracted",
                        )
                    )
                    matched_pattern = "universal_normative_rule"

            # Emit fee/monetary consequence fact if present alongside normative sentence
            money_nums = [n for n in nums_in_sent if n.unit == "INR"]
            if money_nums and not rules:
                seq += 1
                facts.append(
                    Fact(
                        id=f"FU_{doc_id}_{safe_cid}_{seq}",
                        predicate=slugify_phrase(raw_sent, max_words=3),
                        args=[Num(money_nums[0].value, "INR")],
                        truth="true",
                        source=prov,
                        confidence=0.85,
                        origin="extracted",
                    )
                )
                matched_pattern = matched_pattern or "universal_monetary_fact"

    confidence = 0.88 if rules else (0.85 if facts else 0.0)
    return CompiledRuleDraft(
        rules=rules,
        facts=facts,
        confidence=confidence,
        pattern_id=matched_pattern,
    )


def draft_rule_suggestion(
    doc_id: str, clause: Clause, ontology: Ontology | None = None
) -> tuple[Rule, str]:
    """Generate a deterministic editable Rule DSL draft for an unmatched normative clause."""
    text = clause.text.strip()
    safe_cid = re.sub(r"[^A-Za-z0-9_]", "_", clause.id)
    neg = bool(_NEG_OUTCOME_RE.search(text))
    head_pred, outcome_val = _extract_outcome_predicate(text, neg)
    body = _extract_conditions_from_text(text, ontology)
    if not body:
        topic_slug = slugify_phrase(text, max_words=3)
        body = [PosLiteral(atom=PredicateAtom(predicate=topic_slug, args=[Var("S")]))]

    rule = Rule(
        id=f"R_DRAFT_{doc_id}_{safe_cid}",
        head=PredicateAtom(predicate=head_pred, args=[Var("S"), Atom(outcome_val)]),
        body=body,
        priority=5,
        kind="defeasible",
        source=Provenance(doc_id=doc_id, page=clause.page, clause_id=clause.id, span_text=text),
        origin="manual",
    )
    return rule, format_rule(rule)
