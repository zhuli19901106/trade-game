from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.main import create_app
from tradegame_backend.providers import ProviderError
from tradegame_backend.realtime import SinaAltProvider


def _raw_parts(code: str, name: str, pct: float, lead_code: str, lead_name: str, lead_pct: float) -> str:
    return ",".join(
        [
            code,
            name,
            "20",
            "10.5",
            "0.1",
            f"{pct}",
            "100000",
            "2000000",
            lead_code,
            f"{lead_pct}",
            "9.8",
            "0.1",
            lead_name,
        ]
    )


def test_sina_alt_boards_and_info_from_classification_cache():
    concept_raw = {
        "gn_a": _raw_parts("gn_a", "概念A", 2.5, "sh600000", "浦发银行", 1.2).split(","),
        "gn_b": _raw_parts("gn_b", "概念B", -1.2, "sz000001", "平安银行", 0.5).split(","),
        "gn_CXO": _raw_parts("gn_CXO", "CXO概念", -0.3, "sz300363", "博腾股份", 0.8).split(","),
    }
    region_raw = {
        "diyu_x": _raw_parts("diyu_x", "示例地区", 3.1, "sz300750", "宁德时代", 4.2).split(","),
    }
    legacy_raw = {
        "new_zzhy": _raw_parts("new_zzhy", "综合行业", 0.8, "sh600519", "贵州茅台", 2.0).split(","),
    }

    class FakeProvider(SinaAltProvider):
        def _fetch_raw(self, cache_key, url, params=None):
            if cache_key == "class:concept":
                assert params == {"param": "class"}
                return concept_raw
            if cache_key == "class:region":
                assert params == {"param": "area"}
                return region_raw
            if cache_key == "industry":
                return legacy_raw
            raise AssertionError(f"unexpected source {cache_key}")

    fake = FakeProvider()
    boards = fake.get_concept_boards(10)
    assert [item["name"] for item in boards] == ["概念A", "CXO概念", "概念B"]
    assert [item["code"] for item in boards] == ["gn_a", "gn_CXO", "gn_b"]
    assert boards[0]["code"] == "gn_a" and boards[0]["pct_chg"] == 2.5
    assert boards[0]["main_inflow"] is None
    assert boards[0]["lead_stock"]["symbol"] == "sh.600000"
    assert boards[0]["lead_stock"]["code"] == "600000"
    assert boards[0]["lead_stock"]["name"] == "浦发银行"
    assert fake.get_alt_boards("region", 10)[0]["code"] == "diyu_x"
    assert fake.get_alt_boards("industry", 10)[0]["code"] == "new_zzhy"

    info = fake.get_sector_info("gn_a")
    assert info["name"] == "概念A" and info["pct_chg"] == 2.5
    assert info["main_inflow"] is None and info["lead_stock"]["symbol"] == "sh.600000"
    assert fake.get_sector_info("diyu_x")["name"] == "示例地区"
    assert fake.get_sector_info("new_zzhy")["name"] == "综合行业"
    # Some Sina concept codes have mixed-case letters; lookup is case-insensitive
    # and the canonical code from the source is returned.
    mixed = fake.get_sector_info("gn_cxo")
    assert mixed["code"] == "gn_CXO" and mixed["name"] == "CXO概念"
    assert fake.get_sector_info("gn_CXO")["name"] == "CXO概念"
    with pytest.raises(ProviderError):
        fake.get_sector_info("gn_missing")


@pytest.fixture()
def client(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-demo.md").write_text(
        "---\ntitle: 示例章节\norder: 1\nsummary: 用于测试的章节\ncategory: 入门\n---\n\n# 示例章节\n\n正文内容。\n",
        encoding="utf-8",
    )
    settings = Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=False)
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_sectors_concept_region_sina_fallback_and_sector_detail(client, monkeypatch):
    services = client.app.state.services
    calls = {"boards": 0}

    def fake_eastmoney_boards(kind, limit):
        raise ProviderError("模拟东财 clist 限流 RemoteDisconnected")

    def fake_alt_boards(kind, limit):
        calls["boards"] += 1
        base = {"concept": ("gn_demo", "概念示例"), "region": ("diyu_demo", "地域示例"), "industry": ("new_demo", "行业示例")}
        code, name = base[kind]
        return [
            {
                "code": code,
                "name": name,
                "pct_chg": 1.25,
                "main_inflow": None,
                "lead_stock": {"symbol": "sh.600519", "code": "600519", "name": "贵州茅台", "pct_chg": 2.1},
            }
        ][:limit]

    members = [
        {"symbol": "sh.600519", "code": "600519", "name": "贵州茅台", "price": 1500.0, "pct_chg": 2.1, "amount": 5e9, "turnover": 0.5, "pe": 22.0},
        {"symbol": "sz.000858", "code": "000858", "name": "五粮液", "price": 150.0, "pct_chg": -0.8, "amount": 2e9, "turnover": 0.7, "pe": 18.0},
        {"symbol": "sh.600809", "code": "600809", "name": "山西汾酒", "price": 200.0, "pct_chg": 0.0, "amount": 1e9, "turnover": 0.4, "pe": 25.0},
    ]

    monkeypatch.setattr(services.situation.eastmoney, "get_boards", fake_eastmoney_boards)
    monkeypatch.setattr(services.situation.sina_alt, "get_alt_boards", fake_alt_boards)
    monkeypatch.setattr(
        services.situation.sina_alt,
        "get_sector_info",
        lambda code: {
            "code": code,
            "name": "概念示例" if code.startswith("gn_") else "地域示例",
            "pct_chg": 1.25,
            "main_inflow": None,
            "lead_stock": {"symbol": "sh.600519", "code": "600519", "name": "贵州茅台", "pct_chg": 2.1},
        },
    )
    monkeypatch.setattr(services.situation.sina_alt, "get_industry_count", lambda code: 40)
    monkeypatch.setattr(services.situation.sina_alt, "get_industry_members", lambda code, limit: list(members))

    for kind, expected_label, code, name in (
        ("concept", "概念板块（新浪备用源）", "gn_demo", "概念示例"),
        ("region", "地域板块（新浪备用源）", "diyu_demo", "地域示例"),
        ("industry", "行业板块（新浪备用源）", "new_demo", "行业示例"),
    ):
        response = client.get("/api/market/sectors", params={"kind": kind, "limit": 5})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["is_demo"] is False
        assert body["source"] == "sina"
        assert body["source_label"] == "新浪财经（备用源）"
        assert body["label"] == expected_label
        assert body["kind"] == kind
        assert body["items"][0]["code"] == code and body["items"][0]["name"] == name
        assert body["items"][0]["main_inflow"] is None
        assert body["stale"] is False
    assert calls["boards"] == 3
    # Eastmoney failure was recorded for provider health/diagnostics.
    state = {item["name"]: item for item in services.registry.snapshot()}
    assert state["eastmoney_list"]["state"] == "error"
    assert "模拟东财" in (state["eastmoney_list"]["last_error"] or "")

    for code, name in (("gn_demo", "概念示例"), ("diyu_demo", "地域示例")):
        detail = client.get(f"/api/market/sector/{code}")
        assert detail.status_code == 200, detail.text
        body = detail.json()
        assert body["is_demo"] is False and body["source"] == "sina"
        assert body["source_label"] == "新浪财经（备用源）"
        assert body["code"] == code and body["name"] == name
        assert body["main_inflow"] is None
        assert len(body["members"]) == 3
        assert body["members_total"] == 40 and body["members_partial"] is True
        stats = body["stats"]
        assert stats["up"] == 1 and stats["down"] == 1 and stats["flat"] == 1
        assert stats["partial"] is True and "展示的前 3 只" in stats["basis"] and "共 40 只" in stats["basis"]
        assert body["lead_stock"]["symbol"] == "sh.600519"

    bad = client.get("/api/market/sector/bad-code")
    assert bad.status_code == 400 and "gn_xxx" in bad.json()["detail"]


def test_sectors_fallback_still_works_when_eastmoney_in_cooldown(client, monkeypatch):
    services = client.app.state.services
    services.registry.mark_error("eastmoney_list", "模拟冷却", cooldown_seconds=600)

    def should_not_call(*args, **kwargs):
        raise AssertionError("Eastmoney should be skipped during cooldown")

    monkeypatch.setattr(services.situation.eastmoney, "get_boards", should_not_call)
    monkeypatch.setattr(
        services.situation.sina_alt,
        "get_alt_boards",
        lambda kind, limit: [
            {"code": "gn_cooldown", "name": "冷却期备用", "pct_chg": 0.5, "main_inflow": None, "lead_stock": None}
        ][:limit],
    )
    response = client.get("/api/market/sectors", params={"kind": "concept", "limit": 3})
    assert response.status_code == 200
    body = response.json()
    assert body["source"] == "sina" and body["is_demo"] is False
    assert body["label"] == "概念板块（新浪备用源）"
    assert body["items"][0]["code"] == "gn_cooldown"
