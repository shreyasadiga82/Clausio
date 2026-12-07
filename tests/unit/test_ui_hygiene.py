"""Hygiene & offline asset checks ensuring zero fake/placeholder strings or remote fonts in web/."""

from __future__ import annotations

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
    "https://fonts.googleapis.com",
    "https://fonts.gstatic.com",
]


def test_web_ui_has_no_forbidden_placeholders_or_remote_fonts() -> None:
    """Ensure web/ contains zero reference-image bloat, fake counts, or external font CDNs."""
    files = (
        list(WEB_SRC.rglob("*.ts")) + list(WEB_SRC.rglob("*.tsx")) + list(WEB_SRC.rglob("*.css"))
    )
    files.append(ROOT / "web" / "index.html")
    hits: list[str] = []
    for fp in files:
        txt = fp.read_text(encoding="utf-8", errors="ignore").lower()
        for bad in FORBIDDEN_UI_STRINGS:
            if bad in txt:
                hits.append(f"{fp.relative_to(ROOT)} matched '{bad}'")
    assert not hits, f"Forbidden UI content detected: {hits}"
