"""Phase 13 Playwright E2E UI verification: span highlight, follow-up, Why-not rule drawer, Teach Clausio."""

from __future__ import annotations

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest
from playwright.sync_api import sync_playwright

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


def _wait_health(base_url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            r = httpx.get(f"{base_url}/health", timeout=2.0)
            if r.status_code == 200:
                return
        except Exception:
            pass
        time.sleep(0.3)
    raise TimeoutError(f"Timed out waiting for {base_url}/health")


def test_phase13_depth_ui_flows(tmp_path: Path) -> None:
    """Verify exact sentence span highlighting, follow-up QA, Why-not rule drawer, and Teach Clausio UI."""
    dist_index = ROOT / "web" / "dist" / "index.html"
    assert dist_index.is_file(), "Production web bundle missing (run npm run build inside web/)"

    port = _free_port()
    base_url = f"http://127.0.0.1:{port}"
    env = {k: v for k, v in os.environ.items() if k != "CLAUSIO_AUTH"}
    env["CLAUSIO_DB_PATH"] = str(tmp_path / "p13_e2e.db")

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
        _wait_health(base_url)
        browser_exe = _find_browser_exe()
        if not browser_exe:
            pytest.skip("No Chromium/Edge executable available")

        console_errors: list[str] = []
        page_errors: list[str] = []

        with sync_playwright() as pw:
            browser = pw.chromium.launch(executable_path=browser_exe, headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            page.goto(f"{base_url}/ask", wait_until="networkidle")
            textarea = page.locator("textarea").first
            textarea.fill("Am I eligible for the End-Semester Exam with 70% attendance?")
            page.get_by_role("button", name="Send question").click()
            page.get_by_text("Not Eligible / No").wait_for(timeout=15000)

            # 1. Exact span highlighting in Source Viewer
            cit_btn = page.locator("button:has-text('Cl.')").first
            cit_btn.click()
            page.locator("#clausio-highlighted-span").wait_for(timeout=10000)
            page.keyboard.press("Escape")

            # 2. Multi-turn follow-up ("and if my attendance were 80?")
            textarea.fill("and if my attendance were 80?")
            page.get_by_role("button", name="Send question").click()
            page.get_by_text("Eligible / Yes").wait_for(timeout=15000)

            # 3. Proof Tree interactive "Why not this rule?"
            page.get_by_role("tab", name="Proof").click()
            page.locator("[role='treeitem']").first.click()
            page.get_by_role("button", name="Why not this rule?").click()
            page.get_by_text("Rule Diagnostic").wait_for(timeout=10000)

            # 4. Teach Clausio DSL authoring & before/after diff
            page.get_by_role("button", name="Teach Clausio").last.click()
            page.get_by_label("Question to re-evaluate").fill(
                "Am I eligible for the End-Semester Exam with 59% attendance?"
            )
            page.get_by_label("Teach rule DSL").fill(
                'rule R_P13_UI kind=strict priority=15 source="manual":\n  IF attendance(S, A) AND A >= 59\n  THEN exam_eligible(S, yes)'
            )
            page.get_by_role("button", name="Apply Rule & Re-Ask").click()
            page.get_by_text("After · Changed").wait_for(timeout=15000)

            browser.close()

        assert not console_errors, f"Console errors: {console_errors}"
        assert not page_errors, f"Page errors: {page_errors}"
    finally:
        proc.terminate()
        proc.wait(timeout=5)
