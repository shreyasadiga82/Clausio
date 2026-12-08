"""Evaluation results, evaluation runner, and runtime settings endpoints."""

from __future__ import annotations

import io
import json
import sys
import zipfile
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from clausio.api.deps import require_admin, require_user
from clausio.api.schemas import AppSettings
from clausio.api.state import ROOT, AppState
from clausio.api.storage import UserRecord

if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from eval.run_eval import (  # noqa: E402
    evaluate_split,
    load_dev_questions,
    load_heldout_questions,
    load_heldout_workspace,
    load_paraphrase_questions,
)

router = APIRouter(tags=["eval-settings"])


def _state(request: Request) -> AppState:
    return request.app.state.clausio  # type: ignore[no-any-return]


def run_lightweight_gold_eval(state: AppState) -> dict[str, Any]:
    """Run strict evaluation over Dev, Held-Out, and Paraphrase splits using eval/scoring.py."""
    dev_qs = load_dev_questions()
    para_qs = load_paraphrase_questions()
    held_qs = load_heldout_questions()
    h_kb, h_ont, h_specs = load_heldout_workspace()

    dev_res = evaluate_split(
        state.kb,
        state.ontology,
        state.intent_specs,
        dev_qs,
        split_name="dev",
        use_fuzzy=state.settings.use_fuzzy,
        allow_clarification=state.settings.allow_clarification,
    )
    held_res = evaluate_split(
        h_kb,
        h_ont,
        h_specs,
        held_qs,
        split_name="heldout",
        use_fuzzy=state.settings.use_fuzzy,
        allow_clarification=state.settings.allow_clarification,
    )
    para_res = evaluate_split(
        state.kb,
        state.ontology,
        state.intent_specs,
        para_qs,
        split_name="paraphrase",
        use_fuzzy=state.settings.use_fuzzy,
        allow_clarification=state.settings.allow_clarification,
    )

    saved_payload: dict[str, Any] = {}
    saved_path = Path(ROOT / "eval" / "reports" / "results.json")
    if saved_path.is_file():
        saved_payload = json.loads(saved_path.read_text(encoding="utf-8"))

    splits_map = {
        sp["split"]: {
            "split": sp["split"],
            "total_questions": sp["total_questions"],
            "overall_accuracy": sp["overall_accuracy"],
            "accuracy_ci_95": sp["accuracy_ci_95"],
            "clause_f1": sp["clause_f1"],
            "clause_f1_ci_95": sp["clause_f1_ci_95"],
            "abstention_recall": sp["abstention_recall"],
            "wrong_confident_rate": sp["wrong_confident_rate"],
            "mean_latency_ms": sp["mean_latency_ms"],
        }
        for sp in (dev_res, held_res, para_res)
    }

    result: dict[str, Any] = {
        "evaluated": True,
        "scorer": "strict_v2",
        "total_questions": dev_res["total_questions"],
        "overall_accuracy": dev_res["overall_accuracy"],
        "accuracy_ci_95": dev_res["accuracy_ci_95"],
        "clause_f1": dev_res["clause_f1"],
        "abstention_rate_on_unanswerable": dev_res["abstention_recall"],
        "wrong_confident_rate": dev_res["wrong_confident_rate"],
        "mean_latency_ms": dev_res["mean_latency_ms"],
        "categories": dev_res["categories"],
        "failures": dev_res["failures"][:50],
        "splits": splits_map,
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
            "split_comparison.png",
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
