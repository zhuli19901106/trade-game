from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.main import create_app
from tradegame_backend.performance import RequestMetrics, percentile


@pytest.fixture()
def client(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-demo.md").write_text(
        "---\ntitle: 示例章节\norder: 1\nsummary: 用于测试的章节\ncategory: 入门\n---\n\n# 示例章节\n\n正文内容。\n",
        encoding="utf-8",
    )
    settings = Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=True)
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_request_metrics_percentiles_routes_and_ring_buffer():
    assert percentile([], 50) is None
    assert percentile([42.0], 95) == 42.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 50) == 20.0
    assert percentile([10.0, 20.0, 30.0, 40.0], 95) == 40.0
    assert percentile([1.0, 2.0, 3.0], 50) == 2.0

    metrics = RequestMetrics(max_samples=4)
    assert metrics.boot_seconds is None
    metrics.set_boot_seconds(1.2346)
    assert metrics.boot_seconds == 1.235
    assert metrics.boot_basis == "module_import"
    metrics.set_boot_seconds(9.0)
    assert metrics.boot_seconds == 1.235  # first boot time wins
    metrics.set_boot_seconds(2.0, overwrite=True, basis="electron_spawn", process_started_at=1700000000.0)
    assert metrics.boot_seconds == 2.0
    assert metrics.boot_basis == "electron_spawn"
    assert metrics.process_started_at == 1700000000.0

    metrics.record("get", "/api/health", 200, 10.0)
    metrics.record("GET", "/api/health", 200, 30.0)
    metrics.record("POST", "/api/daily/journal/entries", 400, 50.0)
    metrics.record("GET", "/api/health", 500, 1000.0)
    summary = metrics.summary(routes_limit=10)
    overall = summary["overall"]
    assert overall["total_requests"] == 4
    assert overall["error_requests"] == 2
    assert overall["samples_kept"] == 4 and overall["sample_capacity"] == 4
    assert overall["count"] == 4
    assert overall["p50_ms"] == 30.0 and overall["p95_ms"] == 1000.0
    assert overall["p99_ms"] == 1000.0 and overall["max_ms"] == 1000.0
    assert overall["avg_ms"] == 272.5
    routes = {(item["method"], item["route"]): item for item in summary["routes"]}
    health = routes[("GET", "/api/health")]
    assert health["count"] == 3 and health["error_count"] == 1
    assert health["last_status"] == 500 and health["last_ms"] == 1000.0
    assert summary["routes"][0]["route"] == "/api/health"
    assert summary["routes_total"] == 2
    assert summary["boot_seconds"] == 2.0
    assert summary["boot_basis"] == "electron_spawn"

    # Ring buffer keeps recent samples; totals/error counters remain lifetime counters.
    for index in range(6):
        metrics.record("GET", "/api/news", 200, 1.0 + index)
    trimmed = metrics.summary(routes_limit=1)
    assert trimmed["overall"]["total_requests"] == 10
    assert trimmed["overall"]["error_requests"] == 2
    assert trimmed["overall"]["samples_kept"] == 4
    assert len(trimmed["routes"]) == 1 and trimmed["routes"][0]["route"] == "/api/news"
    assert trimmed["routes_total"] == 1

    metrics.reset()
    empty = metrics.summary()
    assert empty["overall"]["total_requests"] == 0
    assert empty["overall"]["p95_ms"] is None
    assert empty["routes"] == []


def test_performance_endpoint_middleware_and_diagnostics(client):
    # Docs endpoint with a path parameter should aggregate under the route template.
    first = client.get("/api/docs/00-demo")
    second = client.get("/api/docs/00-demo")
    assert first.status_code == 200 and second.status_code == 200
    health = client.get("/api/health")
    assert health.status_code == 200
    # Trigger a clean 400 so error counters are exercised.
    bad = client.post("/api/daily/journal/entries", json={"title": ""})
    assert bad.status_code == 400
    assert client.get("/api/system/status").status_code == 200

    res = client.get("/api/system/performance", params={"routes": 100})
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["format"] == "tradegame-performance" and body["version"] == 1
    assert body["app"]["name"] == "Trade Game"
    runtime = body["runtime"]
    assert runtime["python"] and runtime["platform"]
    assert runtime["process_uptime_seconds"] >= 0
    assert runtime["metrics_uptime_seconds"] >= 0
    assert runtime["boot_seconds"] is not None and runtime["boot_seconds"] >= 0
    assert runtime["boot_basis"] in {"module_import", "electron_spawn"}
    assert runtime["process_started_at"] and runtime["metrics_started_at"]
    assert runtime["sample_capacity"] == 1000
    requests = body["requests"]
    overall = requests["overall"]
    assert overall["total_requests"] >= 5
    assert overall["error_requests"] >= 1
    assert overall["p95_ms"] is not None and overall["p95_ms"] >= 0
    routes = {(item["method"], item["route"]): item for item in requests["routes"]}
    assert ("GET", "/api/docs/{slug}") in routes
    assert routes[("GET", "/api/docs/{slug}")]["count"] >= 2
    assert ("GET", "/api/health") in routes
    assert routes[("POST", "/api/daily/journal/entries")]["error_count"] >= 1
    assert ("GET", "/api/system/status") in routes
    assert requests["routes_total"] >= 4
    serialized_routes = json.dumps(requests["routes"], ensure_ascii=False)
    assert "00-demo" not in serialized_routes
    assert len(body["notes"]) == 3 and "不记录查询参数" in body["notes"][0]

    # A second call sees earlier calls and itself in the metrics.
    second = client.get("/api/system/performance", params={"routes": 100}).json()
    assert second["requests"]["overall"]["total_requests"] > overall["total_requests"]

    # Diagnostics bundle carries the performance summary (route templates only).
    bundle = client.get("/api/system/diagnostics", params={"limit": 10}).json()
    assert bundle["performance"]["format"] == "tradegame-performance"
    assert bundle["performance"]["requests"]["overall"]["total_requests"] >= 1
    assert "性能采样" in bundle["privacy_note"]
    assert "00-demo" not in json.dumps(bundle["performance"], ensure_ascii=False)
    # routes_limit clamps safely (no 422/500).
    clamped = client.get("/api/system/performance", params={"routes": 0})
    assert clamped.status_code == 200
    assert len(clamped.json()["requests"]["routes"]) == 1
