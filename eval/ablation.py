"""Ablation matrix runner across core system components (A..G)."""

from __future__ import annotations

from typing import Any

from clausio.kb import KBStore, Ontology
from eval.run_eval import run_gold_evaluation


def run_ablation_matrix(
    kb: KBStore,
    ont: Ontology,
    specs: list[Any],
) -> list[dict[str, Any]]:
    """Run configurations (A)-(G) and return accuracy/delta comparison rows."""
    configs: list[tuple[str, str, dict[str, Any]]] = [
        ("A", "Full System (A)", {}),
        ("B", "No Fuzzy Matching (B)", {"use_fuzzy": False}),
        ("C", "No Inference / Lookup Only (C)", {"use_inference": False}),
        ("D", "No Defeasible Exceptions (D)", {"apply_defeasible": False}),
        ("E", "No Tabling (E)", {"enable_tabling": False}),
        ("F", "No Clarification (F)", {"allow_clarification": False}),
        ("G", "No Abstention (G)", {"allow_abstention": False}),
    ]

    rows: list[dict[str, Any]] = []
    base_acc: float | None = None
    for code, label, kwargs in configs:
        res = run_gold_evaluation(kb, ont, specs, **kwargs)
        acc = float(res["overall_accuracy"])
        if base_acc is None:
            base_acc = acc
        rows.append(
            {
                "code": code,
                "short": label.split(" (")[0],
                "label": label,
                "accuracy": acc,
                "delta": round(acc - base_acc, 4),
                "wrong_confident_rate": float(res["wrong_confident_rate"]),
                "mean_latency_ms": float(res["mean_latency_ms"]),
            }
        )
    return rows
