"""Local structured event log and diagnostics bundle (PLT-003).

Events are short, sanitized operational notes (API error messages, provider
failures, backup/diagnostics actions) stored as JSONL under
``<data_dir>/logs/events.jsonl`` with an in-memory ring buffer. Diagnostics
never include watchlist notes, journal/review bodies or any account data
(there are no broker accounts in Trade Game).
"""

from __future__ import annotations

import json
import threading
from collections import deque
from pathlib import Path
from typing import Any

from .config import APP_NAME, APP_VERSION
from .providers import iso_now
from .realtime import now_shanghai

MAX_EVENTS = 300
MAX_EVENT_FILE_BYTES = 512 * 1024
MAX_MESSAGE = 300


def _sanitize_message(message: Any) -> str:
    text = " ".join(str(message or "").split())
    return text[:MAX_MESSAGE]


def _home_variants() -> list[str]:
    try:
        home = Path.home()
    except Exception:  # noqa: BLE001
        return []
    variants = {str(home), home.as_posix()}
    return sorted((item for item in variants if item), key=len, reverse=True)


def _redact_home(value: Any) -> Any:
    """Replace the current user's home directory prefix in exported strings."""
    if isinstance(value, str):
        result = value
        for home in _home_variants():
            result = result.replace(home, "~")
        return result
    if isinstance(value, list):
        return [_redact_home(item) for item in value]
    if isinstance(value, dict):
        return {key: _redact_home(item) for key, item in value.items()}
    return value


def _directory_usage(directory: Path) -> tuple[int, int]:
    files = 0
    total = 0
    if not directory.exists():
        return files, total
    try:
        for path in directory.rglob("*"):
            if path.is_file():
                files += 1
                try:
                    total += path.stat().st_size
                except OSError:
                    continue
    except OSError:
        pass
    return files, total


class EventLog:
    """Thread-safe ring buffer + compact JSONL file for operational events."""

    def __init__(self, path: Path, max_items: int = MAX_EVENTS) -> None:
        self.path = Path(path)
        self.max_items = max_items
        self._lock = threading.Lock()
        self._items: deque[dict[str, Any]] = deque(maxlen=max_items)
        self._load_existing()

    def _load_existing(self) -> None:
        if not self.path.exists():
            return
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except Exception:  # noqa: BLE001
            return
        for line in lines[-self.max_items :]:
            try:
                item = json.loads(line)
            except Exception:  # noqa: BLE001
                continue
            if isinstance(item, dict) and item.get("time") and item.get("message"):
                self._items.append(item)

    def _compact_file(self) -> None:
        try:
            text = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in self._items)
            tmp = self.path.with_name(self.path.name + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(self.path)
        except Exception:  # noqa: BLE001
            pass

    def record(self, level: str, category: str, message: str, detail: str | None = None) -> None:
        entry: dict[str, Any] = {
            "time": iso_now(),
            "level": str(level or "info")[:16],
            "category": str(category or "system")[:32],
            "message": _sanitize_message(message),
        }
        if detail:
            entry["detail"] = _sanitize_message(detail)
        with self._lock:
            self._items.append(entry)
            try:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                if self.path.exists() and self.path.stat().st_size > MAX_EVENT_FILE_BYTES:
                    self._compact_file()
                else:
                    with self.path.open("a", encoding="utf-8") as handle:
                        handle.write(json.dumps(entry, ensure_ascii=False) + "\n")
            except Exception:  # noqa: BLE001 - logging must never break requests
                pass

    def recent(self, limit: int = 100) -> list[dict[str, Any]]:
        try:
            limit_n = max(1, min(int(limit or 100), self.max_items))
        except (TypeError, ValueError):
            limit_n = 100
        with self._lock:
            items = list(self._items)
        return [dict(item) for item in items[-limit_n:]]

    def count(self) -> int:
        with self._lock:
            return len(self._items)


def _daily_inventory(settings) -> dict[str, Any]:
    daily = settings.daily_dir
    reviews_dir = daily / "reviews"
    review_jsons = [p for p in reviews_dir.glob("*.json")] if reviews_dir.exists() else []
    review_mds = [p for p in reviews_dir.glob("*.md")] if reviews_dir.exists() else []
    files, size = _directory_usage(daily)
    return {
        "dir": str(daily),
        "files": files,
        "size_bytes": size,
        "reviews_saved": len(review_jsons),
        "reviews_md": len(review_mds),
        "journal_file_exists": (daily / "journal.jsonl").exists(),
        "learning_progress_exists": (daily / "learning_progress.json").exists(),
        "alerts_file_exists": (daily / "alerts.json").exists(),
        "screener_pool_exists": (daily / "screener_pool.json").exists(),
        "screener_presets_exists": (daily / "screener_presets.json").exists(),
    }


def _research_inventory(settings) -> dict[str, Any]:
    research_dir = Path(settings.data_dir) / "research"
    files, size = _directory_usage(research_dir)
    return {"dir": str(research_dir), "files": files, "size_bytes": size}


def _experiments_inventory(settings) -> dict[str, Any]:
    exp_dir = Path(settings.data_dir) / "experiments"
    records = [p for p in exp_dir.glob("exp-*.json")] if exp_dir.exists() else []
    markdowns = [p for p in exp_dir.glob("exp-*.md")] if exp_dir.exists() else []
    files, size = _directory_usage(exp_dir)
    return {
        "dir": str(exp_dir),
        "records": len(records),
        "markdowns": len(markdowns),
        "files": files,
        "size_bytes": size,
    }


def build_bundle(services, events_limit: int = 100) -> dict[str, Any]:
    """Build a redacted diagnostics bundle from live service state."""
    settings = services.settings
    status = services.system_status()
    try:
        watchlist_count = services.watchlist.count()
    except Exception:  # noqa: BLE001
        watchlist_count = None
    try:
        alerts = services.alerts.list_rules()
        alert_rules = len(alerts.get("rules", []))
    except Exception:  # noqa: BLE001
        alert_rules = None
    try:
        alert_log = services.alerts.list_log(limit=1).get("total")
    except Exception:  # noqa: BLE001
        alert_log = None
    try:
        journal_total = services.journal.list_entries(limit=1).get("all_total")
    except Exception:  # noqa: BLE001
        journal_total = None
    try:
        learning = services.learning.get_progress().get("counts", {})
    except Exception:  # noqa: BLE001
        learning = {}
    try:
        screener_pool = len(services.screener.get_pool().get("symbols", []))
        screener_presets = services.screener.list_presets().get("total")
    except Exception:  # noqa: BLE001
        screener_pool = None
        screener_presets = None
    try:
        performance = services.performance_snapshot(20)
    except Exception:  # noqa: BLE001
        performance = None

    logs_dir = Path(getattr(settings, "logs_dir", Path(settings.data_dir) / "logs"))
    log_files, log_size = _directory_usage(logs_dir)
    data_dirs = {
        "daily": _daily_inventory(settings),
        "experiments": _experiments_inventory(settings),
        "research": _research_inventory(settings),
        "logs": {
            "dir": str(logs_dir),
            "files": log_files,
            "size_bytes": log_size,
            "events_file_exists": (logs_dir / "events.jsonl").exists(),
        },
    }
    total_size = sum(int(item.get("size_bytes", 0)) for item in data_dirs.values())
    recent_events = services.events.recent(events_limit)
    bundle = {
        "format": "tradegame-diagnostics",
        "version": 1,
        "generated_at": iso_now(),
        "app": {"name": APP_NAME, "version": APP_VERSION},
        "system": status,
        "data": {
            "data_dir": str(settings.data_dir),
            "cache": status.get("cache", {}),
            "watchlist_count": watchlist_count,
            "alerts_rules": alert_rules,
            "alert_log_total": alert_log,
            "journal_total": journal_total,
            "learning_counts": learning,
            "screener_pool": screener_pool,
            "screener_presets": screener_presets,
            "directories": data_dirs,
            "tracked_dirs_total_bytes": total_size,
            "logs_events": services.events.count(),
        },
        "recent_events": recent_events,
        "performance": performance,
        "privacy_note": (
            "诊断包仅包含应用版本、运行环境、数据源健康状态、缓存/本机数据计数、最近脱敏运行事件与性能采样（仅 API 路由模板与耗时，不含查询参数、请求体或响应体）；"
            "本机路径中的用户目录已用 ~ 替代；不包含自选备注、复盘正文、决策日志正文、API Key 或任何券商/银行账户信息（本软件没有账户）。"
        ),
        "read_only": True,
    }
    return _redact_home(bundle)


def export_diagnostics(services) -> dict[str, Any]:
    bundle = build_bundle(services)
    generated_at = bundle["generated_at"]
    content = json.dumps(bundle, ensure_ascii=False, indent=2)
    stamp = now_shanghai().strftime("%Y%m%d-%H%M%S")
    filename = f"tradegame-diagnostics-{stamp}.json"
    try:
        services.events.record("info", "diagnostics", f"导出诊断包 {filename}")
    except Exception:  # noqa: BLE001
        pass
    return {
        "ok": True,
        "filename": filename,
        "format": "json",
        "content_type": "application/json;charset=utf-8",
        "generated_at": generated_at,
        "size_bytes": len(content.encode("utf-8")),
        "content": content,
        "summary": {
            "providers": len(bundle.get("system", {}).get("providers", [])),
            "events": len(bundle.get("recent_events", [])),
            "daily_files": bundle["data"]["directories"]["daily"]["files"],
            "experiments": bundle["data"]["directories"]["experiments"]["records"],
        },
        "privacy_note": bundle["privacy_note"],
    }
