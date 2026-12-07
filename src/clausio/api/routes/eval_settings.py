"""Evaluation results, evaluation runner, and runtime settings endpoints."""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Request

from clausio.answer import compose_answer
from clausio.api.schemas import AppSettings
from clausio.api.state import ROOT, AppState
from clausio.question import compile_question

router = APIRouter(tags=["eval-settings"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


def run_lightweight_gold_eval(state: AppState) -> dict[str, Any]:
    """Run deterministic evaluation over gold datasets and return category metrics."""
    gold_dir = ROOT / "data" / "gold"
    eng = state.engine()
    by_cat: dict[str, dict[str, Any]] = {}
    failures: list[dict[str, Any]] = []
    latencies: list[float] = []
    total = 0
    passed = 0
    abstain_tot = 0
    abstain_ok = 0

    for fname in [
        "academic_regulations.json",
        "scholarship_fee_policy.json",
        "lab_hostel_conduct_policy.json",
    ]:
        fpath = gold_dir / fname
        if not fpath.is_file():
            continue
        data = json.loads(fpath.read_text(encoding="utf-8"))
        for q in data["questions"]:
            cat = q["category"]
            bucket = by_cat.setdefault(
                cat, {"total": 0, "passed": 0, "abstained": 0, "latencies_ms": []}
            )
            t0 = time.perf_counter()
            cq = compile_question(
                q["question"],
                state.ontology,
                state.intent_specs,
                kb=state.kb,
                use_fuzzy=state.settings.use_fuzzy,
            )
            card = compose_answer(
                cq,
                eng,
                abstention_threshold=state.settings.abstention_threshold,
            )
            ms = (time.perf_counter() - t0) * 1000.0
            latencies.append(ms)
            bucket["total"] += 1
            bucket["latencies_ms"].append(ms)
            total += 1

            exp_v = q["expected_verdict"]
            ok = False
            if cat == "unanswerable":
                abstain_tot += 1
                if card.abstained:
                    abstain_ok += 1
                    ok = True
            elif not card.abstained and (
                (exp_v in {"yes", "no"} and card.verdict == exp_v)
                or (exp_v in {"numeric", "text"} and card.citations)
            ):
                ok = True

            if card.abstained:
                bucket["abstained"] += 1
            if ok:
                passed += 1
                bucket["passed"] += 1
            else:
                failures.append(
                    {
                        "id": q["id"],
                        "category": cat,
                        "question": q["question"],
                        "expected_verdict": exp_v,
                        "actual_verdict": card.verdict,
                        "actual_answer": card.one_line_answer,
                    }
                )

    summary_cats = [
        {
            "category": cat,
            "total": b["total"],
            "passed": b["passed"],
            "accuracy": round(b["passed"] / max(1, b["total"]), 4),
            "mean_latency_ms": round(sum(b["latencies_ms"]) / max(1, len(b["latencies_ms"])), 2),
        }
        for cat, b in sorted(by_cat.items())
    ]

    result = {
        "total_questions": total,
        "overall_accuracy": round(passed / max(1, total), 4),
        "abstention_rate_on_unanswerable": round(abstain_ok / max(1, abstain_tot), 4),
        "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 2),
        "categories": summary_cats,
        "failures": failures[:50],
        "llm_enabled": False,
    }
    state.eval_results = result
    return result


@router.get("/eval/results")
def get_eval_results(request: Request) -> dict[str, Any]:
    """Return latest cached evaluation metrics (or saved eval/reports/results.json if available)."""
    state = _state(request)
    if state.eval_results:
        return state.eval_results
    saved = Path(ROOT / "eval" / "reports" / "results.json")
    if saved.is_file():
        return json.loads(saved.read_text(encoding="utf-8"))  # type: ignore[no-any-return]
    return run_lightweight_gold_eval(state)


@router.post("/eval/run")
def trigger_eval_run(request: Request) -> dict[str, Any]:
    """Execute evaluation over gold datasets and return updated metrics."""
    state = _state(request)
    return run_lightweight_gold_eval(state)


@router.get("/settings", response_model=AppSettings)
def get_settings(request: Request) -> AppSettings:
    """Return current thresholds, dialogue flags, and LLM plug-in settings."""
    return _state(request).settings


@router.put("/settings", response_model=AppSettings)
def update_settings(payload: AppSettings, request: Request) -> AppSettings:
    """Update runtime settings (LLM plug-in remains isolated from reasoning)."""
    state = _state(request)
    state.settings = payload
    return state.settings
