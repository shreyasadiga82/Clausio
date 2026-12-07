"""Playwright browser UI suite testing all 10 routes in dark & light themes and saving report screenshots."""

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


def test_playwright_all_screens_dark_and_light_screenshots() -> None:
    """Render every route in both themes, interact cleanly, assert zero console errors, save PNGs."""
    sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright
    browser_exe = _find_browser_exe()
    if browser_exe is None:
        pytest.skip("No local Chrome/Edge executable found for headless browser verification.")

    SCREENSHOT_DIR.mkdir(parents=True, exist_ok=True)

    api_port = 8019
    web_port = 5179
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

            # Verify Home loads real corpus metrics & zero forbidden strings
            page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
            page.wait_for_selector("h1:has-text('Clausio')", timeout=10000)
            body_text = page.inner_text("body")
            assert "Ask. Reason." in body_text
            for bad in ("Clausio Pro", "Upgrade to Pro", "Smarter. Stronger. Clausio", "12.4K"):
                assert bad not in body_text, f"Forbidden text leaked on Home: {bad}"

            routes = [
                ("home", "/"),
                ("ask", "/ask"),
                ("kb", "/kb"),
                ("rules", "/rules"),
                ("whatif", "/whatif"),
                ("consistency", "/consistency"),
                ("eval", "/eval"),
                ("upload", "/upload"),
                ("settings", "/settings"),
                ("styleguide", "/styleguide"),
            ]

            for theme in ("dark", "light"):
                for name, path in routes:
                    page.goto(f"http://127.0.0.1:{web_port}{path}", wait_until="networkidle")
                    page.evaluate(
                        f"document.documentElement.setAttribute('data-theme', '{theme}'); "
                        f"window.localStorage.setItem('clausio.theme', '{theme}');"
                    )
                    # Trigger a real question on Ask in dark mode to capture populated proof & citations
                    if name == "ask" and theme == "dark":
                        box = page.locator("[data-clausio-ask-input]")
                        box.fill(
                            "What if my attendance is 68% and I obtain Dean-approved Medical Leave — will I be allowed to take the End-Semester Exam?"
                        )
                        box.press("Enter")
                        page.wait_for_selector("text=Reasoning Steps", timeout=10000)
                    page.wait_for_timeout(450)
                    page.screenshot(
                        path=str(SCREENSHOT_DIR / f"{name}_{theme}.png"),
                        full_page=False,
                    )

            # Check responsive desktop widths without horizontal overflow
            for vw, vh in ((1920, 1080), (1280, 800), (1024, 768)):
                page.set_viewport_size({"width": vw, "height": vh})
                page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
                overflow = page.evaluate("document.documentElement.scrollWidth > window.innerWidth")
                assert not overflow, f"Horizontal overflow at {vw}x{vh}"

            # Deep interactive verification at 1440x900
            page.set_viewport_size({"width": 1440, "height": 900})
            page.goto(f"http://127.0.0.1:{web_port}/", wait_until="networkidle")
            page.locator("section button:has-text('End-Semester')").first.click()
            page.wait_for_selector("text=Reasoning Steps", timeout=8000)
            page.wait_for_timeout(300)
            # Ensure StrictMode does NOT duplicate the hero prefill submission
            assert page.locator("text=Reasoning Steps").count() == 1

            # Verify Ask interactive drawer, proof node, exceptions, fact retraction, clarification, and abstention
            page.locator("button:has-text('Show proof tree')").click()
            page.wait_for_selector("[role='tree']", timeout=4000)
            page.locator("[role='treeitem']").first.click()
            assert page.locator("text=Selected Node").is_visible()

            page.locator("button:has-text('Exceptions Considered')").click()
            assert page.locator("text=defeated").first.is_visible()

            page.locator("button:has-text('Cl. 4.3')").first.click()
            page.wait_for_selector("#clausio-highlighted-clause", timeout=5000)
            page.locator("button[aria-label='Close drawer']").click()

            # Retract fact from Inspector Facts tab
            page.locator("[role='tab']:has-text('Facts')").click()
            page.locator("button[aria-label^='Retract']").first.click()
            page.wait_for_timeout(300)

            # KB Explorer graph + tabs + Open Source Clause
            page.goto(f"http://127.0.0.1:{web_port}/kb", wait_until="networkidle")
            page.wait_for_selector("[aria-label='Knowledge graph canvas'] canvas", timeout=8000)
            page.get_by_role("button", name="Hierarchy", exact=True).click()
            page.get_by_role("button", name="Force", exact=True).click()
            assert page.locator("button:has-text('Open Source Clause')").is_visible()

            # Rule Studio tester
            page.goto(f"http://127.0.0.1:{web_port}/rules", wait_until="networkidle")
            page.wait_for_selector(".cm-editor", timeout=8000)
            page.locator("button:has-text('Run Test Query')").click()
            page.wait_for_selector("text=answer: true", timeout=8000)

            # WhatIf compare + Requirement solver
            page.goto(f"http://127.0.0.1:{web_port}/whatif", wait_until="networkidle")
            page.wait_for_selector("text=Simulation Verdict", timeout=8000)
            page.locator("button:has-text('Pin & Compare')").click()
            assert page.locator("text=Scenario A vs Current").is_visible()
            page.locator("[role='tab']:has-text('Requirement Solver')").click()
            page.locator("button:has-text('Solve Bounds')").click()
            page.wait_for_selector("text=Solved requirement", timeout=8000)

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
