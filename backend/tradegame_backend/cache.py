from __future__ import annotations

import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd


class KlineCache:
    """Parquet + JSON sidecar cache for daily bars.

    Every fetch is cached on disk so the app works offline after the first
    successful download, and so later research steps can reuse the same data.
    """

    def __init__(self, cache_dir: Path) -> None:
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.Lock()

    @staticmethod
    def _safe_key(key: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_.-]+", "_", key)

    def _paths(self, key: str) -> tuple[Path, Path]:
        base = self._safe_key(key)
        return self.cache_dir / f"{base}.parquet", self.cache_dir / f"{base}.json"

    def read(self, key: str, max_age_hours: float) -> tuple[pd.DataFrame, dict] | None:
        parquet_path, meta_path = self._paths(key)
        if not parquet_path.exists() or not meta_path.exists():
            return None
        try:
            meta = json.loads(meta_path.read_text(encoding="utf-8"))
            fetched_at = datetime.fromisoformat(meta["fetched_at"])
            if fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            age_hours = (datetime.now(timezone.utc) - fetched_at).total_seconds() / 3600
            if age_hours > max_age_hours:
                return None
            frame = pd.read_parquet(parquet_path)
            if frame.empty:
                return None
            return frame, meta
        except Exception:
            return None

    def write(self, key: str, frame: pd.DataFrame, meta: dict) -> None:
        parquet_path, meta_path = self._paths(key)
        with self._lock:
            tmp_parquet = parquet_path.with_suffix(".parquet.tmp")
            tmp_meta = meta_path.with_suffix(".json.tmp")
            frame.to_parquet(tmp_parquet, index=False)
            tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp_parquet.replace(parquet_path)
            tmp_meta.replace(meta_path)

    def stats(self) -> dict:
        files = sorted(self.cache_dir.glob("*.parquet"))
        total_bytes = sum(path.stat().st_size for path in files)
        latest = max((path.stat().st_mtime for path in files), default=None)
        return {
            "files": len(files),
            "size_mb": round(total_bytes / (1024 * 1024), 2),
            "latest_updated": (
                datetime.fromtimestamp(latest, tz=timezone.utc).astimezone().isoformat(timespec="seconds")
                if latest
                else None
            ),
        }
