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
from clausio.question.trie import TrieMatch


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
            if cid.startswith("entity:") or cid == "student":
                continue
            p = (
                engine.ontology.concepts[cid].predicate or cid
                if engine.ontology and cid in engine.ontology.concepts
                else cid
            )
            if p not in preds:
                preds.append(p)
    if compiled.goal and compiled.goal.predicate != "student":
        preds = [compiled.goal.predicate, *[p for p in preds if p != compiled.goal.predicate]]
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
    parts = [p.strip() for p in re.split(r"[,;.?—]\s*", q) if p.strip()]
    if parts:
        last = parts[-1]
        if last.startswith(
            ("is ", "are ", "am ", "can ", "could ", "may ", "do ", "does ", "will ", "did ")
        ):
            return True
    return False


_CROSS_DOC_Q_RE = re.compile(
    r"\b(?:which|across|compare|between)\b.*\b(?:policy|policies|documents?|docs?)\b|\bacross\s+(?:all\s+)?(?:documents?|policies)\b",
    re.IGNORECASE,
)
_CROSS_DOC_SYNS: dict[str, tuple[str, ...]] = {
    "penalty": ("penalty", "fine", "offence", "surcharge"),
    "penalties": ("penalty", "fine", "offence", "surcharge"),
    "fine": ("fine", "penalty", "offence"),
    "fines": ("fine", "penalty", "offence"),
    "fee": ("fee", "tuition", "charge", "charges", "processing"),
    "fees": ("fee", "tuition", "charge", "charges", "processing"),
    "charge": ("charge", "charges", "fee", "penalty"),
    "charges": ("charge", "charges", "fee", "penalty"),
    "deadline": ("deadline", "days", "within", "duration"),
    "duration": ("duration", "days", "months", "hours"),
}


def _cross_document_compare(
    compiled: CompiledQuery,
    engine: Engine,
    q_lower: str,
) -> AnswerCard | None:
    """Compare or aggregate numeric rules/facts across >=2 distinct documents."""
    if not _CROSS_DOC_Q_RE.search(q_lower):
        return None
    stop_w = {
        "which",
        "policy",
        "policies",
        "document",
        "documents",
        "docs",
        "doc",
        "across",
        "compare",
        "between",
        "higher",
        "highest",
        "lower",
        "lowest",
        "greater",
        "smaller",
        "more",
        "less",
        "stricter",
        "does",
        "have",
        "what",
        "than",
        "with",
    }
    raw_toks = [w for w in re.findall(r"[a-z]{3,}", q_lower) if w not in stop_w]
    topic_toks: set[str] = set()
    for w in raw_toks:
        topic_toks.add(w)
        topic_toks.update(_CROSS_DOC_SYNS.get(w, ()))
    if not topic_toks:
        return None

    want_min = any(w in q_lower for w in ("lower", "lowest", "smaller", "cheaper", "less", "minimum"))
    by_doc: dict[str, list[tuple[float, str, str, Provenance]]] = {}

    for f in engine.kb.facts.values():
        if not f.source.doc_id or not f.source.clause_id:
            continue
        blob = f"{f.predicate} {f.source.span_text}".lower()
        if not any(t in blob for t in topic_toks):
            continue
        for a in f.args:
            if isinstance(a, NumTerm):
                u_str = f" {a.unit}" if a.unit else ""
                by_doc.setdefault(f.source.doc_id, []).append(
                    (a.value, f"{a.value:g}{u_str}", f"{f.predicate} (Cl. {f.source.clause_id})", f.source)
                )

    for r in engine.kb.rules.values():
        if not r.source.doc_id or not r.source.clause_id:
            continue
        blob = f"{r.head.predicate} {r.source.span_text}".lower()
        if not any(t in blob for t in topic_toks):
            continue
        for a in r.head.args:
            if isinstance(a, NumTerm):
                u_str = f" {a.unit}" if a.unit else ""
                by_doc.setdefault(r.source.doc_id, []).append(
                    (a.value, f"{a.value:g}{u_str}", f"{r.head.predicate} (Cl. {r.source.clause_id})", r.source)
                )

    if len(by_doc) < 2:
        return None

    doc_winners: list[tuple[float, str, str, str, Provenance]] = []
    for doc_id, entries in sorted(by_doc.items()):
        chosen = min(entries, key=lambda x: x[0]) if want_min else max(entries, key=lambda x: x[0])
        doc_winners.append((chosen[0], doc_id, chosen[1], chosen[2], chosen[3]))

    doc_winners.sort(key=lambda x: x[0], reverse=not want_min)
    top_val, top_doc, top_rendered, _top_desc, top_src = doc_winners[0]
    breakdown_parts = [f"{d}: {val_s} ({desc})" for _v, d, val_s, desc, _s in doc_winners]
    summary = f"{top_doc} ({top_rendered}) — across {len(doc_winners)} documents: {'; '.join(breakdown_parts)}"
    all_cits = _dedup_citations([s for _v, _d, _vr, _desc, s in doc_winners])
    pnode = ProofNode(
        goal=f"cross_doc_compare({sorted(topic_toks)[:3]}) = {top_doc} ({top_val:g})",
        status="builtin",
        source=top_src,
    )
    conf = compute_confidence(
        compiled.matched_concepts
        or [
            TrieMatch(
                surface=" ".join(sorted(topic_toks)[:2]),
                concept_ids=["cross_doc_compare"],
                start_token=0,
                end_token=1,
                score=0.95,
                match_type="exact",
            )
        ],
        [pnode],
        engine.kb,
    )
    return AnswerCard(
        verdict="value",
        one_line_answer=render_one_line_answer("comparison", "value", summary),
        step_by_step_reasoning=[
            f"Document '{d}' peak match: {val_s} via {desc}"
            for _v, d, val_s, desc, _s in doc_winners
        ],
        citations=all_cits,
        confidence=conf,
        understood_summary={**compiled.understood_summary, "cross_doc_docs": [d for _, d, _, _, _ in doc_winners]},
        proof_trees=[pnode],
    )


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
            univ_q_toks = {
                w
                for w in re.findall(r"[a-z0-9]{4,}", q_lower)
                if w not in {"what", "when", "where", "which", "does", "must", "shall", "with", "from", "have", "that", "this", "many"}
            }
            univ_span_l = (fact.source.span_text or "").lower()
            univ_ov = (
                sum(1 for w in univ_q_toks if w in univ_span_l) / len(univ_q_toks)
                if univ_q_toks
                else 1.0
            )
            univ_val_nums = set(re.findall(r"-?\d+(?:\.\d+)?", fact.source.span_text or ""))
            has_unmatched_q_num = any(
                (not qt.is_ordinal) and f"{qt.canonical_value:g}" not in univ_val_nums
                for qt in compiled.quantities
            )
            univ_pen = (
                0.20
                if (
                    g_pred == "clause_statement"
                    or compiled.intent in {"what_if", "aggregation", "comparison", "why", "why_not"}
                    or univ_ov < 0.65
                    or has_unmatched_q_num
                )
                else 0.0
            )
            conf = compute_confidence(
                compiled.matched_concepts, [pnode], engine.kb, extra_penalty=univ_pen
            )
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
                    "no"
                    if (compiled.intent == "why_not" or (is_polar_q and asks_perm))
                    else "yes"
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
            v_doc: Literal["yes", "no", "value"] = (
                "no" if compiled.intent == "why_not" else "value"
            )
            return AnswerCard(
                verdict=v_doc,
                one_line_answer=val_rendered,
                step_by_step_reasoning=[step],
                citations=cits,
                confidence=conf,
                understood_summary=compiled.understood_summary,
                proof_trees=[pnode],
            )

    # 2. Aggregation over KB facts/rules (count / sum)
    is_unit_quantity_q = bool(
        re.search(
            r"\bhow\s+many\s+(?:[a-z]+\s+)?(?:hours?|hrs?|days?|weeks?|months?|years?|credits|credit\s+hours?|marks?|points?|books?|pages?|percent(?:age)?)\b",
            q_lower,
        )
    )
    is_trigger_threshold_q = bool(
        re.search(
            r"\bhow\s+many\s+.{1,55}?\b(?:trigger|triggers|require|required|mandatory|need|needed|present|must\s+be)\b",
            q_lower,
        )
    )
    is_explicit_count = (
        any(w in q_lower for w in ("how many", "number of", "count"))
        and not is_unit_quantity_q
        and not is_trigger_threshold_q
    )
    if compiled.intent == "aggregation":
        # Check if summing multiple fee/numeric facts matched in question
        if (
            (not is_explicit_count and not is_trigger_threshold_q and not is_unit_quantity_q)
            or any(w in q_lower for w in ("total", "sum", "combined"))
        ):
            sums_by_unit: dict[str, float] = {}
            fact_cits: list[Provenance] = []
            fact_steps: list[str] = []
            seen_head_sigs: set[tuple[str, float]] = set()
            want_tier1 = "tier 1" in q_lower and "tier 2" not in q_lower
            want_tier2 = "tier 2" in q_lower and "tier 1" not in q_lower
            raw_tokens = compiled.normalized_question.split()
            match_spans_by_pred: dict[str, list[tuple[int, int]]] = {}
            for mm in compiled.matched_concepts:
                for cid in mm.concept_ids:
                    if cid.startswith("entity:") or cid == "student":
                        continue
                    mp = (
                        engine.ontology.concepts[cid].predicate or cid
                        if engine.ontology and cid in engine.ontology.concepts
                        else cid
                    )
                    match_spans_by_pred.setdefault(mp, []).append((mm.start_token, mm.end_token))

            for p in preds:
                if p == "student":
                    continue
                for f in engine.kb.query_facts(predicate=p):
                    if f.source.clause_id and f.args and isinstance(f.args[0], NumTerm):
                        mult = 1.0
                        for st_i, en_i in match_spans_by_pred.get(p, []):
                            win = " ".join(raw_tokens[max(0, st_i - 2) : min(len(raw_tokens), en_i + 2)])
                            m_mul = re.search(r"\b(\d+)\b", win)
                            if m_mul and not re.search(
                                rf"\b(?:tier|clause|table|out\s+of|year)\s+{m_mul.group(1)}\b", win
                            ):
                                mult = float(m_mul.group(1))
                                break
                        ukey = f.args[0].unit or "value"
                        val_add = f.args[0].value * mult
                        sums_by_unit[ukey] = sums_by_unit.get(ukey, 0.0) + val_add
                        fact_cits.append(f.source)
                        fact_steps.append(
                            f"{p}: {format_rt_term(to_rt_term(f.args[0]))} x {mult:g} (Cl. {f.source.clause_id})"
                            if mult != 1.0
                            else f"{p}: {format_rt_term(to_rt_term(f.args[0]))} (Cl. {f.source.clause_id})"
                        )
                for r in sorted(
                    engine.kb.query_rules(head_predicate=p),
                    key=lambda rl: (rl.source.clause_id, len(rl.body), rl.id),
                ):
                    if not r.source.clause_id:
                        continue
                    head_atoms = {
                        a.value.lower() for a in r.head.args if isinstance(a, AtomTerm)
                    }
                    if want_tier1 and "tier_2" in head_atoms:
                        continue
                    if want_tier2 and "tier_1" in head_atoms:
                        continue
                    if head_atoms & {"no_stacking_denied", "no", "denied"}:
                        continue
                    head_nums = [a for a in r.head.args if isinstance(a, NumTerm)]
                    if not head_nums:
                        continue
                    for hn in head_nums:
                        sig = (p, hn.value)
                        if sig in seen_head_sigs:
                            continue
                        seen_head_sigs.add(sig)
                        ukey = hn.unit or "value"
                        sums_by_unit[ukey] = sums_by_unit.get(ukey, 0.0) + hn.value
                        fact_cits.append(r.source)
                        fact_steps.append(_describe_rule(r))
            if (
                "%" in sums_by_unit
                and "INR" in sums_by_unit
                and ("waiver" in q_lower or "benefit" in q_lower)
            ):
                base_tuition_facts = engine.kb.query_facts(predicate="full_tuition_fee")
                if base_tuition_facts and isinstance(base_tuition_facts[0].args[0], NumTerm):
                    base_val = base_tuition_facts[0].args[0].value
                    pct_val = sums_by_unit.pop("%")
                    sums_by_unit["INR"] += (pct_val / 100.0) * base_val
                    if base_tuition_facts[0].source.clause_id:
                        fact_cits.append(base_tuition_facts[0].source)
            total_parts_count = len(seen_head_sigs) + len(fact_cits)
            non_unit_vals = {u for u in sums_by_unit if u != "value"}
            if len(non_unit_vals) == 1 and "value" in sums_by_unit:
                only_u = next(iter(non_unit_vals))
                sums_by_unit[only_u] = sums_by_unit.get(only_u, 0.0) + sums_by_unit.pop("value")
            if sums_by_unit and (total_parts_count > 1 or not is_explicit_count):
                rendered_totals = "; ".join(
                    f"{val:g}" if u == "value" else f"{val:g} {u}"
                    for u, val in sums_by_unit.items()
                )
                pnode = ProofNode(
                    goal=f"sum({preds}) = {rendered_totals}",
                    status="builtin",
                    source=fact_cits[0] if fact_cits else None,
                )
                rendered_nums = set(re.findall(r"-?\d+(?:\.\d+)?", rendered_totals))
                has_unused_q = any(
                    (not qt.is_ordinal) and f"{qt.canonical_value:g}" not in rendered_nums
                    for qt in compiled.quantities
                )
                sum_penalty = (
                    0.22 if (compiled.provided_facts or len(preds) >= 2 or has_unused_q) else 0.0
                )
                conf = compute_confidence(
                    compiled.matched_concepts,
                    [pnode],
                    engine.kb,
                    extra_penalty=sum_penalty,
                )
                return AnswerCard(
                    verdict="value",
                    one_line_answer=render_one_line_answer("aggregation", "value", rendered_totals),
                    step_by_step_reasoning=fact_steps,
                    citations=_dedup_citations(fact_cits),
                    confidence=conf,
                    understood_summary=compiled.understood_summary,
                    proof_trees=[pnode],
                )

        # Count over table rules / facts only when explicitly asking "how many" / "count"
        if is_explicit_count:
            if any(w in q_lower for w in ("tier", "tiers", "bracket", "brackets", "row", "rows", "table")):
                q_kw = {w for w in re.findall(r"[a-z]{4,}", q_lower) if w not in {"many", "tiers", "tier", "brackets", "bracket", "table", "listed", "exist"}}
                tbl_rules = [
                    r
                    for r in engine.kb.rules.values()
                    if r.source.clause_id and "_r" in r.source.clause_id
                ]
                if tbl_rules:
                    doc_scores: dict[str, int] = {}
                    for tr in tbl_rules:
                        blob = (
                            tr.head.predicate
                            + " "
                            + tr.source.span_text
                            + " "
                            + " ".join(
                                str(getattr(lit.atom, "predicate", ""))
                                for lit in tr.body
                                if hasattr(lit, "atom")
                            )
                        ).lower()
                        sc_d = sum(1 for w in q_kw if w in blob)
                        doc_scores[tr.source.doc_id] = max(doc_scores.get(tr.source.doc_id, 0), sc_d)
                    best_doc_sc = max(doc_scores.values()) if doc_scores else 0
                    if best_doc_sc >= 1:
                        best_docs = {d for d, s in doc_scores.items() if s == best_doc_sc}
                        sel_tbl = [r for r in tbl_rules if r.source.doc_id in best_docs]
                        row_keys = list(
                            dict.fromkeys((r.source.doc_id, r.source.clause_id) for r in sel_tbl)
                        )
                        cnt = len(row_keys)
                        cits = _dedup_citations([r.source for r in sel_tbl])
                        pnode = ProofNode(
                            goal=f"count_table_rows = {cnt}",
                            status="builtin",
                            source=cits[0] if cits else None,
                        )
                        conf = compute_confidence(compiled.matched_concepts, [pnode], engine.kb)
                        return AnswerCard(
                            verdict="value",
                            one_line_answer=render_one_line_answer("aggregation", "value", str(cnt)),
                            step_by_step_reasoning=[_describe_rule(r) for r in sel_tbl[:8]],
                            citations=cits,
                            confidence=conf,
                            understood_summary=compiled.understood_summary,
                            proof_trees=[pnode],
                        )
            for p in preds:
                if p == "student":
                    continue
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
                    elif "partial" in q_lower or "> 0" in q_lower:
                        filtered_rules = [
                            r
                            for r in rules
                            if len(r.head.args) >= 2
                            and isinstance(r.head.args[1], NumTerm)
                            and 0.0 < r.head.args[1].value < 100.0
                        ]
                    elif m_at_least := re.search(
                        r"\b(?:at\s+least|not\s+less\s+than)\s+(-?\d+(?:\.\d+)?)\s*%?",
                        q_lower,
                    ):
                        thresh_v = float(m_at_least.group(1))
                        filtered_rules = [
                            r
                            for r in rules
                            if any(
                                isinstance(a, NumTerm) and a.value >= thresh_v for a in r.head.args
                            )
                        ] or filtered_rules
                    cnt = len(filtered_rules)
                    cits = _dedup_citations([r.source for r in filtered_rules])
                    pnode = ProofNode(
                        goal=f"count({p}) = {cnt}",
                        status="builtin",
                        source=cits[0] if cits else None,
                    )
                    has_unused_cq = any(
                        (not qt.is_ordinal) and f"{qt.canonical_value:g}" != f"{cnt}"
                        for qt in compiled.quantities
                    )
                    cnt_pen = (
                        0.22
                        if (compiled.provided_facts or len(preds) >= 2 or has_unused_cq)
                        else 0.0
                    )
                    conf = compute_confidence(
                        compiled.matched_concepts, [pnode], engine.kb, extra_penalty=cnt_pen
                    )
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
                    if (
                        len(facts) == 1
                        and facts[0].predicate.endswith("_count")
                        and facts[0].args
                        and isinstance(facts[0].args[0], NumTerm)
                    ):
                        cnt = int(facts[0].args[0].value)
                    else:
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
        if (matched_facts or matched_rules) and compiled.intent not in {
            "aggregation",
            "comparison",
            "requirement",
        }:
            break

    # Also check rules referencing primary_pred in their body (e.g., lab_marks -> lab_passed)
    if not matched_rules and not matched_facts:
        for p in preds:
            if p == "student":
                continue
            for r in engine.kb.rules.values():
                if not r.source.clause_id or r.id in seen_r:
                    continue
                if any(isinstance(lit, PosLiteral) and lit.atom.predicate == p for lit in r.body):
                    seen_r.add(r.id)
                    matched_rules.append(r)

    if not matched_rules and not matched_facts:
        from clausio.question.normalize import normalize_question
        from clausio.question.slots import _match_generic_kb_goal

        gen_hit = _match_generic_kb_goal(
            normalize_question(compiled.raw_question).tokens,
            compiled.raw_question,
            engine.kb,
        )
        if gen_hit is not None:
            gen_goal, _gp, _gm = gen_hit
            gen_facts = [
                f
                for f in engine.kb.query_facts(predicate=gen_goal.predicate, arg0=gen_goal.args[0])
                if f.source.clause_id
            ]
            matched_facts.extend(gen_facts)

    if not matched_rules and not matched_facts:
        if allow_abstention:
            return None
        return None

    if compiled.intent not in {"aggregation", "comparison", "requirement"} and (
        len(matched_rules) > 1 or len(matched_facts) > 1
    ):
        q_toks = {
            w
            for w in re.findall(r"[a-z0-9]{3,}", q_lower)
            if w
            not in {
                "what",
                "when",
                "where",
                "which",
                "who",
                "how",
                "why",
                "the",
                "and",
                "for",
                "are",
                "can",
                "may",
                "does",
                "must",
                "shall",
                "from",
                "with",
                "this",
                "that",
                "under",
                "policy",
                "clause",
                "rule",
            }
        }
        pred_set = set(preds)

        def _score_text(span: str, extra_tokens: list[str]) -> int:
            txt = (span + " " + " ".join(extra_tokens)).lower()
            txt_toks = set(re.findall(r"[a-z0-9]{3,}", txt))
            return len(q_toks & txt_toks)

        if matched_rules:
            scored_r = []
            for r in matched_rules:
                base_sc = _score_text(
                    r.source.span_text,
                    [
                        r.head.predicate,
                        *[str(getattr(a, "value", "")) for a in r.head.args],
                        *[
                            str(getattr(lit.atom, "predicate", ""))
                            for lit in r.body
                            if hasattr(lit, "atom")
                        ],
                    ],
                )
                body_preds = {
                    lit.atom.predicate
                    for lit in r.body
                    if isinstance(lit, PosLiteral) and lit.atom.predicate != "student"
                }
                unmentioned = sum(1 for bp in body_preds if bp not in pred_set)
                exc_bonus = 1 if r.exception_of is None else 0
                scored_r.append((base_sc * 2 - unmentioned * 3 + exc_bonus, base_sc, r))
            max_rs = max(sc for sc, _, _ in scored_r)
            if any(bsc >= 1 for _, bsc, _ in scored_r):
                matched_rules = [r for sc, _, r in scored_r if sc >= max_rs]
        if matched_facts:
            scored_f = [
                (
                    _score_text(
                        f.source.span_text,
                        [f.predicate, *[str(getattr(a, "value", "")) for a in f.args]],
                    ),
                    f,
                )
                for f in matched_facts
            ]
            max_fs = max(s for s, _ in scored_f)
            if max_fs >= 1:
                matched_facts = [f for s, f in scored_f if s >= max_fs]

    if (
        matched_rules
        and len(matched_rules) >= 3
        and compiled.intent in {"comparison", "requirement"}
    ):
        goal_pred = compiled.goal.predicate if compiled.goal else None
        if compiled.intent == "requirement" and goal_pred:
            head_exact = [r for r in matched_rules if r.head.predicate == goal_pred]
            if head_exact:
                matched_rules = head_exact
        scored_cmp = [
            (
                len(
                    set(re.findall(r"[a-z0-9]{4,}", q_lower))
                    & set(
                        re.findall(
                            r"[a-z0-9]{4,}",
                            (r.source.span_text + " " + r.head.predicate).lower(),
                        )
                    )
                ),
                r,
            )
            for r in matched_rules
        ]
        max_cmp = max(s for s, _ in scored_cmp)
        if max_cmp >= 2:
            matched_rules = [r for s, r in scored_cmp if s >= max(1, max_cmp - 1)]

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

    # Comparison arithmetic delta if two distinct outcome amounts found
    if compiled.intent == "comparison":
        cmp_head_nums: list[float] = []
        q_ent_toks = set(re.findall(r"[a-z0-9_]{3,}", q_lower))
        q_entity_cids = {
            cid.split(":", 1)[1].lower()
            for m in compiled.matched_concepts
            for cid in m.concept_ids
            if cid.startswith("entity:")
        }
        for mf in matched_facts:
            f_tags = {str(getattr(a, "value", "")).lower() for a in mf.args if isinstance(a, AtomTerm)}
            if q_entity_cids and (f_tags & q_entity_cids):
                f_nums = [a.value for a in mf.args if isinstance(a, NumTerm) and a.unit != "%"]
                if f_nums:
                    cmp_head_nums.append(f_nums[-1])
        if len(cmp_head_nums) < 2:
            for r in matched_rules:
                r_nums_h = [a.value for a in r.head.args if isinstance(a, NumTerm)]
                if not r_nums_h:
                    continue
                r_tags = {
                    str(getattr(a, "value", "")).lower() for a in r.head.args if isinstance(a, AtomTerm)
                } | {
                    str(getattr(lit.atom.args[-1], "value", "")).lower()
                    for lit in r.body
                    if hasattr(lit, "atom") and lit.atom.args
                }
                if any(t in q_ent_toks for t in r_tags):
                    cmp_head_nums.extend(r_nums_h)
            if len(cmp_head_nums) < 2:
                cmp_head_nums = [
                    a.value for r in matched_rules for a in r.head.args if isinstance(a, NumTerm)
                ]
        distinct_nums = sorted(set(cmp_head_nums))
        if len(distinct_nums) >= 2 and (
            "how much" in q_lower
            or "difference" in q_lower
            or "more" in q_lower
            or "higher" in q_lower
        ):
            diff_val = abs(distinct_nums[-1] - distinct_nums[0])
            vals.insert(0, f"{diff_val:g}")

    summary_text = "; ".join(dict.fromkeys(vals)) if vals else "; ".join(steps[:2])
    pnode = ProofNode(
        goal=f"policy_lookup({primary_pred})",
        status="proved" if matched_rules else "fact",
        rule_id=matched_rules[0].id if matched_rules else None,
        source=cits[0] if cits else None,
    )
    summary_nums = set(re.findall(r"-?\d+(?:\.\d+)?", summary_text))
    generic_preds = {
        "clause_statement",
        "numeric_limit",
        "document_property",
        "table_fact",
        "prohibited_action",
        "mandatory_rule",
    }
    uses_generic_fact = any(mf.predicate in generic_preds for mf in matched_facts) and not matched_rules
    q_content_toks = {
        w
        for w in re.findall(r"[a-z0-9]{4,}", q_lower)
        if w not in {"what", "when", "where", "which", "does", "must", "shall", "with", "from", "have", "that", "this"}
    }
    span_blob = " ".join(
        [mf.source.span_text for mf in matched_facts] + [mr.source.span_text for mr in matched_rules]
    ).lower()
    span_overlap = (
        sum(1 for w in q_content_toks if w in span_blob) / len(q_content_toks)
        if q_content_toks
        else 1.0
    )
    is_heuristic_fallback = uses_generic_fact or (
        compiled.mode in {"what_if", "why_not"} and not matched_rules
    )
    inspected_penalty = (
        0.22
        if (
            (
                len(matched_rules) >= 2
                and compiled.intent
                in {"comparison", "aggregation", "requirement", "why", "why_not"}
            )
            or compiled.provided_facts
            or any(
                (not qt.is_ordinal) and f"{qt.canonical_value:g}" not in summary_nums
                for qt in compiled.quantities
            )
            or is_heuristic_fallback
            or (span_overlap < 0.40 and len(q_content_toks) >= 3)
            or (
                " and " in f" {q_lower} "
                and len(preds) >= 2
                and compiled.intent in {"lookup", "numeric"}
            )
        )
        else 0.0
    )
    conf = compute_confidence(
        compiled.matched_concepts,
        [pnode],
        engine.kb,
        extra_penalty=inspected_penalty,
    )
    verdict: Literal["yes", "no", "value"] = "value"
    is_polar_q = compiled.intent == "yes_no_eligibility" or _has_polar_tail(compiled.raw_question)
    if (
        (is_polar_q or compiled.intent == "why_not")
        and matched_facts
        and (
            any(mf.predicate == "prohibited_action" for mf in matched_facts)
            or (
                compiled.intent == "why_not"
                and any(
                    w in summary_text.lower()
                    for w in ("not permitted", "prohibited", "forbidden", "barred", "requires ")
                )
            )
        )
    ):
        verdict = "no"
    elif is_polar_q and matched_facts:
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
    # 1. Fail safe when no concept or goal mapped (check cross-document queries first!)
    cross_doc_card = _cross_document_compare(compiled, engine, compiled.normalized_question)
    if cross_doc_card is not None:
        return cross_doc_card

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
    body_only_goal = bool(
        goal is not None
        and not has_scenario_facts
        and compiled.mode in {"ask", "what_if"}
        and not engine.kb.query_rules(head_predicate=goal.predicate)
        and not engine.kb.query_facts(predicate=goal.predicate)
    )
    if (
        compiled.intent in {"definition", "comparison", "aggregation"}
        or (compiled.intent in {"lookup", "numeric"} and not has_scenario_facts)
        or (is_universal_goal and not has_scenario_facts)
        or body_only_goal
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
            steps = []
            top_status = wn.reasons[0].status
            top_prio = wn.reasons[0].rule_priority
            primary_reasons = [
                r
                for i, r in enumerate(wn.reasons)
                if i == 0
                or (
                    top_status == "defeated"
                    and r.status == top_status
                    and r.rule_priority == top_prio
                )
            ]
            for r in wn.reasons:
                steps.append(r.explanation)
                rule_obj = engine.kb.get_rule(r.rule_id)
                if rule_obj is not None:
                    steps.append(_describe_rule(rule_obj))
            cits = _dedup_citations(
                [r.source for r in primary_reasons if r.source and r.source.clause_id]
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
        if wn.proved:
            pred_rules = engine.kb.query_rules(head_predicate=goal.predicate)
            base_inf = engine.ask(goal, facts=facts, mode="backward")
            base_rule_ids = {p.rule_id for p in base_inf.proofs if p.rule_id}
            base_max_prio = max(
                (r.priority for r in pred_rules if r.id in base_rule_ids), default=0
            )
            # Find higher-priority defeating / overriding rules targeting this predicate
            defeaters = [
                r
                for r in pred_rules
                if r.source.clause_id
                and r.id not in base_rule_ids
                and (
                    (r.exception_of and r.exception_of in base_rule_ids)
                    or (
                        r.priority > base_max_prio
                        and r.head.args
                        and (
                            str(getattr(r.head.args[-1], "value", "")).startswith("no")
                            or getattr(r.head.args[-1], "value", None) in {"no", "denied", 0.0}
                        )
                    )
                )
            ]
            if defeaters:
                defeater_ids = {d.id for d in defeaters}
                counter_excs = [
                    r for r in pred_rules if r.source.clause_id and r.exception_of in defeater_ids
                ]
                explain_rules = [*defeaters, *counter_excs]
                steps = [_describe_rule(r) for r in explain_rules]
                cits = _dedup_citations([r.source for r in explain_rules])
                fake_p = ProofNode(
                    goal=wn.goal,
                    status="defeated",
                    rule_id=defeaters[0].id,
                    source=cits[0] if cits else None,
                    defeated_by=[d.id for d in defeaters],
                )
                conf = compute_confidence(compiled.matched_concepts, [fake_p], engine.kb)
                return AnswerCard(
                    verdict="no",
                    one_line_answer=render_one_line_answer("why_not", "no", steps[0]),
                    step_by_step_reasoning=steps,
                    citations=cits,
                    applicable_exceptions=[
                        f"Blocked by {d.id} (Cl. {d.source.clause_id})" for d in defeaters
                    ],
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
    if inf_res.defeated and compiled.mode in {"what_if", "why", "ask"}:
        cited_keys = {(c.doc_id, c.page, c.clause_id) for c in citations}
        extra_defeated: list[Provenance] = []
        for d in inf_res.defeated:
            if (
                d.source_defeated is not None
                and d.source_defeated.clause_id
                and d.source_winner is not None
                and (d.source_winner.doc_id, d.source_winner.page, d.source_winner.clause_id)
                in cited_keys
            ):
                extra_defeated.append(d.source_defeated)
        if extra_defeated:
            citations = _dedup_citations([*citations, *extra_defeated])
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

        def _proof_uses_pred(pnode: ProofNode, pred: str) -> bool:
            if pnode.goal.startswith(f"{pred}(") or pnode.goal == pred:
                return True
            return any(_proof_uses_pred(ch, pred) for ch in pnode.children)

        unused_scenario = any(
            pf.predicate != "student"
            and not any(_proof_uses_pred(pt, pf.predicate) for pt in inf_res.proofs)
            for pf in compiled.provided_facts
        )
        used_qty_vals = {
            float(a.value)
            for pf in compiled.provided_facts
            for a in pf.args
            if isinstance(a, NumTerm)
        }
        sol_nums = set(re.findall(r"-?\d+(?:\.\d+)?", sol_text))
        unused_qtys = any(
            (not qt.is_ordinal) and qt.canonical_value not in used_qty_vals
            for qt in compiled.quantities
            if f"{qt.canonical_value:g}" not in sol_nums
        )
        proof_pen = (
            0.22
            if (
                ((unused_scenario or unused_qtys) and compiled.mode not in {"why", "what_if"})
                or (unused_scenario and compiled.mode == "what_if")
                or goal.predicate == "policy_outcome"
            )
            else 0.0
        )
        conf = compute_confidence(
            compiled.matched_concepts,
            inf_res.proofs,
            engine.kb,
            assumptions_count=len(assumptions),
            defeated=inf_res.defeated,
            extra_penalty=proof_pen,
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
            for fb_r in engine.kb.query_rules(head_predicate=goal.predicate):
                if fb_r.source.clause_id:
                    citations.append(fb_r.source)
                    break
        if not citations:
            for fb_r in engine.kb.rules.values():
                if fb_r.source.clause_id and any(
                    isinstance(lit, PosLiteral) and lit.atom.predicate == goal.predicate
                    for lit in fb_r.body
                ):
                    citations.append(fb_r.source)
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

        q_low_5 = compiled.normalized_question
        if (
            goal.predicate == "refund_pct"
            and ("deduction" in q_low_5 or "processing" in q_low_5)
            and inf_res.solutions
        ):
            pct_val = next(
                (
                    v.value
                    for sol in inf_res.solutions
                    for v in sol.values()
                    if isinstance(v, NumTerm)
                ),
                None,
            )
            if pct_val is not None:
                for rb in engine.kb.query_facts(predicate="refund_bracket"):
                    if (
                        len(rb.args) >= 3
                        and isinstance(rb.args[1], NumTerm)
                        and abs(rb.args[1].value - pct_val) < 1e-3
                        and isinstance(rb.args[2], NumTerm)
                    ):
                        ded_s = f"{rb.args[2].value:g} {rb.args[2].unit or 'INR'}"
                        sol_text = f"{pct_val:g}% refund with INR {rb.args[2].value:g} processing deduction"
                        steps.append(f"Processing deduction: {ded_s} (Cl. {rb.source.clause_id})")
                        if rb.source.clause_id:
                            citations = _dedup_citations([*citations, rb.source])
                        break

        if (
            inf_res.answer == "true"
            and verdict == "value"
            and " and " in f" {q_low_5} "
            and goal.predicate != "refund_pct"
        ):
            extra_preds = _concept_predicates(compiled, engine)
            cite_pairs = {(c.doc_id, c.clause_id) for c in citations if c.clause_id}
            q_word_set = set(re.findall(r"[a-z]{4,}", q_low_5))
            for kr in engine.kb.rules.values():
                if (
                    kr.source.doc_id,
                    kr.source.clause_id,
                ) in cite_pairs and kr.head.predicate != goal.predicate:
                    hp_words = set(kr.head.predicate.lower().split("_"))
                    if (hp_words & q_word_set) and kr.head.predicate not in extra_preds:
                        extra_preds.append(kr.head.predicate)
            for sec_p in extra_preds:
                if sec_p == goal.predicate or not engine.kb.query_rules(head_predicate=sec_p):
                    continue
                if any(pf.predicate == sec_p for pf in facts) and sec_p != "offence_level":
                    continue
                sec_goal = PredicateAtom(predicate=sec_p, args=[Atom(compiled.subject), Var("Y")])
                sec_res = engine.ask(sec_goal, facts=facts)
                if sec_res.answer == "true" and sec_res.solutions:
                    sec_val = format_solution_value(sec_res.solutions)
                    if sec_val and sec_val not in sol_text:
                        sol_text = f"{sol_text}; {sec_val}" if sol_text else sec_val
                        steps.extend(proof_to_steps(sec_res.proofs))
                        citations = _dedup_citations([*citations, *_collect_citations(sec_res.proofs)])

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
            primary_contra = [
                r
                for i, r in enumerate(contra_reasons)
                if i == 0
                or (
                    contra_reasons[0].status == "defeated"
                    and r.status == contra_reasons[0].status
                    and r.rule_priority == contra_reasons[0].rule_priority
                )
            ]
            c_cits = _dedup_citations(
                [r.source for r in primary_contra if r.source and r.source.clause_id]
            )
            c_steps = [r.explanation for r in contra_reasons]
            fake_p = ProofNode(
                goal=wn_unk.goal,
                status="failed",
                source=c_cits[0] if c_cits else None,
            )
            wn_penalty = 0.18 if (len(contra_reasons) >= 2 and contra_reasons[0].status == "failed_premise") else 0.0
            conf_wn = compute_confidence(
                compiled.matched_concepts, [fake_p], engine.kb, extra_penalty=wn_penalty
            )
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
