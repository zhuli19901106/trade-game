from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.diagnostics import EventLog
from tradegame_backend.main import create_app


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


def test_event_log_ring_buffer_persistence_and_cap(tmp_path):
    path = tmp_path / "logs" / "events.jsonl"
    log = EventLog(path, max_items=3)
    for index in range(5):
        log.record("info" if index < 3 else "warning", "test", f"  event   {index}  ", detail="x" * 500)
    recent = log.recent(10)
    assert len(recent) == 3
    assert [item["message"] for item in recent] == ["event 2", "event 3", "event 4"]
    assert all(len(item["detail"]) <= 300 for item in recent)
    assert path.exists() and len(path.read_text(encoding="utf-8").splitlines()) == 5
    reloaded = EventLog(path, max_items=3)
    assert [item["message"] for item in reloaded.recent(10)] == ["event 2", "event 3", "event 4"]
    assert reloaded.recent(2)[-1]["message"] == "event 4"


def test_diagnostics_bundle_export_and_privacy(client):
    services = client.app.state.services
    # Create private user content that must never appear in diagnostics.
    journal = client.post(
        "/api/daily/journal/entries",
        json={
            "date": "2026-12-18",
            "kind": "note",
            "title": "私人标题不应出现在诊断包",
            "body": "私人正文机密内容 SECRET-TEXT-12345",
            "tags": ["私密标签"],
        },
    )
    assert journal.status_code == 200

    # Trigger a clean ServiceError (400) -> recorded as an operational event.
    bad = client.post("/api/daily/journal/entries", json={"title": ""})
    assert bad.status_code == 400
    # Provider failure -> recorded via ProviderRegistry.event_sink.
    services.registry.mark_error("tencent", "模拟网络失败: timeout")

    bundle_res = client.get("/api/system/diagnostics", params={"limit": 20})
    assert bundle_res.status_code == 200
    bundle = bundle_res.json()
    assert bundle["format"] == "tradegame-diagnostics" and bundle["version"] == 1
    assert bundle["app"]["name"] == "Trade Game"
    assert bundle["read_only"] is True
    assert "不包含自选备注" in bundle["privacy_note"]
    provider_names = {item["name"] for item in bundle["system"]["providers"]}
    assert {"baostock", "akshare", "tencent", "eastmoney", "eastmoney_list", "eastmoney_flow", "eastmoney_report", "eastmoney_f10", "eastmoney_fund", "sina", "demo"} <= provider_names
    assert len(bundle["system"]["providers"]) == 11
    tencent = next(item for item in bundle["system"]["providers"] if item["name"] == "tencent")
    assert tencent["state"] == "error" and "模拟网络失败" in tencent["last_error"]

    data = bundle["data"]
    assert data["journal_total"] == 1
    assert data["watchlist_count"] == 5
    assert data["directories"]["daily"]["journal_file_exists"] is True
    assert data["logs_events"] >= 2
    assert data["data_dir"].startswith("~"), data["data_dir"]
    events = bundle["recent_events"]
    assert any(event["category"] == "api" and "/api/daily/journal/entries" in event["message"] for event in events)
    assert any(event["category"] == "provider" and event["message"].startswith("tencent") for event in events)

    serialized = json.dumps(bundle, ensure_ascii=False)
    assert "私人标题不应出现在诊断包" not in serialized
    assert "SECRET-TEXT-12345" not in serialized
    assert "私密标签" not in serialized

    exported = client.get("/api/system/diagnostics/export")
    assert exported.status_code == 200
    payload = exported.json()
    assert payload["ok"] is True and payload["filename"].endswith(".json")
    assert payload["summary"]["providers"] == 11
    assert payload["summary"]["events"] >= 2
    assert "privacy_note" in payload and "不包含自选备注" in payload["privacy_note"]
    content = json.loads(payload["content"])
    assert content["format"] == "tradegame-diagnostics"
    assert "SECRET-TEXT-12345" not in payload["content"]
    assert payload["size_bytes"] == len(payload["content"].encode("utf-8"))

    # Events persist in data/logs/events.jsonl and include export event.
    events_path = services.settings.logs_dir / "events.jsonl"
    assert events_path.exists()
    lines = [json.loads(line) for line in events_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    assert any(item.get("category") == "diagnostics" for item in lines)
    assert all("SECRET-TEXT-12345" not in str(item) for item in lines)

    # limit validation/clamping is safe.
    limited = client.get("/api/system/diagnostics", params={"limit": 1}).json()
    assert len(limited["recent_events"]) == 1
    invalid = client.get("/api/system/diagnostics", params={"limit": "abc"})
    assert invalid.status_code == 422
