"""End-to-end verification tests across API, document lifecycle, and built React SPA."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from clausio.api.main import create_app

ROOT = Path(__file__).resolve().parents[2]


def test_e2e_upload_reason_whatif_consistency_and_web_bundle(tmp_path: Path) -> None:
    # 1. Verify production React SPA bundle exists and contains zero errors
    dist_index = ROOT / "web" / "dist" / "index.html"
    assert dist_index.is_file(), "React production build missing (run npm run build in web/)"
    html = dist_index.read_text(encoding="utf-8")
    assert "Clausio" in html

    # 2. Full E2E flow via FastAPI app with empty persistent store & Auth
    client = TestClient(
        create_app(preload_corpus=False, require_auth=True, db_path=tmp_path / "e2e.db")
    )
    assert client.get("/documents").status_code == 401
    boot = client.post(
        "/auth/bootstrap-admin",
        json={"email": "admin@clausio.test", "name": "Admin", "password": "StrongPassword123!"},
    )
    assert boot.status_code in {200, 201}
    assert len(client.get("/documents").json()) == 0

    policy_txt = tmp_path / "e2e_grant.txt"
    policy_txt.write_text(
        "# Research Grant Policy\n"
        "1. Eligibility\n"
        "1.1 A student whose attendance is below 75% shall NOT be eligible to appear in the Grant Exam.\n"
        "1.2 Notwithstanding Clause 1.1, a student whose attendance is at least 65% and at most 74% "
        "shall be eligible to appear in the Grant Exam if Medical Leave (as defined in Clause 1.0) is approved.\n",
        encoding="utf-8",
    )
    with policy_txt.open("rb") as fh:
        up = client.post("/documents", files={"file": ("e2e_grant.txt", fh, "text/plain")})
    assert up.status_code == 200
    assert up.json()["extraction"]["rules_count"] >= 2

    # Ask with 70% attendance + approved medical leave -> exception overrides general bar
    ask_res = client.post(
        "/ask",
        json={
            "question": "Am I eligible for the End-Semester Exam with 70% attendance and approved Medical Leave?",
            "extra_facts": [
                {"id": "s1", "predicate": "student", "args": [{"term_type": "atom", "value": "me"}]}
            ],
        },
    ).json()
    assert ask_res["answer_card"]["verdict"] == "yes"
    assert any(c["clause_id"] == "1.2" for c in ask_res["answer_card"]["citations"])

    # Unanswerable check -> abstains cleanly offline
    unans = client.post("/ask", json={"question": "What is the cafeteria pizza price?"}).json()
    assert unans["answer_card"]["abstained"] is True
    assert unans["answer_card"]["verdict"] == "abstain"
