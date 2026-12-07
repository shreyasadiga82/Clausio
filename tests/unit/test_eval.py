"""Phase 8 acceptance tests: gold accuracy, ablation behavior, stress/complex suites, and reports."""

from __future__ import annotations

import json
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[2]
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from eval.ablation import run_ablation_matrix  # noqa: E402
from eval.run_eval import ROOT, load_full_workspace, run_gold_evaluation  # noqa: E402
from eval.stress import run_complex_reasoning_suite, run_scalability_suite  # noqa: E402


def test_gold_evaluation_meets_acceptance_thresholds() -> None:
    """Overall accuracy must be >= 85% and no category < 70% with LLM disabled."""
    kb, ont, specs = load_full_workspace()
    res1 = run_gold_evaluation(kb, ont, specs)
    res2 = run_gold_evaluation(kb, ont, specs)

    assert res1["llm_enabled"] is False
    assert res1["overall_accuracy"] >= 0.85
    assert res1["overall_accuracy"] == res2["overall_accuracy"]  # deterministic
    assert res1["abstention_recall"] >= 0.85

    cats = {c["category"]: c for c in res1["categories"]}
    assert len(cats) == 12
    for name, c in cats.items():
        assert c["accuracy"] >= 0.70, f"Category {name} below 70%: {c['accuracy']:.2%}"


def test_ablation_and_complex_stress_suites() -> None:
    """Verify genuine degradation without inference/fuzzy and passing complex reasoning benchmarks."""
    kb, ont, specs = load_full_workspace()
    ablation = {row["code"]: row for row in run_ablation_matrix(kb, ont, specs)}
    assert ablation["A"]["accuracy"] > ablation["B"]["accuracy"]
    assert ablation["A"]["accuracy"] > ablation["C"]["accuracy"]
    assert ablation["A"]["accuracy"] >= ablation["D"]["accuracy"]

    comp = run_complex_reasoning_suite()
    assert all(comp.values()), f"Complex reasoning check failed: {comp}"

    scale = run_scalability_suite(sizes=(100, 1_000))
    assert len(scale) == 2
    assert all(row["query_ms"] < 200.0 for row in scale)


def test_eval_report_artifacts_generated() -> None:
    """Verify required CSV, JSON, LaTeX, Markdown, and 300-dpi chart artifacts exist cleanly."""
    rep_dir = ROOT / "eval" / "reports"
    expected_files = [
        "results.csv",
        "results.json",
        "tables.tex",
        "failures.md",
        "accuracy_by_category.png",
        "accuracy_by_category.pdf",
        "ablation_bars.png",
        "ablation_bars.pdf",
        "latency_vs_kb_size.png",
        "latency_vs_kb_size.pdf",
    ]
    for fname in expected_files:
        fpath = rep_dir / fname
        assert fpath.is_file() and fpath.stat().st_size > 100, (
            f"Missing or empty report artifact: {fname}"
        )

    payload = json.loads((rep_dir / "results.json").read_text(encoding="utf-8"))
    assert payload["llm_enabled"] is False
    assert payload["overall_accuracy"] >= 0.85
    assert "ablation" in payload and "scalability" in payload
