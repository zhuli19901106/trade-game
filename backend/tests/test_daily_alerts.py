from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.main import create_app
from tradegame_backend.providers import iso_now


@pytest.fixture()
def client(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-demo.md").write_text(
        "---\ntitle: 示例章节\norder: 1\nsummary: 用于测试的章节\ncategory: 入门\n---\n\n# 示例章节\n\n正文内容。\n",
        encoding="utf-8",
    )
    settings = Settings(
        data_dir=tmp_path / "data",
        docs_dir=docs_dir,
        force_demo=True,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def _rule_payload(**overrides):
    payload = {
        "name": "茅台价格提醒",
        "enabled": True,
        "scope": {"type": "symbol", "symbols": ["sh.600519"], "groups": []},
        "type": "price_above",
        "params": {"value": 1.0},
        "cooldown_minutes": 60,
        "note": "仅提醒研究，不构成建议",
    }
    payload.update(overrides)
    return payload


def test_alert_rules_crud_and_validation(client):
    listing = client.get("/api/daily/alerts/rules")
    assert listing.status_code == 200
    body = listing.json()
    assert body["rules"] == []
    assert body["settings"]["desktop_notify"] is False
    types = {item["type"] for item in body["rule_types"]}
    assert {"price_above", "price_below", "pct_change_up", "pct_change_down", "amplitude_above", "volume_ratio_above", "new_announcement", "news_keyword"} <= types
    assert any(item["type"] == "volume_ratio_above" and item["needs_value"] for item in body["rule_types"])
    assert "仅应用运行时" in body["note"]

    invalid_payloads = [
        _rule_payload(name=""),
        _rule_payload(name="x" * 41),
        _rule_payload(type="not_a_rule"),
        _rule_payload(scope={"type": "symbol", "symbols": [], "groups": []}),
        _rule_payload(scope={"type": "symbol", "symbols": ["bad-code"], "groups": []}),
        _rule_payload(scope={"type": "watchlist", "symbols": [], "groups": ["不存在的分组"]}),
        _rule_payload(scope={"type": "other", "symbols": ["sh.600519"], "groups": []}),
        _rule_payload(params={}),
        _rule_payload(params={"value": 0}),
        _rule_payload(params={"value": "abc"}),
        _rule_payload(params={"value": True}),
        _rule_payload(cooldown_minutes=0),
        _rule_payload(cooldown_minutes=1441),
        _rule_payload(type="new_announcement", params={}, cooldown_minutes=30),
        _rule_payload(type="news_keyword", params={}, cooldown_minutes=2),
        _rule_payload(note="x" * 301),
    ]
    for payload in invalid_payloads:
        response = client.post("/api/daily/alerts/rules", json=payload)
        assert response.status_code == 400, (payload, response.text)

    created = client.post("/api/daily/alerts/rules", json=_rule_payload()).json()
    assert created["ok"] is True
    rule = created["rule"]
    assert rule["id"].startswith("rule_")
    assert rule["name"] == "茅台价格提醒"
    assert rule["enabled"] is True
    assert rule["type"] == "price_above"
    assert rule["params"] == {"value": 1.0}
    assert rule["cooldown_minutes"] == 60
    assert rule["last_triggered_at"] is None
    assert not any(key.startswith("_") for key in rule)

    watch = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(
            name="自选默认分组涨幅提醒",
            scope={"type": "watchlist", "symbols": [], "groups": ["默认分组"]},
            type="pct_change_down",
            params={"value": 5},
            cooldown_minutes=30,
        ),
    )
    assert watch.status_code == 200
    watch_rule = watch.json()["rule"]
    assert watch_rule["scope"] == {"type": "watchlist", "symbols": [], "groups": ["默认分组"]}
    assert watch_rule["params"] == {"value": 5.0}

    updated = client.put(
        f"/api/daily/alerts/rules/{rule['id']}",
        json={"name": "改名后的提醒", "enabled": False, "cooldown_minutes": 120},
    )
    assert updated.status_code == 200
    updated_rule = updated.json()["rule"]
    assert updated_rule["name"] == "改名后的提醒"
    assert updated_rule["enabled"] is False
    assert updated_rule["cooldown_minutes"] == 120
    assert updated_rule["type"] == "price_above"
    assert updated_rule["params"] == {"value": 1.0}

    assert client.put("/api/daily/alerts/rules/rule_missing", json={"enabled": False}).status_code == 404
    assert client.put("/api/daily/alerts/rules/bad-id", json={"enabled": False}).status_code == 404
    assert client.put(f"/api/daily/alerts/rules/{rule['id']}", json={"type": "bad"}).status_code == 400

    settings = client.patch("/api/daily/alerts/settings", json={"desktop_notify": True})
    assert settings.status_code == 200
    assert settings.json()["settings"]["desktop_notify"] is True
    rules_after = client.get("/api/daily/alerts/rules").json()
    assert rules_after["settings"]["desktop_notify"] is True
    assert len(rules_after["rules"]) == 2

    # Raw storage lives under data/daily/alerts.json.
    alerts_path = client.app.state.services.settings.daily_dir / "alerts.json"
    stored = json.loads(alerts_path.read_text(encoding="utf-8"))
    assert stored["settings"]["desktop_notify"] is True
    assert len(stored["rules"]) == 2

    deleted = client.delete(f"/api/daily/alerts/rules/{rule['id']}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert client.delete(f"/api/daily/alerts/rules/{rule['id']}").status_code == 404
    assert len(client.get("/api/daily/alerts/rules").json()["rules"]) == 1


def test_alert_evaluate_price_cooldown_logs_and_settings(client, monkeypatch):
    services = client.app.state.services
    alerts = services.alerts

    # Disabled rule must never evaluate or trigger.
    disabled = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(name="停用规则", enabled=False, scope={"type": "symbol", "symbols": ["sh.510300"], "groups": []}),
    ).json()["rule"]
    first = client.post("/api/daily/alerts/evaluate")
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["rules_enabled"] == 0
    assert first_body["evaluated_rules"] == 0
    assert first_body["triggers"] == []
    assert first_body["unread_count"] == 0
    assert first_body["today_trigger_count"] == 0
    assert first_body["data_meta"]["source"] == "none"

    rule = client.post("/api/daily/alerts/rules", json=_rule_payload()).json()["rule"]
    assert rule["enabled"] is True
    watch_item = {
        item["symbol"]: item for item in client.get("/api/watchlist").json()["items"]
    }["sh.600519"]
    assert watch_item["amplitude"] is not None
    assert watch_item["volume_ratio"] is not None

    evaluated = client.post("/api/daily/alerts/evaluate")
    assert evaluated.status_code == 200
    payload = evaluated.json()
    assert payload["rules_enabled"] == 1
    assert payload["evaluated_rules"] == 1
    assert len(payload["triggers"]) == 1
    trigger = payload["triggers"][0]
    assert trigger["rule_id"] == rule["id"]
    assert trigger["symbol"] == "sh.600519"
    assert trigger["name"] == "贵州茅台"
    assert "最新价" in trigger["reason"] and "阈值" in trigger["reason"]
    assert trigger["snapshot"]["price"] == watch_item["price"]
    assert trigger["snapshot"]["field"] == "price"
    assert trigger["snapshot"]["threshold"] == 1.0
    assert trigger["source"] == "demo" and trigger["source_label"] == "演示数据"
    assert trigger["is_demo"] is True
    assert trigger["read"] is False
    assert trigger["data_time"]
    assert payload["suppressed_cooldown"] == 0
    assert payload["unread_count"] == 1
    assert payload["today_trigger_count"] == 1
    assert payload["log_total"] == 1
    assert payload["is_demo"] is True
    market_status = client.get("/api/market/status").json()
    if market_status.get("is_trading"):
        # During live trading hours there is no closed-market manual-snapshot note.
        assert all("休市" not in note for note in payload["notes"])
    else:
        assert any(
            "规则触发" not in note and ("休市" in note or "交易" in note)
            for note in payload["notes"]
        )

    # Second evaluation within cooldown is suppressed and writes no duplicate log.
    second = client.post("/api/daily/alerts/evaluate").json()
    assert second["triggers"] == []
    assert second["suppressed_cooldown"] == 1
    assert second["unread_count"] == 1
    assert second["today_trigger_count"] == 1
    assert second["log_total"] == 1

    # last_triggered_at persisted on rule and cooldown state persisted in file.
    rules = client.get("/api/daily/alerts/rules").json()["rules"]
    saved_rule = next(item for item in rules if item["id"] == rule["id"])
    assert saved_rule["last_triggered_at"]
    from tradegame_backend.realtime import now_shanghai

    assert saved_rule["last_triggered_day"] == now_shanghai().date().isoformat()
    stored = json.loads(alerts.alerts_path.read_text(encoding="utf-8"))
    stored_rule = next(item for item in stored["rules"] if item["id"] == rule["id"])
    assert stored_rule["_cooldown"]["sh.600519"] == saved_rule["last_triggered_at"]

    # After cooldown elapsed (simulated), it triggers again.
    monkeypatch.setattr(alerts, "_seconds_since", lambda *_args, **_kwargs: 7200.0)
    third = client.post("/api/daily/alerts/evaluate").json()
    assert len(third["triggers"]) == 1
    assert third["suppressed_cooldown"] == 0
    assert third["unread_count"] == 2
    assert third["today_trigger_count"] == 2
    assert third["log_total"] == 2

    log = client.get("/api/daily/alerts/log", params={"limit": 1}).json()
    assert log["total"] == 2
    assert len(log["items"]) == 1
    assert log["items"][0]["rule_id"] == rule["id"]
    assert log["unread_count"] == 2
    filtered = client.get("/api/daily/alerts/log", params={"rule_id": rule["id"]}).json()
    assert filtered["total"] == 2

    status = client.get("/api/daily/alerts/status").json()
    assert status["unread_count"] == 2
    assert status["today_trigger_count"] == 2
    assert status["total_rules"] == 2
    assert status["enabled_rules"] == 1
    assert status["desktop_notify"] is False
    assert status["market_status"]["trade_date"]

    read = client.post("/api/daily/alerts/log/read")
    assert read.status_code == 200
    assert read.json()["marked"] == 2
    assert client.get("/api/daily/alerts/log").json()["unread_count"] == 0
    assert client.get("/api/daily/alerts/status").json()["unread_count"] == 0

    cleared = client.post("/api/daily/alerts/log/clear")
    assert cleared.status_code == 200
    assert cleared.json()["cleared"] == 2
    assert client.get("/api/daily/alerts/log").json()["items"] == []
    assert client.get("/api/daily/alerts/status").json()["today_trigger_count"] == 0
    assert disabled["enabled"] is False


def test_alert_missing_fields_announcement_and_news_dedupe(client, monkeypatch):
    services = client.app.state.services
    alerts = services.alerts
    trade_date = "2026-12-18"

    def fake_watchlist(symbols, meta=None):
        items = []
        for symbol in symbols:
            items.append(
                {
                    "symbol": symbol,
                    "code": symbol.split(".")[-1],
                    "name": "贵州茅台" if symbol == "sh.600519" else symbol,
                    "type": "stock",
                    "currency": "CNY",
                    "price": 10.0,
                    "pct_chg": 1.0,
                    "date": trade_date,
                    "source": "demo",
                    "source_label": "演示数据",
                    "is_demo": True,
                }
            )
        return {
            "items": items,
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "as_of": iso_now(),
            "trade_date": trade_date,
        }

    monkeypatch.setattr(alerts.situation, "watchlist_payload", fake_watchlist)
    amp_rule = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(name="振幅提醒", type="amplitude_above", params={"value": 1.0}),
    )
    assert amp_rule.status_code == 200
    vol_rule = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(name="量比提醒", type="volume_ratio_above", params={"value": 1.0}),
    )
    assert vol_rule.status_code == 200
    missing = client.post("/api/daily/alerts/evaluate").json()
    assert missing["triggers"] == []
    reasons = [item["reason"] for item in missing["skipped"]]
    assert any("振幅" in reason for reason in reasons)
    assert any("量比" in reason for reason in reasons)
    assert missing["suppressed_cooldown"] == 0
    assert missing["log_total"] == 0

    # Delete the missing-field rules, then test announcement / news baseline + new item.
    for rule in (amp_rule.json()["rule"], vol_rule.json()["rule"]):
        assert client.delete(f"/api/daily/alerts/rules/{rule['id']}").status_code == 200

    ann_rule = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(name="茅台新公告", type="new_announcement", params={}, cooldown_minutes=60),
    )
    assert ann_rule.status_code == 200
    news_rule = client.post(
        "/api/daily/alerts/rules",
        json=_rule_payload(name="茅台快讯", type="news_keyword", params={}, cooldown_minutes=5),
    )
    assert news_rule.status_code == 200

    ann_calls = {"n": 0}

    def fake_announcements(symbols, page=1, page_size=8):
        ann_calls["n"] += 1
        items = [
            {
                "id": "ann-1",
                "title": "贵州茅台：年度报告",
                "published_at": "2026-12-18 18:00:00",
                "category": "定期报告",
                "stocks": [{"symbol": "sh.600519", "code": "600519", "name": "贵州茅台"}],
                "importance": "high",
                "importance_reason": "定期报告",
            }
        ]
        if ann_calls["n"] >= 2:
            items.append(
                {
                    "id": "ann-2",
                    "title": "贵州茅台：新公告",
                    "published_at": "2026-12-18 19:00:00",
                    "category": "一般公告",
                    "stocks": [{"symbol": "sh.600519", "code": "600519", "name": "贵州茅台"}],
                    "importance": "normal",
                }
            )
        return {
            "items": items,
            "source": "eastmoney",
            "source_label": "东方财富",
            "is_demo": False,
            "stale": False,
            "as_of": iso_now(),
            "trade_date": trade_date,
            "note": "",
        }

    news_calls = {"n": 0}

    def fake_news(limit=50):
        news_calls["n"] += 1
        items = [
            {
                "id": "news-1",
                "title": "贵州茅台发布年度报告",
                "summary": "演示测试快讯",
                "published_at": "2026-12-18 15:06:00",
                "tags": ["测试"],
            }
        ]
        if news_calls["n"] >= 2:
            items.append(
                {
                    "id": "news-2",
                    "title": "贵州茅台新消息：关键词命中",
                    "summary": "只做关键词匹配",
                    "published_at": "2026-12-18 15:10:00",
                    "tags": [],
                }
            )
        return {"items": items, "count": len(items), "source": "sina", "source_label": "新浪财经", "is_demo": False, "stale": False, "as_of": iso_now()}

    monkeypatch.setattr(alerts.situation, "get_announcements", fake_announcements)
    monkeypatch.setattr(alerts.situation, "get_news", fake_news)
    monkeypatch.setattr(alerts.situation, "stock_codes_from_symbols", lambda symbols: ["600519"])

    baseline = client.post("/api/daily/alerts/evaluate").json()
    assert baseline["triggers"] == []
    assert any("公告基线" in note for note in baseline["notes"])
    assert any("快讯基线" in note for note in baseline["notes"])

    new_eval = client.post("/api/daily/alerts/evaluate").json()
    assert len(new_eval["triggers"]) == 2
    by_type = {item["rule_type"]: item for item in new_eval["triggers"]}
    assert "自选新公告" in by_type["new_announcement"]["reason"]
    assert by_type["new_announcement"]["snapshot"]["announcement_id"] == "ann-2"
    assert by_type["new_announcement"]["source"] == "eastmoney"
    assert "快讯关键词命中" in by_type["news_keyword"]["reason"]
    assert by_type["news_keyword"]["snapshot"]["news_id"] == "news-2"
    assert by_type["news_keyword"]["source"] == "sina"

    # Same items again produce no duplicate triggers (seen ids + cooldown).
    repeat = client.post("/api/daily/alerts/evaluate").json()
    assert repeat["triggers"] == []


def test_alert_log_cap_and_persistence(client):
    services = client.app.state.services
    alerts = services.alerts
    path = alerts.log_path
    existing = []
    for index in range(1000):
        existing.append(
            {
                "id": f"old-{999 - index}",
                "rule_id": "rule_old",
                "rule_name": "旧日志",
                "rule_type": "price_above",
                "symbol": "sh.600519",
                "name": "贵州茅台",
                "triggered_at": "2026-01-01T00:00:00+00:00",
                "reason": "旧记录",
                "snapshot": {},
                "source": "demo",
                "source_label": "演示数据",
                "is_demo": True,
                "stale": False,
                "data_time": "2026-01-01",
                "trade_date": "2026-01-01",
                "read": True,
            }
        )
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({"version": 1, "items": existing}, ensure_ascii=False), encoding="utf-8")

    rule = client.post("/api/daily/alerts/rules", json=_rule_payload()).json()["rule"]
    evaluated = client.post("/api/daily/alerts/evaluate").json()
    assert len(evaluated["triggers"]) == 1
    assert evaluated["log_total"] == 1000
    log = client.get("/api/daily/alerts/log", params={"limit": 1000}).json()
    assert len(log["items"]) == 1000
    assert log["items"][0]["rule_id"] == rule["id"]
    assert log["items"][-1]["id"] == "old-1"  # oldest entry (old-0) truncated
    assert log["unread_count"] == 1
    assert client.post("/api/daily/alerts/log/clear").json()["cleared"] == 1000
    assert client.get("/api/daily/alerts/status").json()["unread_count"] == 0
    # Rules persist across service instances (restart simulation).
    from tradegame_backend.daily.alerts import AlertService

    restarted = AlertService(services.settings, services.situation, services.watchlist)
    assert len(restarted.list_rules()["rules"]) == 1
    assert restarted.list_log()["items"] == []
