"""Small deterministic utilities shared by pipeline stages."""

from __future__ import annotations

import hashlib
import json
import subprocess
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

from . import AGENT, ARM, MACHINE, SEED


def git_commit(root: Path | None = None) -> str:
    """Return the current Git commit or ``uncommitted`` if unavailable."""
    try:
        return subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=root, text=True,
            stderr=subprocess.DEVNULL,
        ).strip()
    except Exception:
        return "uncommitted"


def stamp(budget: int, commit: str | None = None) -> dict[str, Any]:
    """Build the provenance stamp required on result artifacts."""
    return {
        "arm": ARM,
        "agent": AGENT,
        "machine": MACHINE,
        "date": datetime.now(timezone.utc).isoformat(),
        "commit": commit or git_commit(),
        "seed": SEED,
        "budget": int(budget),
    }


def sha256(path: Path) -> str:
    """Hash a file without modifying it."""
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def load_manifest_for(corpus_dir: Path) -> tuple[dict[str, Any], dict[str, Any]]:
    """Load the sibling corpus manifest and index the selected corpus entries."""
    manifest_path = corpus_dir.parent / "corpus_manifest.json"
    if not manifest_path.exists():
        return {}, {}
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    entries = manifest.get(corpus_dir.name, [])
    return manifest, {entry["file"]: entry for entry in entries}


def manifest_match(path: Path, index: dict[str, Any]) -> bool:
    """Verify one IFC against its indexed manifest SHA-256."""
    entry = index.get(path.name)
    return bool(entry and entry.get("sha256") == sha256(path))


def safe_name(value: str | None, fallback: str) -> str:
    """Return a non-empty display name."""
    text = str(value or "").strip()
    return text or fallback


def json_dump(path: Path, value: Any) -> None:
    """Write deterministic human-readable JSON, creating parents."""
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, indent=2, ensure_ascii=False, sort_keys=False), encoding="utf-8")


def median(values: Iterable[float]) -> float:
    """Return a deterministic median or zero for an empty sequence."""
    data = sorted(values)
    if not data:
        return 0.0
    n = len(data)
    return float(data[n // 2]) if n % 2 else float((data[n // 2 - 1] + data[n // 2]) / 2)
