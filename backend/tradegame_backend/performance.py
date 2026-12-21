"""Local performance sampling (PLT-004).

In-memory request timing ring buffer and snapshot builder. Only /api/* route
templates, status codes and durations are stored — never query params, request
bodies or response bodies. Metrics reset on backend restart and are intentionally
not persisted.
"""

from __future__ import annotations

import math
import platform
import threading
import time
from collections import deque
from datetime import datetime
from typing import Any

from .config import APP_NAME, APP_VERSION
from .providers import iso_now
from .realtime import SH_TZ

MAX_REQUEST_SAMPLES = 1000
MAX_ROUTE_STATS = 50


def _round_ms(value: float | None) -> float | None:
    return round(float(value), 2) if value is not None else None


def percentile(values: list[float], q: float) -> float | None:
    """Nearest-rank percentile (deterministic, no interpolation)."""
    if not values:
        return None
    ordered = sorted(values)
    if len(ordered) == 1:
        return _round_ms(ordered[0])
    rank = max(1, math.ceil((q / 100.0) * len(ordered)))
    index = min(len(ordered) - 1, rank - 1)
    return _round_ms(ordered[index])


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {
            "count": 0,
            "p50_ms": None,
            "p95_ms": None,
            "p99_ms": None,
            "max_ms": None,
            "avg_ms": None,
        }
    return {
        "count": len(values),
        "p50_ms": percentile(values, 50),
        "p95_ms": percentile(values, 95),
        "p99_ms": percentile(values, 99),
        "max_ms": _round_ms(max(values)),
        "avg_ms": _round_ms(sum(values) / len(values)),
    }


class RequestMetrics:
    """Thread-safe ring buffer of recent API request timings."""

    def __init__(self, max_samples: int = MAX_REQUEST_SAMPLES) -> None:
        self.max_samples = max(1, int(max_samples))
        self._lock = threading.Lock()
        self._samples: deque[dict[str, Any]] = deque(maxlen=self.max_samples)
        self._total = 0
        self._errors = 0
        self.started_at = time.time()
        self.process_started_at = self.started_at
        self.boot_seconds: float | None = None
        self.boot_basis: str | None = None
        self._boot_recorded = False

    def set_boot_seconds(
        self,
        seconds: float,
        *,
        overwrite: bool = False,
        basis: str = "module_import",
        process_started_at: float | None = None,
    ) -> None:
        with self._lock:
            if self._boot_recorded and not overwrite:
                return
            self.boot_seconds = max(0.0, round(float(seconds), 3))
            self.boot_basis = str(basis or "module_import")[:32]
            if process_started_at is not None and float(process_started_at) > 0:
                self.process_started_at = float(process_started_at)
            self._boot_recorded = True

    def record(self, method: str, route: str, status_code: int, duration_ms: float) -> None:
        status = int(status_code)
        entry = {
            "method": (method or "GET").upper()[:10],
            "route": str(route or "")[:160],
            "status": status,
            "duration_ms": max(0.0, round(float(duration_ms), 3)),
            "error": status >= 400,
            "time": time.time(),
        }
        with self._lock:
            self._samples.append(entry)
            self._total += 1
            if entry["error"]:
                self._errors += 1

    def reset(self) -> None:
        with self._lock:
            self._samples.clear()
            self._total = 0
            self._errors = 0

    def summary(self, routes_limit: int = MAX_ROUTE_STATS) -> dict[str, Any]:
        with self._lock:
            samples = list(self._samples)
            total = self._total
            errors = self._errors
            started_at = self.started_at
            process_started_at = self.process_started_at
            boot_seconds = self.boot_seconds
            boot_basis = self.boot_basis

        durations = [item["duration_ms"] for item in samples]
        overall = _stats(durations)
        overall["total_requests"] = total
        overall["error_requests"] = errors
        overall["samples_kept"] = len(samples)
        overall["sample_capacity"] = self.max_samples

        grouped: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for item in samples:
            grouped.setdefault((item["method"], item["route"]), []).append(item)

        routes: list[dict[str, Any]] = []
        for (method, route), items in grouped.items():
            stats = _stats([item["duration_ms"] for item in items])
            last = items[-1]
            routes.append(
                {
                    "method": method,
                    "route": route,
                    "count": len(items),
                    "error_count": sum(1 for item in items if item["error"]),
                    "p50_ms": stats["p50_ms"],
                    "p95_ms": stats["p95_ms"],
                    "p99_ms": stats["p99_ms"],
                    "max_ms": stats["max_ms"],
                    "avg_ms": stats["avg_ms"],
                    "last_ms": _round_ms(last["duration_ms"]),
                    "last_status": last["status"],
                    "last_at": datetime.fromtimestamp(last["time"], tz=SH_TZ).isoformat(timespec="seconds"),
                }
            )
        routes.sort(key=lambda item: (-item["count"], -(item["p95_ms"] or 0.0), item["route"]))
        try:
            if routes_limit is None:
                limit = MAX_ROUTE_STATS
            else:
                limit = max(1, min(int(routes_limit), MAX_ROUTE_STATS))
        except (TypeError, ValueError):
            limit = MAX_ROUTE_STATS
        return {
            "overall": overall,
            "routes": routes[:limit],
            "routes_total": len(routes),
            "started_at": datetime.fromtimestamp(started_at, tz=SH_TZ).isoformat(timespec="seconds"),
            "process_started_at": datetime.fromtimestamp(process_started_at, tz=SH_TZ).isoformat(timespec="seconds"),
            "boot_seconds": boot_seconds,
            "boot_basis": boot_basis,
        }


def build_performance_snapshot(metrics: RequestMetrics, routes_limit: int = MAX_ROUTE_STATS) -> dict[str, Any]:
    summary = metrics.summary(routes_limit)
    now = time.time()
    metrics_uptime = round(max(0.0, now - metrics.started_at), 1)
    process_uptime = round(max(0.0, now - metrics.process_started_at), 1)
    return {
        "format": "tradegame-performance",
        "version": 1,
        "generated_at": iso_now(),
        "app": {"name": APP_NAME, "version": APP_VERSION},
        "runtime": {
            "python": platform.python_version(),
            "platform": platform.platform(),
            "process_uptime_seconds": process_uptime,
            "metrics_uptime_seconds": metrics_uptime,
            "boot_seconds": summary["boot_seconds"],
            "boot_basis": summary["boot_basis"],
            "metrics_started_at": summary["started_at"],
            "process_started_at": summary["process_started_at"],
            "sample_capacity": metrics.max_samples,
        },
        "requests": {
            "overall": summary["overall"],
            "routes": summary["routes"],
            "routes_total": summary["routes_total"],
        },
        "notes": [
            "本页为运行期采样：后端统计 /api/* 请求耗时（仅路由模板，不记录查询参数、请求体或响应体），最多保留最近 1000 条样本；p50/p95/p99 为最近样本的最近秩分位数；重启后清零。",
            "前端首屏时间、FCP、长任务与 JS 堆来自浏览器 Performance API，仅在当前页面会话有效；不同机器、网络与数据源状态下结果会变化。",
            "性能基线用于回归对比（同一机器、同一数据状态下前后对照），不是外部 SLA 或绝对性能承诺。",
        ],
    }
