"""CI integrity guard verifying frozen benchmark splits and question datasets are unaltered."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


def _verify_manifest(manifest_rel: str) -> None:
    manifest = ROOT / manifest_rel
    assert manifest.is_file(), f"Missing frozen hash manifest: {manifest_rel}"
    lines = [
        ln.strip()
        for ln in manifest.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.strip().startswith("#")
    ]
    assert lines, f"Empty hash manifest: {manifest_rel}"
    for line in lines:
        expected_hash, rel_path = line.split(None, 1)
        target = ROOT / rel_path.strip()
        assert target.is_file(), f"Frozen file missing: {rel_path}"
        actual_hash = hashlib.sha256(target.read_bytes()).hexdigest()
        assert actual_hash == expected_hash, (
            f"Frozen split file modified without updating hash: {rel_path} "
            f"(expected {expected_hash}, got {actual_hash})"
        )


def test_frozen_dev_gold_hashes() -> None:
    _verify_manifest("data/gold/FROZEN.sha256")


def test_frozen_heldout_split_hashes_and_coverage() -> None:
    _verify_manifest("data/heldout/FROZEN.sha256")
    data = json.loads((ROOT / "data/heldout/heldout_questions.json").read_text(encoding="utf-8"))
    qs = data["questions"]
    assert len(qs) >= 60
    cats = {q["category"] for q in qs}
    assert len(cats) >= 8


def test_frozen_paraphrase_split_hashes_and_coverage() -> None:
    _verify_manifest("data/eval/FROZEN.sha256")
    data = json.loads((ROOT / "data/eval/paraphrase_questions.json").read_text(encoding="utf-8"))
    qs = data["questions"]
    assert len(qs) >= 60
