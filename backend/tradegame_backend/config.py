from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path

APP_NAME = "Trade Game"
# Packaged Electron passes the package.json version through this env var so the
# backend health/diagnostics always match the installed app version.
APP_VERSION = os.environ.get("TRADEGAME_APP_VERSION") or "0.1.0"


def _repo_root() -> Path:
    # backend/tradegame_backend/config.py -> repo root
    return Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Settings:
    """Runtime configuration. All state lives under `data_dir`."""

    data_dir: Path
    docs_dir: Path
    force_demo: bool = False
    cache_ttl_hours: float = 6.0
    history_start: str = "2018-01-01"

    @property
    def cache_dir(self) -> Path:
        return self.data_dir / "cache" / "klines"

    @property
    def watchlist_path(self) -> Path:
        return self.data_dir / "watchlist.json"

    @property
    def daily_dir(self) -> Path:
        return self.data_dir / "daily"

    @property
    def daily_reviews_dir(self) -> Path:
        return self.daily_dir / "reviews"

    @property
    def logs_dir(self) -> Path:
        return self.data_dir / "logs"

    def ensure_dirs(self) -> None:
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.daily_reviews_dir.mkdir(parents=True, exist_ok=True)
        self.logs_dir.mkdir(parents=True, exist_ok=True)

    @classmethod
    def from_env(
        cls,
        *,
        data_dir: str | Path | None = None,
        docs_dir: str | Path | None = None,
        force_demo: bool | None = None,
    ) -> "Settings":
        root = _repo_root()
        env_data = os.environ.get("TRADEGAME_DATA_DIR")
        env_docs = os.environ.get("TRADEGAME_DOCS_DIR")

        resolved_data = (
            Path(data_dir or env_data).expanduser().resolve()
            if (data_dir or env_data)
            else (root / "data").resolve()
        )
        resolved_docs = (
            Path(docs_dir or env_docs).expanduser().resolve()
            if (docs_dir or env_docs)
            else (root / "docs" / "tutorial").resolve()
        )
        env_offline = os.environ.get("TRADEGAME_OFFLINE", "").strip().lower() in {
            "1",
            "true",
            "yes",
            "on",
        }
        resolved_force_demo = env_offline if force_demo is None else force_demo
        return cls(
            data_dir=resolved_data,
            docs_dir=resolved_docs,
            force_demo=resolved_force_demo,
        )
