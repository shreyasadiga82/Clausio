"""Evaluation results, evaluation runner, and runtime settings endpoints."""

from __future__ import annotations

import io
import json
import time
import zipfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from clausio.answer import compose_answer
from clausio.api.deps import require_admin, require_user
from clausio.api.schemas import AppSettings
from clausio.api.state import ROOT, AppState
from clausio.api.storage import UserRecord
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

    saved_payload: dict[str, Any] = {}
    saved_path = Path(ROOT / "eval" / "reports" / "results.json")
    if saved_path.is_file():
        saved_payload = json.loads(saved_path.read_text(encoding="utf-8"))

    result: dict[str, Any] = {
        "evaluated": True,
        "total_questions": total,
        "overall_accuracy": round(passed / max(1, total), 4),
        "abstention_rate_on_unanswerable": round(abstain_ok / max(1, abstain_tot), 4),
        "mean_latency_ms": round(sum(latencies) / max(1, len(latencies)), 2),
        "categories": summary_cats,
        "failures": failures[:50],
        "ablation": saved_payload.get("ablation", []),
        "scalability": saved_payload.get("scalability", []),
        "llm_enabled": False,
    }
    state.save_eval_cache(result)
    return result


@router.get("/activity")
def get_activity(
    request: Request,
    user: Annotated[UserRecord, Depends(require_user)],
) -> list[dict[str, Any]]:
    """Return recent persisted workspace events scoped by user role (most recent first)."""
    state = _state(request)
    return state.storage.list_activity(role=user.role, limit=25)


@router.get("/eval/results")
def get_eval_results(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Return latest evaluation metrics run in this workspace, or explicit unevaluated state (zero demo numbers)."""
    state = _state(request)
    if state.eval_results:
        return {"evaluated": True, **state.eval_results, "history": state.eval_history[-10:]}
    return {
        "evaluated": False,
        "total_questions": 0,
        "overall_accuracy": 0.0,
        "abstention_rate_on_unanswerable": 0.0,
        "mean_latency_ms": 0.0,
        "categories": [],
        "failures": [],
        "ablation": [],
        "scalability": [],
        "history": [],
        "llm_enabled": False,
    }


@router.get("/eval/report-pack.zip")
def download_report_pack(
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> StreamingResponse:
    """Download evaluation CSV, JSON, LaTeX tables, failures.md, and 300-dpi PNG charts as a ZIP."""
    rep_dir = ROOT / "eval" / "reports"
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for fname in (
            "results.csv",
            "results.json",
            "tables.tex",
            "failures.md",
            "accuracy_by_category.png",
            "ablation_bars.png",
            "latency_vs_kb_size.png",
        ):
            fp = rep_dir / fname
            if fp.is_file():
                zf.write(fp, arcname=fname)
    buf.seek(0)
    return StreamingResponse(
        buf,
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="clausio_eval_report_pack.zip"'},
    )


@router.post("/eval/run")
def trigger_eval_run(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> dict[str, Any]:
    """Execute evaluation over gold datasets and return updated metrics."""
    state = _state(request)
    return run_lightweight_gold_eval(state)


@router.get("/settings", response_model=AppSettings)
def get_settings(
    request: Request,
    _admin: Annotated[UserRecord, Depends(require_admin)],
) -> AppSettings:
    """Return current thresholds, dialogue flags, and LLM plug-in settings."""
    return _state(request).settings


@router.put("/settings", response_model=AppSettings)
def update_settings(
    payload: AppSettings,
    request: Request,
    admin: Annotated[UserRecord, Depends(require_admin)],
) -> AppSettings:
    """Update runtime settings, persist to SQLite, and broadcast sync to active clients."""
    state = _state(request)
    state.settings = payload
    state.persist_kb_and_sync(
        "settings",
        "Updated runtime inference & abstention settings",
        route="/settings",
        actor_id=admin.id,
        actor_role="admin",
    )
    return state.settings
