"""Integration tests for all FastAPI REST endpoints and expanded CLI subcommands."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient
from typer.testing import CliRunner

from clausio.api.main import create_app
from clausio.cli import app as cli_app

ROOT = Path(__file__).resolve().parents[2]


def test_api_full_endpoint_surface(tmp_path: Path) -> None:
    app = create_app(preload_corpus=True, db_path=tmp_path / "api_surface.db")
    client = TestClient(app)

    # Bootstrap initial Admin session
    boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.test", "name": "Admin", "password": "StrongPassword123!"},
    )
    assert boot.status_code in {200, 201}
    assert boot.json()["user"]["role"] == "admin"

    # 1. Health & documents
    h = client.get("/health")
    assert h.status_code == 200
    assert h.json()["documents"] == 3
    assert h.json()["llm_enabled"] is False
    assert "X-Request-ID" in h.headers

    docs = client.get("/documents").json()
    assert len(docs) == 3
    d_detail = client.get("/documents/academic_regulations")
    assert d_detail.status_code == 200
    assert len(d_detail.json()["clauses"]) >= 40
    assert client.get("/documents/missing_doc").status_code == 404

    # 2. Upload new document
    up_file = tmp_path / "custom_policy.txt"
    up_file.write_text(
        "# Custom Policy\n1. Rules\n1.1 Applicants must pay a late registration fee of INR 999.\n",
        encoding="utf-8",
    )
    with up_file.open("rb") as fh:
        up_res = client.post("/documents", files={"file": ("custom_policy.txt", fh, "text/plain")})
    assert up_res.status_code == 200
    assert up_res.json()["document"]["id"] == "custom_policy"

    # 3. KB & Rules & Rule Studio test
    kb = client.get("/kb").json()
    assert len(kb["rules"]) >= 25
    rules_res = client.get("/rules").json()
    assert "rule " in rules_res["dsl_text"]

    bad_put = client.put("/rules", json={"dsl_text": "rule BAD:\n IF a(X) and b(X) THEN c(X)"})
    assert bad_put.status_code == 422

    good_put = client.put(
        "/rules",
        json={
            "dsl_text": 'rule R_API_ADD priority=5 source="9.1": IF extra_ok(S) THEN api_pass(S, yes)'
        },
    )
    assert good_put.status_code == 200
    assert good_put.json()["validation"]["valid"] is True

    test_res = client.post(
        "/rules/test",
        json={
            "dsl_text": "rule RT priority=5: IF student(S) AND score(S, X) AND X >= 50 THEN pass(S, yes)",
            "goal_query": "?- pass(me, Out).",
            "facts_dsl": ["student(me)", "score(me, 65)"],
        },
    )
    assert test_res.status_code == 200
    assert test_res.json()["answer"] == "true"

    # 4. Ask (natural language, typed querylang, multi-turn)
    ask_nat = client.post(
        "/ask",
        json={
            "question": "Am I eligible for the End-Semester Exam with 71% attendance and approved Medical Leave?",
            "session_id": "s_api",
            "extra_facts": [
                {
                    "id": "stu",
                    "predicate": "student",
                    "args": [{"term_type": "atom", "value": "me"}],
                }
            ],
        },
    ).json()
    assert ask_nat["answer_card"]["verdict"] == "yes"
    assert len(ask_nat["answer_card"]["citations"]) >= 1

    ask_ql = client.post(
        "/ask",
        json={
            "question": "?- exam_eligible(me, X) WITH student(me), attendance(me, 70), medical_leave_approved(me)."
        },
    ).json()
    assert ask_ql["answer_card"]["verdict"] == "yes"

    # Retract session fact cleanly
    ret = client.post(
        "/ask/session/s_api/retract",
        json={"predicate": "attendance"},
    )
    assert ret.status_code == 200
    assert all(f["predicate"] != "attendance" for f in ret.json()["session_facts"])

    # 5. What-If, Explain, Requirement, Consistency
    wi = client.post(
        "/whatif",
        json={
            "goal_predicate": "exam_eligible",
            "target_outcome": "yes",
            "scenario_facts": [
                {"predicate": "student", "value": True},
                {"predicate": "attendance", "value": 72},
            ],
            "compute_counterfactual": True,
        },
    ).json()
    assert wi["answer"] == "true"
    assert wi["counterfactual"] is not None

    exp = client.post(
        "/explain",
        json={
            "goal_predicate": "exam_eligible",
            "expected_outcome": "yes",
            "mode": "abduce",
            "scenario_facts": [
                {"predicate": "student", "value": True},
                {"predicate": "attendance", "value": 70},
            ],
        },
    ).json()
    assert len(exp["abduction"]) >= 1

    req = client.post(
        "/requirement",
        json={
            "goal_predicate": "course_passed",
            "target_predicate": "ese_marks",
            "domain_min": 0,
            "domain_max": 60,
            "scenario_facts": [{"predicate": "cia_marks", "value": 16}],
        },
    ).json()
    assert req["feasible"] is True
    assert req["min_value"] == 24.0

    cons = client.get("/consistency").json()
    assert "issues" in cons

    # 6. Extraction report & Review queue
    ext = client.get("/extraction/report").json()
    first_item_id = ext["academic_regulations"]["items"][0]["id"]
    rev_q = client.get("/review")
    assert rev_q.status_code == 200 and len(rev_q.json()) >= 1
    rev = client.post(f"/review/{first_item_id}", json={"action": "accept"})
    assert rev.status_code == 200
    assert rev.json()["item"]["status"] == "accepted"

    # 6b. Activity, KB export, Report pack zip
    act = client.get("/activity")
    assert act.status_code == 200 and len(act.json()) >= 1
    exp_kb = client.get("/kb/export")
    assert exp_kb.status_code == 200 and len(exp_kb.json()["rules"]) >= 25
    zip_res = client.get("/eval/report-pack.zip")
    assert zip_res.status_code == 200 and zip_res.headers["content-type"] == "application/zip"

    # 7. Settings & Eval
    st_get = client.get("/settings").json()
    assert st_get["llm"]["enabled"] is False
    st_put = client.put("/settings", json={**st_get, "abstention_threshold": 0.4})
    assert st_put.json()["abstention_threshold"] == 0.4

    ev = client.post("/eval/run").json()
    assert ev["total_questions"] >= 120
    assert ev["llm_enabled"] is False
    assert len(ev.get("history", [])) >= 1

    # 8. Delete document & Workspace reset (no demo loader)
    del_doc = client.delete("/documents/custom_policy")
    assert del_doc.status_code == 200
    assert del_doc.json()["deleted"] is True

    rst = client.post("/workspace/reset")
    assert rst.status_code == 200 and len(client.get("/documents").json()) == 0
    lds = client.post("/workspace/load-samples")
    assert lds.status_code == 200 and len(client.get("/documents").json()) == 3


def test_cli_extract_ask_explain_and_eval() -> None:
    runner = CliRunner()
    r_ext = runner.invoke(
        app=cli_app, args=["extract", str(ROOT / "data" / "corpus" / "academic_regulations.docx")]
    )
    assert r_ext.exit_code == 0
    assert "Extraction Report" in r_ext.stdout

    r_ask = runner.invoke(
        app=cli_app,
        args=[
            "ask",
            "What is the re-evaluation fee?",
            "--rules",
            str(ROOT / "rules" / "examples" / "corpus_bridge.rl"),
        ],
    )
    assert r_ask.exit_code == 0
    assert "Clausio Answer" in r_ask.stdout

    r_exp = runner.invoke(app=cli_app, args=["explain", "exam_eligible", "--mode", "abduce"])
    assert r_exp.exit_code == 0

    r_val = runner.invoke(
        app=cli_app, args=["validate", str(ROOT / "rules" / "examples" / "corpus_bridge.rl")]
    )
    assert r_val.exit_code == 0
    assert "Valid: True" in r_val.stdout

    r_con = runner.invoke(app=cli_app, args=["consistency"])
    assert r_con.exit_code == 0
    assert "Consistency Report" in r_con.stdout

    r_doc = runner.invoke(app=cli_app, args=["doctor"])
    assert r_doc.exit_code == 0
    assert "Clausio Doctor Self-Check" in r_doc.stdout
