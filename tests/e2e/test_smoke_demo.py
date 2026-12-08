"""Phase 10 single-port Demo Mode smoke suite: fresh random port, zero .env, full API + Playwright verification."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
from docx import Document as DocxDocument
from reportlab.pdfgen import canvas

ROOT = Path(__file__).resolve().parents[2]

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
    Path("/usr/bin/google-chrome"),
    Path("/usr/bin/chromium"),
    Path("/usr/bin/chromium-browser"),
]


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _find_browser_exe() -> str | None:
    for p in CHROME_CANDIDATES:
        if p.is_file():
            return str(p)
    return None


def _wait_health(base_url: str, timeout: float = 25.0) -> dict[str, object]:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=2.0)
            if r.status_code == 200:
                return dict(r.json())
        except Exception:
            pass
        time.sleep(0.35)
    raise TimeoutError(f"Timed out waiting for {base_url}/health")


def test_smoke_single_port_demo_mode(tmp_path: Path) -> None:
    """Boot demo server on a random port (no .env, no Vite) and verify API + Playwright UI flows."""
    dist_index = ROOT / "web" / "dist" / "index.html"
    assert dist_index.is_file(), "Production web bundle missing (run npm run build inside web/)"

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    db_path = tmp_path / "smoke_demo.db"

    env = {k: v for k, v in os.environ.items() if k != "CLAUSIO_AUTH"}
    env["CLAUSIO_DB_PATH"] = str(db_path)

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "clausio.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
        ],
        cwd=str(ROOT),
        env=env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        health = _wait_health(base_url)
        assert health["status"] == "ok"
        assert health["demo_mode"] is True
        assert health["require_auth"] is False
        assert health["documents"] == 3
        assert int(str(health["clauses"])) > 0
        assert int(str(health["rules"])) > 0
        assert int(str(health["facts"])) > 0
        assert health["llm_enabled"] is False

        with httpx.Client(base_url=base_url, timeout=15.0) as client:
            # 1. Ask 5 diverse questions directly via API
            api_questions = [
                ("What is the minimum attendance to appear in examinations?", "yes", False),
                (
                    "Can a student with 68% attendance and approved Medical Leave sit the exam?",
                    "yes",
                    False,
                ),
                ("What is the re-evaluation fee?", "value", False),
                ("What is the hostel curfew time?", "value", False),
                ("What is the Mars visa application fee?", "abstain", True),
            ]
            for q, _exp_v, exp_abstain in api_questions:
                res = client.post("/ask", json={"question": q})
                assert res.status_code == 200
                card = res.json()["answer_card"]
                assert card["abstained"] is exp_abstain, f"Unexpected abstain state on: {q}"

            # 2. What-If, Requirement Solver, and Consistency endpoints
            wi = client.post(
                "/whatif",
                json={
                    "goal_predicate": "exam_eligible",
                    "subject": "me",
                    "target_outcome": "yes",
                    "scenario_facts": [
                        {"predicate": "attendance", "subject": "me", "value": 80, "unit": "%"},
                        {"predicate": "lab_attendance", "subject": "me", "value": 85, "unit": "%"},
                    ],
                    "compute_counterfactual": True,
                },
            )
            assert wi.status_code == 200
            assert wi.json()["answer"] in {"yes", "no", "conflict", "unknown"}

            req = client.post(
                "/requirement",
                json={
                    "goal_predicate": "exam_eligible",
                    "target_predicate": "attendance",
                    "subject": "me",
                    "expected_outcome": "yes",
                    "domain_min": 0,
                    "domain_max": 100,
                    "scenario_facts": [
                        {"predicate": "lab_attendance", "subject": "me", "value": 85, "unit": "%"}
                    ],
                },
            )
            assert req.status_code == 200
            req_body = req.json()
            assert "min_value" in req_body and "feasible" in req_body

            cons = client.get("/consistency")
            assert cons.status_code == 200
            assert "issues" in cons.json()

            # 3. Upload resilience: valid DOCX, valid PDF, valid TXT, invalid ext, 0-byte, >20 MB
            new_docx = tmp_path / "smoke_travel_policy.docx"
            doc = DocxDocument()
            doc.add_heading("Staff Travel Policy", level=1)
            doc.add_paragraph("1.1 Maximum daily hotel allowance is 4500 INR.")
            doc.add_paragraph("1.2 Business class travel for domestic flights is not permitted.")
            doc.save(new_docx)
            with new_docx.open("rb") as fh:
                r_docx = client.post(
                    "/documents",
                    files={
                        "file": (
                            "smoke_travel_policy.docx",
                            fh,
                            "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
                        )
                    },
                )
            assert r_docx.status_code == 200

            q_new = client.post(
                "/ask", json={"question": "What is the maximum daily hotel allowance?"}
            ).json()
            assert q_new["answer_card"]["abstained"] is False
            assert "4500" in q_new["answer_card"]["one_line_answer"]

            new_pdf = tmp_path / "smoke_memo.pdf"
            c = canvas.Canvas(str(new_pdf))
            c.drawString(72, 740, "1.1 Badge Replacement Fee: 250 INR.")
            c.save()
            with new_pdf.open("rb") as fh:
                r_pdf = client.post(
                    "/documents", files={"file": ("smoke_memo.pdf", fh, "application/pdf")}
                )
            assert r_pdf.status_code == 200

            new_txt = tmp_path / "smoke_note.txt"
            new_txt.write_text("1.1 Maximum locker loan period is 14 days.\n", encoding="utf-8")
            with new_txt.open("rb") as fh:
                r_txt = client.post(
                    "/documents", files={"file": ("smoke_note.txt", fh, "text/plain")}
                )
            assert r_txt.status_code == 200

            r_bad_ext = client.post(
                "/documents", files={"file": ("virus.exe", b"MZ...", "application/octet-stream")}
            )
            assert r_bad_ext.status_code == 400

            r_empty = client.post("/documents", files={"file": ("empty.txt", b"", "text/plain")})
            assert r_empty.status_code == 400

            oversized = b"x" * (20 * 1024 * 1024 + 256)
            r_big = client.post(
                "/documents", files={"file": ("too_big.txt", oversized, "text/plain")}
            )
            assert r_big.status_code == 413

            # 4. Export KB, Reset Workspace, Load Samples, Import KB
            snap = client.get("/kb/export").json()
            assert len(snap["rules"]) > 0
            assert client.post("/workspace/reset").status_code == 200
            assert client.get("/health").json()["documents"] == 0
            assert client.post("/workspace/load-samples").status_code == 200
            assert client.get("/health").json()["documents"] == 3
            assert (
                client.post(
                    "/kb/import", json={"facts": snap["facts"], "rules": snap["rules"]}
                ).status_code
                == 200
            )

        # 5. Headless Browser Smoke Checks across Demo Mode SPA served by FastAPI
        browser_exe = _find_browser_exe()
        if browser_exe is not None:
            from playwright.sync_api import sync_playwright

            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=browser_exe, headless=True)
                context = browser.new_context(viewport={"width": 1440, "height": 900})
                page = context.new_page()

                console_errors: list[str] = []
                page_errors: list[str] = []
                bad_responses: list[str] = []
                allow_422 = False

                def _on_console(msg: object) -> None:
                    m_type = getattr(msg, "type", "")
                    m_text = str(getattr(msg, "text", ""))
                    if m_type == "error" and not (allow_422 and "status of 422" in m_text):
                        console_errors.append(m_text)

                page.on("console", _on_console)
                page.on("pageerror", lambda err: page_errors.append(str(err)))
                page.on(
                    "response",
                    lambda resp: (
                        bad_responses.append(f"{resp.status} {resp.url}")
                        if resp.status >= 400 and not (allow_422 and resp.status == 422)
                        else None
                    ),
                )
                seen_urls: list[str] = []
                page.on(
                    "requestfinished",
                    lambda req: seen_urls.append(f"OK:{req.url.replace(base_url, '')}"),
                )
                page.on(
                    "requestfailed",
                    lambda req: seen_urls.append(
                        f"FAIL:{req.url.replace(base_url, '')}:{req.failure}"
                    ),
                )

                # Load Home directly (zero login screen, 3 docs loaded, dark theme persisted)
                page.goto(base_url, wait_until="domcontentloaded")
                page.wait_for_selector("text=Demo Workspace", timeout=15000)
                assert page.locator("text=Sign out").count() == 0
                assert page.locator("text=Initial Admin Setup").count() == 0
                assert (
                    page.evaluate("() => document.documentElement.getAttribute('data-theme')")
                    == "dark"
                )
                page.reload(wait_until="domcontentloaded")
                page.wait_for_selector("text=Demo Workspace", timeout=15000)
                assert page.evaluate("() => localStorage.getItem('clausio.theme')") == "dark"

                # Deep-link refresh across every Demo route & horizontal overflow check
                for route_path in (
                    "/",
                    "/ask",
                    "/whatif",
                    "/kb",
                    "/rules",
                    "/consistency",
                    "/eval",
                    "/upload",
                    "/settings",
                ):
                    page.goto(f"{base_url}{route_path}", wait_until="domcontentloaded")
                    page.wait_for_selector("aside[aria-label='Primary navigation']", timeout=15000)
                    page.reload(wait_until="domcontentloaded")
                    page.wait_for_selector("aside[aria-label='Primary navigation']", timeout=15000)
                    overflow = page.evaluate(
                        "() => document.documentElement.scrollWidth > window.innerWidth + 1"
                    )
                    assert not overflow, f"Horizontal overflow on {route_path}"

                # Ask 5 questions in UI
                page.goto(f"{base_url}/ask", wait_until="domcontentloaded")
                ask_input = page.locator("[data-clausio-ask-input]")
                ask_input.wait_for(state="visible", timeout=15000)
                for q in [
                    "What is the minimum attendance to sit exams?",
                    "Can a student with 68% attendance and approved Medical Leave sit the exam?",
                    "What is the re-evaluation fee?",
                    "What is the hostel curfew time?",
                    "What is the cafeteria pizza price?",
                ]:
                    ask_input.fill(q)
                    ask_input.press("Enter")
                    page.wait_for_timeout(450)
                assert (
                    page.locator("text=abstains").count() >= 1
                    or page.locator("text=Abstention").count() >= 1
                )

                # What-If & Requirement Solver in UI
                page.goto(f"{base_url}/whatif", wait_until="domcontentloaded")
                page.wait_for_selector("aside[aria-label='Primary navigation']", timeout=15000)
                page.wait_for_timeout(1200)
                if page.locator("button:has-text('Run Simulation')").count() == 0:
                    srv_h = httpx.get(f"{base_url}/health").json()
                    srv_d = httpx.get(f"{base_url}/documents").json()
                    raise AssertionError(
                        f"What-If missing Run Simulation at {page.url}. Health={srv_h} DocsCount={len(srv_d)} "
                        f"Console={console_errors} PageErr={page_errors} Bad={bad_responses} "
                        f"Body={page.inner_text('body')[:400]}"
                    )
                page.click("button:has-text('Run Simulation')")
                page.wait_for_timeout(350)
                page.click("button:has-text('Requirement Solver')")
                page.wait_for_timeout(250)

                # Rule Studio syntax error test
                page.goto(f"{base_url}/rules", wait_until="domcontentloaded")
                page.wait_for_selector("button:has-text('Validate & Apply')", timeout=15000)
                allow_422 = True
                editor = page.locator(".cm-content")
                if editor.count() > 0:
                    editor.first.click()
                    page.keyboard.press("Control+a")
                    page.keyboard.type("broken_rule(X :- .")
                    page.click("button:has-text('Validate & Apply')")
                    page.wait_for_selector("text=Rule DSL / Validation Error", timeout=6000)
                allow_422 = False

                # Command Palette, keyboard shortcut (?), and Home empty -> Load Samples flow
                page.goto(base_url, wait_until="domcontentloaded")
                page.wait_for_selector("text=Demo Workspace", timeout=15000)
                page.keyboard.press("?")
                page.wait_for_selector("text=Keyboard Shortcuts", timeout=5000)
                page.keyboard.press("Escape")
                page.keyboard.press("Control+k")
                page.wait_for_timeout(250)
                page.keyboard.press("Escape")

                # Reset workspace in Settings UI and Load Samples back cleanly
                page.goto(f"{base_url}/settings", wait_until="domcontentloaded")
                page.wait_for_selector("aside[aria-label='Primary navigation']", timeout=15000)
                page.wait_for_timeout(1500)
                if page.locator("button:has-text('Reset Workspace')").count() == 0:
                    raise AssertionError(
                        f"Settings missing Reset Workspace at {page.url}. "
                        f"Console={console_errors} PageErr={page_errors} Bad={bad_responses} "
                        f"Body={page.inner_text('body')[:500]}"
                    )
                page.click("button:has-text('Reset Workspace')")
                page.wait_for_selector("button:has-text('Reset Workspace') >> nth=1", timeout=5000)
                page.locator("button:has-text('Reset Workspace')").last.click()
                page.wait_for_timeout(450)
                page.click("button:has-text('Load Samples')")
                page.wait_for_timeout(700)

                browser.close()
                assert not console_errors, f"Console errors: {console_errors}"
                assert not page_errors, f"Uncaught page errors: {page_errors}"
                assert not bad_responses, f"Unexpected HTTP >= 400 responses: {bad_responses}"
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=8)
        except subprocess.TimeoutExpired:
            proc.kill()
