"""Shared local persistence helpers for Phase 4 daily-loop modules.

All files live under ``data/daily/`` and are written atomically (tmp -> replace)
so a crash never leaves a half-written JSON/Markdown file behind.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any


def read_json(path: Path, default: Any) -> Any:
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - missing/corrupt file -> default
        return default


def _write_atomic(path: Path, text: str) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(path)


def write_json(path: Path, payload: Any) -> None:
    _write_atomic(path, json.dumps(payload, ensure_ascii=False, indent=2))


def write_text(path: Path, text: str) -> None:
    _write_atomic(path, text)
