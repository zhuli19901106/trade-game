from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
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


def _cond(field, op, value, value2=None):
    item = {"field": field, "op": op, "value": value}
    if value2 is not None:
        item["value2"] = value2
    return item


def test_screener_fields_pool_and_validation(client):
    fields = client.get("/api/daily/screener/fields")
    assert fields.status_code == 200
    body = fields.json()
    keys = [item["key"] for item in body["fields"]]
    assert keys == ["price", "pct_chg", "amplitude", "volume_ratio", "turnover", "amount", "pe"]
    assert {"fields", "ops", "pools", "limits", "note"} <= set(body)
    assert [op["key"] for op in body["ops"]] == [">", ">=", "<", "<=", "between"]
    pools = {item["type"]: item for item in body["pools"]}
    assert pools["watchlist"]["available"] is True and pools["custom"]["available"] is True
    assert pools["sector"]["available"] is False
    assert body["limits"]["max_pool"] == 100 and body["limits"]["max_conditions"] == 8

    pool = client.get("/api/daily/screener/pool").json()
    assert pool["symbols"] == [] and pool["items"] == [] and pool["max"] == 100
    added = client.post(
        "/api/daily/screener/pool",
        json={"action": "add", "symbols": ["sh.600519", "sh.510300", "bad-code", "sh.600519"]},
    )
    assert added.status_code == 200
    added_body = added.json()
    assert added_body["symbols"] == ["sh.600519", "sh.510300"]
    assert [item["name"] for item in added_body["items"]] == ["贵州茅台", "沪深300ETF"]
    assert added_body["skipped"] == [{"symbol": "bad-code", "reason": "未识别的标的"}]

    removed = client.post(
        "/api/daily/screener/pool",
        json={"action": "remove", "symbols": ["sh.600519", "sz.300750"]},
    ).json()
    assert removed["symbols"] == ["sh.510300"]
    assert removed["skipped"] == [{"symbol": "sz.300750", "reason": "关注池中没有该标的"}]
    assert client.post("/api/daily/screener/pool", json={"action": "clear"}).json()["symbols"] == []
    assert client.post("/api/daily/screener/pool", json={"action": "bad"}).status_code == 400

    too_many = [f"sh.{600000 + index:06d}" for index in range(101)]
    assert client.post("/api/daily/screener/pool", json={"action": "add", "symbols": too_many}).status_code == 400

    # Custom pool is empty -> run returns 400.
    assert client.post(
        "/api/daily/screener/run",
        json={"pool": {"type": "custom"}, "conditions": [_cond("price", ">", 0)]},
    ).status_code == 400

    invalid_runs = [
        {"pool": {"type": "watchlist"}, "conditions": []},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", i) for i in range(9)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("unknown", ">", 1)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", "==", 1)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", "between", 1)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", "between", 5, 1)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", 1)], "limit": 0},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", 1)], "limit": 101},
        {"pool": {"type": "sector", "sector_code": "BK9000"}, "conditions": [_cond("price", ">", 1)]},
        {"pool": {"type": "all"}, "conditions": [_cond("price", ">", 1)]},
        {"pool": {"type": "watchlist_group", "group": "不存在的分组"}, "conditions": [_cond("price", ">", 1)]},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", 1)], "sort": {"field": "bad", "order": "desc"}},
        {"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", 1)], "sort": {"field": "price", "order": "up"}},
    ]
    for payload in invalid_runs:
        response = client.post("/api/daily/screener/run", json=payload)
        assert response.status_code == 400, (payload, response.status_code, response.text)

    invalid_pool_requests = [
        {"action": "add", "symbols": "sh.600519"},
    ]
    for payload in invalid_pool_requests:
        assert client.post("/api/daily/screener/pool", json=payload).status_code == 422


def test_screener_run_watchlist_custom_sort_and_presets(client):
    # Fixture watchlist has 5 items: 3 ETFs (no PE) + 2 stocks (demo PE).
    result = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist"},
            "conditions": [_cond("price", ">", 0)],
            "sort": {"field": "pct_chg", "order": "desc"},
            "limit": 3,
        },
    )
    assert result.status_code == 200
    body = result.json()
    assert body["candidate_count"] == 5
    assert body["evaluated_count"] == 5 and body["matched_count"] == 5
    assert len(body["items"]) == 3
    assert body["skipped"] == []
    assert body["pool_label"] == "全部自选（5 只）"
    assert body["is_demo"] is True and body["data_meta"]["is_demo"] is True
    assert "不覆盖全市场" in body["coverage_note"]
    assert any("不构成买卖建议" in caveat for caveat in body["caveats"])
    assert body["items"][0]["hit_reasons"][0]["field"] == "price"
    assert body["items"][0]["hit_reasons"][0]["text"].startswith("最新价")
    assert body["items"][0]["hit_reasons"][0]["actual"] == body["items"][0]["fields"]["price"]
    assert body["items"][0]["price"] > 0
    pcts = [item["pct_chg"] for item in body["items"]]
    assert pcts == sorted(pcts, reverse=True)

    # Condition with missing field (PE on ETFs) -> skipped, not matched.
    pe_run = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist"},
            "conditions": [_cond("pe", ">", 0)],
            "sort": {"field": "pe", "order": "desc"},
            "limit": 50,
        },
    ).json()
    # Demo stocks have deterministic PE; ETFs are skipped because PE is None.
    assert pe_run["candidate_count"] == 5
    assert pe_run["matched_count"] == 2 and len(pe_run["skipped"]) == 3
    assert pe_run["evaluated_count"] == 2
    assert all("字段缺失" in item["reason"] and item["field"] == "pe" for item in pe_run["skipped"])
    assert all(item["fields"]["pe"] > 0 for item in pe_run["items"])
    assert {item["symbol"] for item in pe_run["items"]} == {"sh.600519", "sz.300750"}
    assert any("含演示数据" in caveat for caveat in pe_run["caveats"])

    # Sort field missing on matched items -> missing at end (not skipped).
    sort_missing = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist"},
            "conditions": [_cond("price", ">", 0)],
            "sort": {"field": "pe", "order": "desc"},
            "limit": 10,
        },
    ).json()
    assert sort_missing["matched_count"] == 5 and len(sort_missing["items"]) == 5
    names = [item["symbol"] for item in sort_missing["items"]]
    assert names[:2] == sorted(names[:2], key=lambda s: next(i["fields"]["pe"] for i in sort_missing["items"] if i["symbol"] == s), reverse=True)
    assert all("pe" not in item["fields"] for item in sort_missing["items"][2:])

    # Watchlist group pool.
    group_run = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist_group", "group": "默认分组"},
            "conditions": [_cond("pct_chg", "between", -100, 100)],
        },
    )
    assert group_run.status_code == 200
    group_body = group_run.json()
    assert group_body["candidate_count"] == 5 and group_body["matched_count"] == 5
    assert "默认分组" in group_body["pool_label"]

    # Custom pool pool.
    client.post("/api/daily/screener/pool", json={"action": "add", "symbols": ["sh.600519", "sz.300750"]})
    custom_run = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "custom"},
            "conditions": [_cond("amount", ">", 0), _cond("amplitude", "between", 0, 100)],
            "sort": {"field": "amount", "order": "desc"},
            "limit": 10,
        },
    )
    assert custom_run.status_code == 200
    custom_body = custom_run.json()
    assert custom_body["candidate_count"] == 2 and custom_body["matched_count"] == 2
    assert all(len(item["hit_reasons"]) == 2 for item in custom_body["items"])
    assert custom_body["items"][0]["fields"]["amount"] >= custom_body["items"][1]["fields"]["amount"]
    assert "手动关注池" in custom_body["pool_label"]

    # Presets: save / list / validation / delete.
    preset_payload = {
        "name": "强势低估观察",
        "note": "测试方案",
        "pool": {"type": "custom"},
        "conditions": [_cond("pct_chg", ">=", -100)],
        "sort": {"field": "pct_chg", "order": "desc"},
        "limit": 20,
    }
    saved = client.post("/api/daily/screener/presets", json=preset_payload)
    assert saved.status_code == 200
    preset = saved.json()["preset"]
    assert preset["id"].startswith("preset_")
    assert preset["name"] == "强势低估观察"
    assert preset["conditions"] == [{"field": "pct_chg", "op": ">=", "value": -100.0, "value2": None}]
    listing = client.get("/api/daily/screener/presets").json()
    assert listing["total"] == 1 and listing["presets"][0]["id"] == preset["id"]
    assert client.post("/api/daily/screener/presets", json={**preset_payload, "name": ""}).status_code == 400
    assert client.post("/api/daily/screener/presets", json={**preset_payload, "conditions": []}).status_code == 400
    assert client.delete("/api/daily/screener/presets/bad-id").status_code == 404
    assert client.delete(f"/api/daily/screener/presets/{preset['id']}").status_code == 200
    assert client.delete(f"/api/daily/screener/presets/{preset['id']}").status_code == 404
    assert client.get("/api/daily/screener/presets").json()["total"] == 0
    stored = json.loads(
        (client.app.state.services.settings.daily_dir / "screener_presets.json").read_text(encoding="utf-8")
    )
    assert stored["presets"] == []


def test_screener_missing_sort_field_and_degradation(client, monkeypatch):
    services = client.app.state.services
    screener = services.screener
    sample_items = [
        {
            "symbol": "sh.600519", "code": "600519", "name": "甲", "type": "stock", "currency": "CNY",
            "price": 100.0, "pct_chg": 2.0, "amplitude": 3.0, "volume_ratio": 1.5, "turnover": 1.0,
            "amount": 5e8, "pe": 20.0, "date": "2026-12-18", "source": "tencent", "source_label": "腾讯行情",
            "is_demo": False, "limit_up": 110.0, "limit_down": 90.0,
        },
        {
            "symbol": "sh.510300", "code": "510300", "name": "乙", "type": "etf", "currency": "CNY",
            "price": 4.0, "pct_chg": -1.0, "amplitude": 2.0, "volume_ratio": 0.8, "turnover": 3.0,
            "amount": 1e9, "pe": None, "date": "2026-12-18", "source": "tencent", "source_label": "腾讯行情",
            "is_demo": False,
        },
        {
            "symbol": "hk.00700", "code": "00700", "name": "丙", "type": "stock", "currency": "HKD",
            "price": 300.0, "pct_chg": 0.5, "amplitude": 1.8, "volume_ratio": 1.1, "turnover": None,
            "amount": 2e9, "pe": None, "date": "2026-12-18", "source": "tencent", "source_label": "腾讯行情",
            "is_demo": False,
        },
    ]

    def fake_watchlist(symbols, meta=None):
        return {
            "items": [item for item in sample_items if item["symbol"] in symbols],
            "source": "tencent", "source_label": "腾讯行情", "is_demo": False, "stale": False,
            "as_of": "2026-12-18T15:00:00+08:00", "trade_date": "2026-12-18",
        }

    monkeypatch.setattr(screener.situation, "watchlist_payload", fake_watchlist)
    export = {
        "symbols": [item["symbol"] for item in sample_items],
        "meta": {"sh.600519": {"group": "核心"}},
    }
    monkeypatch.setattr(screener.watchlist, "export_data", lambda: export)
    run = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist"},
            "conditions": [_cond("price", ">", 0)],
            "sort": {"field": "pe", "order": "desc"},
            "limit": 10,
        },
    ).json()
    assert run["matched_count"] == 3 and run["skipped"] == []
    assert [item["symbol"] for item in run["items"]] == ["sh.600519", "sh.510300", "hk.00700"]
    assert run["items"][0]["fields"]["pe"] == 20.0
    assert "pe" not in run["items"][1]["fields"] and "pe" not in run["items"][2]["fields"]
    assert run["items"][2]["currency"] == "HKD"
    assert run["is_demo"] is False and run["data_meta"]["is_demo"] is False

    # turnover missing on HK -> skipped when used in a condition.
    filtered = client.post(
        "/api/daily/screener/run",
        json={
            "pool": {"type": "watchlist"},
            "conditions": [_cond("turnover", ">", 0)],
            "sort": {"field": "pct_chg", "order": "desc"},
        },
    ).json()
    assert filtered["evaluated_count"] == 2 and filtered["matched_count"] == 2
    assert filtered["skipped"] == [
        {"symbol": "hk.00700", "name": "丙", "field": "turnover", "reason": "字段缺失：换手率（turnover），不默认命中"}
    ]

    # watchlist payload failure surfaces as 400 with clear message (not 500).
    monkeypatch.setattr(screener.situation, "watchlist_payload", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("快照不可用")))
    failed = client.post(
        "/api/daily/screener/run",
        json={"pool": {"type": "watchlist"}, "conditions": [_cond("price", ">", 0)]},
    )
    assert failed.status_code == 400
    assert "行情快照获取失败" in failed.json()["detail"]
