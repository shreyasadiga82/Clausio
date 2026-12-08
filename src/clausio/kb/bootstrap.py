"""Automatic document-driven Ontology & Concept induction (zero NLP, zero external models)."""

from __future__ import annotations

import re
from collections.abc import Sequence

from clausio.ingest.structure import Document
from clausio.kb.schema import Concept, NumTerm, VarTerm
from clausio.kb.store import KBStore

# Canonical unit normalization map inferred purely from document surface tokens
_UNIT_SURFACE: dict[str, tuple[str, str]] = {
    "%": ("numeric", "%"),
    "percent": ("numeric", "%"),
    "inr": ("currency", "INR"),
    "rs": ("currency", "INR"),
    "rs.": ("currency", "INR"),
    "marks": ("numeric", "marks"),
    "points": ("numeric", "points"),
    "credits": ("numeric", "credits"),
    "days": ("duration", "days"),
    "hours": ("duration", "hours"),
    "weeks": ("duration", "weeks"),
    "months": ("duration", "months"),
    "years": ("duration", "years"),
    "pages": ("numeric", "pages"),
}


def _human_label(predicate_id: str) -> str:
    return predicate_id.replace("_", " ").strip().title()


def _generate_synonyms(predicate_id: str) -> list[str]:
    spaced = predicate_id.replace("_", " ").strip().lower()
    syns = {spaced, predicate_id.lower()}
    if spaced.endswith("s") and len(spaced) > 3:
        syns.add(spaced[:-1])
    elif len(spaced) > 2:
        syns.add(f"{spaced}s")
    parts = [p for p in predicate_id.lower().split("_") if p]
    if len(parts) >= 2 and parts[-1] in {
        "bracket",
        "tier",
        "level",
        "threshold",
        "cap",
        "limit",
        "eligible",
        "approved",
        "months",
        "days",
    }:
        stem = " ".join(parts[:-1])
        if len(stem) >= 4:
            syns.add(stem)
        if parts[-1] in {"approved", "required", "exempted"} and len(stem) >= 4:
            syns.add(f"{parts[-1]} {stem}")
    if len(parts) >= 2 and parts[-1] == "up":
        syns.add(" ".join(parts[:-1]))
    return sorted(syns)


def induce_ontology_from_document(
    doc: Document,
    store: KBStore,
    *,
    existing_concepts: dict[str, Concept] | None = None,
) -> list[Concept]:
    """Induce Ontology Concepts and synonyms automatically from extracted KB facts/rules & document structure."""
    created: list[Concept] = []
    known = existing_concepts or {}
    body_preds: set[str] = set()
    head_preds: set[str] = set()
    unit_hints: dict[str, tuple[str, str | None]] = {}

    # 1. Inspect extracted Rules in store to distinguish askable premise inputs vs derived conclusions
    for rule in store.rules.values():
        if rule.source.doc_id and rule.source.doc_id != doc.id:
            continue
        head_preds.add(rule.head.predicate)
        if rule.head.predicate not in unit_hints:
            for h_arg in rule.head.args:
                if isinstance(h_arg, NumTerm) and h_arg.unit:
                    hu = h_arg.unit
                    hvt = (
                        "duration"
                        if hu in {"days", "hours", "weeks", "months", "years"}
                        else ("currency" if hu == "INR" else "numeric")
                    )
                    unit_hints[rule.head.predicate] = (hvt, hu)
                    break
        # Track predicate -> unit hints from CompareLiteral / BetweenLiteral sharing variable names
        var_preds: dict[str, str] = {}
        for lit in rule.body:
            if hasattr(lit, "atom") and lit.atom is not None:
                pred = lit.atom.predicate
                body_preds.add(pred)
                if len(lit.atom.args) == 2 and isinstance(lit.atom.args[1], VarTerm):
                    var_preds[lit.atom.args[1].name] = pred
                elif len(lit.atom.args) == 2 and isinstance(lit.atom.args[1], NumTerm):
                    unit_hints.setdefault(pred, ("numeric", lit.atom.args[1].unit))
                elif len(lit.atom.args) == 1 and pred not in unit_hints:
                    unit_hints[pred] = ("boolean", None)
            elif hasattr(lit, "left") and hasattr(lit, "right"):
                left_name = getattr(lit.left, "name", "")
                if left_name in var_preds and isinstance(lit.right, NumTerm):
                    u = lit.right.unit
                    vt = (
                        "duration"
                        if u in {"days", "hours", "weeks", "months", "years"}
                        else ("currency" if u == "INR" else "numeric")
                    )
                    unit_hints[var_preds[left_name]] = (vt, u)
            elif hasattr(lit, "value") and hasattr(lit, "low"):
                v_name = getattr(lit.value, "name", "")
                if v_name in var_preds and isinstance(lit.low, NumTerm):
                    u = lit.low.unit
                    vt = (
                        "duration"
                        if u in {"days", "hours", "weeks", "months", "years"}
                        else ("currency" if u == "INR" else "numeric")
                    )
                    unit_hints[var_preds[v_name]] = (vt, u)

    # 2. Register concepts for every induced body & head predicate
    for pred in sorted(body_preds | head_preds):
        if not pred or pred in {"policy_outcome", "policy_subject"}:
            continue
        if pred in store.concepts:
            existing_c = store.concepts[pred]
            existing_c.synonyms = merge_induced_synonyms(
                existing_c.synonyms, _generate_synonyms(pred)
            )
            if pred in unit_hints and existing_c.unit is None:
                vt_u, u_u = unit_hints[pred]
                if u_u is not None or (existing_c.value_type == "boolean" and vt_u != "boolean"):
                    existing_c.unit = u_u
                    existing_c.value_type = vt_u  # type: ignore[assignment]
            continue
        if pred in known:
            store.concepts[pred] = known[pred]
            created.append(known[pred])
            continue
        vt, unit = unit_hints.get(pred, ("boolean", None))
        is_askable = pred in body_preds and pred not in head_preds
        c = Concept(
            id=pred,
            label=_human_label(pred),
            synonyms=_generate_synonyms(pred),
            unit=unit,
            value_type=vt,  # type: ignore[arg-type]
            askable=is_askable,
            predicate=pred,
            parents=["metric"]
            if vt in {"numeric", "currency", "duration"}
            else ["condition" if is_askable else "outcome"],
        )
        store.concepts[pred] = c
        created.append(c)

    # 3. Induce table column & defined-term concepts from Document structure
    for fact in store.facts.values():
        if fact.source.doc_id and fact.source.doc_id != doc.id:
            continue
        if fact.predicate == "defined_term" and fact.args:
            cid = str(getattr(fact.args[0], "value", "")).strip()
            if cid and cid not in store.concepts:
                c = Concept(
                    id=cid,
                    label=_human_label(cid),
                    synonyms=_generate_synonyms(cid),
                    value_type="string",
                    askable=False,
                    predicate=cid,
                    parents=["definition"],
                )
                store.concepts[cid] = c
                created.append(c)

    # Infer section / table-header noun phrases with trailing numbers/units from raw tables
    for tbl in doc.tables:
        for hdr in tbl.headers:
            clean = re.sub(r"[^A-Za-z0-9\s\-]", " ", hdr).strip().lower()
            tokens = [t for t in clean.split() if len(t) >= 3]
            if not tokens or len(tokens) > 5:
                continue
            cid = "_".join(tokens[:4])
            if (
                cid
                and not cid[0].isdigit()
                and cid not in store.concepts
                and cid
                not in {
                    "section",
                    "clause",
                    "remarks",
                    "description",
                    "sl_no",
                    "serial_no",
                }
            ):
                # Infer unit if table header includes %, INR, days, etc.
                inferred_vt = "string"
                inferred_unit: str | None = None
                for k_u, (vt_u, u_norm) in _UNIT_SURFACE.items():
                    if k_u in hdr.lower():
                        inferred_vt = vt_u
                        inferred_unit = u_norm
                        break
                c = Concept(
                    id=cid,
                    label=_human_label(cid),
                    synonyms=_generate_synonyms(cid),
                    unit=inferred_unit,
                    value_type=inferred_vt,  # type: ignore[arg-type]
                    askable=False,
                    predicate=cid,
                    parents=["table_column"],
                )
                store.concepts[cid] = c
                created.append(c)

    return created


def merge_induced_synonyms(base: Sequence[str], extra: Sequence[str]) -> list[str]:
    """Deterministically deduplicate and sort concept synonyms."""
    return sorted({s.strip().lower() for s in [*base, *extra] if s.strip()})
