"""Hygiene & offline asset checks ensuring zero placeholders, emojis, light-theme leftovers, or remote fonts."""

from __future__ import annotations

import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
WEB_SRC = ROOT / "web" / "src"

FORBIDDEN_UI_STRINGS = [
    "lorem",
    "12.4k",
    "clausio pro",
    "upgrade to pro",
    "smarter. stronger. clausio",
    "load sample documents",
    "load the sample documents",
    "reload sample corpus",
    "data-theme='light'",
    'data-theme="light"',
    "https://fonts.googleapis.com",
    "https://fonts.gstatic.com",
]

_EMOJI_RE = re.compile(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]")


def test_web_ui_has_no_forbidden_placeholders_emojis_or_remote_fonts() -> None:
    """Ensure web/ contains zero reference-image bloat, emojis, light theme toggles, or external fonts."""
    files = (
        list(WEB_SRC.rglob("*.ts")) + list(WEB_SRC.rglob("*.tsx")) + list(WEB_SRC.rglob("*.css"))
    )
    files.append(ROOT / "web" / "index.html")
    hits: list[str] = []
    for fp in files:
        raw = fp.read_text(encoding="utf-8", errors="ignore")
        txt = raw.lower()
        for bad in FORBIDDEN_UI_STRINGS:
            if bad in txt:
                hits.append(f"{fp.relative_to(ROOT)} matched '{bad}'")
        if m := _EMOJI_RE.search(raw):
            hits.append(f"{fp.relative_to(ROOT)} contains forbidden emoji {m.group(0)!r}")
    assert not hits, f"Forbidden UI content detected: {hits}"
