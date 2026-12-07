"""Playwright browser UI suite testing Auth, Admin/User role separation, live SSE sync, dark/light screenshots."""

from __future__ import annotations

import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
SCREENSHOT_DIR = ROOT / "docs" / "report_pack" / "ui"

CHROME_CANDIDATES = [
    Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe"),
    Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe"),
]


def _find_browser_exe() -> str | None:
    for p in CHROME_CANDIDATES:
        if p.is_file():
            return str(p)
    return None


def _wait_http(url: str, timeout: float = 25.0) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(url, timeout=2) as resp:
                if resp.status == 200:
                    return
        except Exception:
            time.sleep(0.4)
    raise TimeoutError(f"Timed out waiting for {url}")


def test_playwright_auth_rbac_sync_and_screens(tmp_path: Path) -> None:
    """Test first-run Admin bootstrap, live doc ingestion, Admin screens, User RBAC isolation, and screenshots."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    browser_exe = _find_browser_exe()
    if browser_exe is None:
        pytest.skip("No local Chrome/Edge executable found for headless browser verification.")

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)
    db_file = tmp_path / "playwright_clausio.db"

    api_port = 8019
    web_port = 5179
    api_env = {**os.environ, "CLAUSIO_DB_PATH": str(db_file)}
    api_proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "clausio.api.main:app",
            "--host",
            "127.0.0.1",
            "--port",
            str(api_port),
        ],
        cwd=str(ROOT),
        env=api_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    npm_exe = "npm.cmd" if os.name == "nt" else "npm"
    web_env = {**os.environ, "VITE_API_TARGET": f"http://127.0.0.1:{api_port}"}
    web_proc = subprocess.Popen(
        [npm_exe, "run", "dev", "--", "--host", "127.0.0.1", "--port", str(web_port)],
        cwd=str(ROOT / "web"),
        env=web_env,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )

    try:
        _wait_http(f"http://127.0.0.1:{api_port}/health", timeout=25.0)
        _wait_http(f"http://127.0.0.1:{web_port}/", timeout=25.0)

        with sync_playwright() as p:
            browser = p.chromium.launch(executable_path=browser_exe, headless=True)
            context = browser.new_context(viewport={"width": 1440, "height": 900})
            page = context.new_page()

            console_errors: list[str] = []
            page_errors: list[str] = []
            page.on(
                "console",
                lambda msg: console_errors.append(msg.text) if msg.type == "error" else None,
            )
            page.on("pageerror", lambda err: page_errors.append(str(err)))

            # 1. Verify clean first-run boot shows Initial Admin Setup (zero demo data)
            page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
            page.wait_for_selector("text=Initial Admin Setup", timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "auth_bootstrap_dark.png"), full_page=False)

            page.fill("input[placeholder='Lead Administrator']", "Lead Admin")
            page.fill("input[placeholder='admin@organization.org']", "admin@clausio.local")
            pw_inputs = page.locator("input[type='password']")
            pw_inputs.nth(0).fill("AdminSecret123!")
            pw_inputs.nth(1).fill("AdminSecret123!")
            page.click("button:has-text('Create Administrator Account')")

            # Confirm clean empty workspace (zero demo data)
            page.wait_for_selector("text=Workspace has no documents yet", timeout=10000)
            body_text = page.inner_text("body")
            for bad in ("Clausio Pro", "Upgrade to Pro", "Load the sample documents", "12.4K"):
                assert bad not in body_text, f"Forbidden text leaked: {bad}"

            # 2. Admin uploads a real policy document via Upload Docs
            page.click("button:has-text('Upload Documents')")
            page.wait_for_selector("input[type='file']", state="attached", timeout=6000)
            page.set_input_files(
                "input[type='file']",
                str(ROOT / "data" / "corpus" / "academic_regulations.docx"),
            )
            page.wait_for_selector("text=academic_regulations", timeout=15000)

            # Confirm live Home workspace populated strictly from uploaded doc
            page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
            page.wait_for_selector("text=Ask. Reason.", timeout=10000)
            page.wait_for_selector("text=Synced", timeout=10000)

            admin_routes = [
                ("home", "/"),
                ("ask", "/ask"),
                ("kb", "/kb"),
                ("rules", "/rules"),
                ("whatif", "/whatif"),
                ("consistency", "/consistency"),
                ("eval", "/eval"),
                ("upload", "/upload"),
                ("users", "/users"),
                ("settings", "/settings"),
            ]

            for theme in ("dark", "light"):
                for name, path in admin_routes:
                    page.goto(f"http://127.0.0.1:{web_port}{path}", wait_until="networkidle")
                    page.evaluate(
                        f"document.documentElement.setAttribute('data-theme', '{theme}'); "
                        f"window.localStorage.setItem('clausio.theme', '{theme}');"
                    )
                    if name == "ask" and theme == "dark":
                        box = page.locator("[data-clausio-ask-input]")
                        box.fill(
                            "What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"
                        )
                        box.press("Enter")
                        page.wait_for_selector("text=Reasoning Steps", timeout=10000)
                    page.wait_for_timeout(400)
                    page.screenshot(
                        path=str(SCREENSHOT_DIR / f"{name}_{theme}.png"),
                        full_page=False,
                    )

            # Responsive check
            for vw, vh in ((1920, 1080), (1280, 800), (1024, 768)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                assert not overflow, f"Horizontal overflow at {vw}x{vh}"

            # 3. Sign out & Register Standard User -> verify separated User Portal + live sync
            page.set_viewport_size({"width": 1440, "height": 900})
            page.click("button[aria-label='Sign out']")
            page.wait_for_selector("text=Single Sign-On Providers", timeout=10000)
            page.screenshot(path=str(SCREENSHOT_DIR / "auth_login_dark.png"), full_page=False)

            page.click("div[role='radiogroup'] button:has-text('Register'), button:has-text('Register')")
            page.fill("input[placeholder='Your name']", "Alex Student")
            page.fill("input[placeholder='you@domain.com']", "student@clausio.local")
            page.fill("input[placeholder='At least 8 characters']", "StudentPass123!")
            page.click("button:has-text('Create Standard Account')")

            page.wait_for_selector("text=User Portal", timeout=10000)
            nav_text = page.locator("aside nav").inner_text()
            for admin_item in ("Knowledge Base", "Rule Studio", "Users & Roles", "Evaluation", "Upload Docs"):
                assert admin_item not in nav_text, f"Admin link exposed to user: {admin_item}"
            for user_item in ("Home", "Ask & Verify", "What-If Simulator", "My History", "Account"):
                assert user_item in nav_text, f"User nav missing: {user_item}"

            # Verify role guard redirects /kb cleanly to Home with zero 403 errors
            page.goto(f"http://127.0.0.1:{web_port}/kb", wait_until="networkidle")
            page.wait_for_selector("text=User Portal", timeout=8000)
            assert page.url.endswith("/") or page.url.endswith("/home")

            page.screenshot(path=str(SCREENSHOT_DIR / "user_home_dark.png"), full_page=False)

            # User asks a question and sees it in My History
            page.click("aside nav button:has-text('Ask & Verify')")
            box = page.locator("[data-clausio-ask-input]")
            box.fill("What is the minimum attendance requirement for End-Semester Exams?")
            box.press("Enter")
            page.wait_for_selector("text=Reasoning Steps", timeout=10000)

            page.click("aside nav button:has-text('My History')")
            page.wait_for_selector("text=What is the minimum attendance requirement", timeout=8000)
            page.screenshot(path=str(SCREENSHOT_DIR / "user_history_dark.png"), full_page=False)

            assert not page_errors, f"Uncaught page errors: {page_errors}"
            assert not console_errors, f"Browser console errors: {console_errors}"
            browser.close()
    finally:
        for proc in (web_proc, api_proc):
            proc.terminate()
            try:
                proc.wait(timeout=4)
            except subprocess.TimeoutExpired:
                proc.kill()
