"""Systematic ablation harness comparing system components across all three splits."""

from __future__ import annotations

from typing import Any

from clausio.kb import KBStore, Ontology


def run_ablation_matrix(
    kb: KBStore,
    ont: Ontology,
    specs: list[Any],
    *,
    heldout_bundle: tuple[KBStore, Ontology, list[Any]] | None = None,
) -> list[dict[str, Any]]:
    """Evaluate ablations (A)-(H) across Dev, Held-out, and Paraphrase under the strict scorer."""
    from eval.run_eval import (
        evaluate_split,
        load_dev_questions,
        load_full_workspace,
        load_heldout_questions,
        load_heldout_workspace,
        load_paraphrase_questions,
    )

    dev_qs = load_dev_questions()
    held_qs = load_heldout_questions()
    para_qs = load_paraphrase_questions()
    h_kb, h_ont, h_specs = heldout_bundle or load_heldout_workspace()

    variants = [
        (
            "A",
            "Full System (Both)",
            "Full",
            dict(
                use_fuzzy=True,
                use_inference=True,
                apply_defeasible=True,
                enable_tabling=True,
                allow_abstention=True,
            ),
        ),
        (
            "B",
            "No Fuzzy Matching",
            "No Fuzzy",
            dict(
                use_fuzzy=False,
                use_inference=True,
                apply_defeasible=True,
                enable_tabling=True,
                allow_abstention=True,
            ),
        ),
        (
            "C",
            "No Inference (Lookup Only)",
            "No Infer",
            dict(
                use_fuzzy=True,
                use_inference=False,
                apply_defeasible=True,
                enable_tabling=True,
                allow_abstention=True,
            ),
        ),
        (
            "D",
            "No Defeasible Logic",
            "No Defeasible",
            dict(
                use_fuzzy=True,
                use_inference=True,
                apply_defeasible=False,
                enable_tabling=True,
                allow_abstention=True,
            ),
        ),
        (
            "E",
            "No Tabling",
            "No Tabling",
            dict(
                use_fuzzy=True,
                use_inference=True,
                apply_defeasible=True,
                enable_tabling=False,
                allow_abstention=True,
            ),
        ),
        (
            "F",
            "No Abstention",
            "No Abstain",
            dict(
                use_fuzzy=True,
                use_inference=True,
                apply_defeasible=True,
                enable_tabling=True,
                allow_abstention=False,
            ),
        ),
    ]

    rows: list[dict[str, Any]] = []
    base_dev = 0.0
    for code, label, short, kwargs in variants:
        r_dev = evaluate_split(kb, ont, specs, dev_qs, split_name="dev", **kwargs)
        r_held = evaluate_split(h_kb, h_ont, h_specs, held_qs, split_name="heldout", **kwargs)
        r_para = evaluate_split(kb, ont, specs, para_qs, split_name="paraphrase", **kwargs)
        if code == "A":
            base_dev = r_dev["overall_accuracy"]
        rows.append(
            {
                "code": code,
                "label": label,
                "short": short,
                "accuracy": r_dev["overall_accuracy"],
                "delta": round(r_dev["overall_accuracy"] - base_dev, 4),
                "clause_f1": r_dev["clause_f1"],
                "wrong_confident_rate": r_dev["wrong_confident_rate"],
                "heldout_accuracy": r_held["overall_accuracy"],
                "paraphrase_accuracy": r_para["overall_accuracy"],
            }
        )

    # (G) Universal Compiler Only (zero curated packs)
    u_kb, u_ont, u_specs = load_full_workspace(include_examples=False, use_universal=True)
    r_dev_u = evaluate_split(u_kb, u_ont, u_specs, dev_qs, split_name="dev")
    r_held_u = evaluate_split(h_kb, h_ont, h_specs, held_qs, split_name="heldout")
    r_para_u = evaluate_split(u_kb, u_ont, u_specs, para_qs, split_name="paraphrase")
    rows.append(
        {
            "code": "G",
            "label": "Universal Compiler Only",
            "short": "Univ Only",
            "accuracy": r_dev_u["overall_accuracy"],
            "delta": round(r_dev_u["overall_accuracy"] - base_dev, 4),
            "clause_f1": r_dev_u["clause_f1"],
            "wrong_confident_rate": r_dev_u["wrong_confident_rate"],
            "heldout_accuracy": r_held_u["overall_accuracy"],
            "paraphrase_accuracy": r_para_u["overall_accuracy"],
        }
    )

    # (H) Curated Packs Only (no universal compiler)
    c_kb, c_ont, c_specs = load_full_workspace(include_examples=True, use_universal=False)
    ch_kb, ch_ont, ch_specs = load_heldout_workspace(include_examples=True, use_universal=False)
    r_dev_c = evaluate_split(c_kb, c_ont, c_specs, dev_qs, split_name="dev")
    r_held_c = evaluate_split(ch_kb, ch_ont, ch_specs, held_qs, split_name="heldout")
    r_para_c = evaluate_split(c_kb, c_ont, c_specs, para_qs, split_name="paraphrase")
    rows.append(
        {
            "code": "H",
            "label": "Curated Packs Only (No Univ)",
            "short": "Curated Only",
            "accuracy": r_dev_c["overall_accuracy"],
            "delta": round(r_dev_c["overall_accuracy"] - base_dev, 4),
            "clause_f1": r_dev_c["clause_f1"],
            "wrong_confident_rate": r_dev_c["wrong_confident_rate"],
            "heldout_accuracy": r_held_c["overall_accuracy"],
            "paraphrase_accuracy": r_para_c["overall_accuracy"],
        }
    )
    return rows
