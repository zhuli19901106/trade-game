from __future__ import annotations

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.main import create_app
from tradegame_backend.providers import ProviderError
from tradegame_backend.realtime import A_SHARE_FS, EastmoneyRealtimeProvider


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


def test_moneyflow_demo_periods(client):
    expected = {
        "today": ("今日", "涨跌幅"),
        "3d": ("3日", "3日涨跌幅"),
        "5d": ("5日", "5日涨跌幅"),
    }
    snapshots = {}
    for period, (period_label, pct_label) in expected.items():
        response = client.get("/api/market/moneyflow", params={"limit": 5, "period": period})
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["is_demo"] is True and body["source"] == "demo"
        assert body["period"] == period
        assert body["period_label"] == period_label
        assert body["pct_label"] == pct_label
        assert body["limit"] == 5
        assert len(body["inflow"]) == 5 and len(body["outflow"]) == 5
        inflow_values = [item["main_inflow"] for item in body["inflow"]]
        outflow_values = [item["main_inflow"] for item in body["outflow"]]
        assert inflow_values == sorted(inflow_values, reverse=True)
        assert outflow_values == sorted(outflow_values)
        for item in body["inflow"] + body["outflow"]:
            assert item["symbol"].count(".") == 1
            assert item["code"] and item["name"]
            assert item["price"] is not None
            assert item["pct_chg"] is not None
            assert item["main_inflow"] is not None
            assert item["main_inflow_ratio"] is not None
        snapshots[period] = response.json()
    # Multi-day demo data is deterministic per date but distinct from today.
    assert snapshots["today"]["inflow"] != snapshots["3d"]["inflow"]
    assert snapshots["3d"]["inflow"] != snapshots["5d"]["inflow"]
    again = client.get("/api/market/moneyflow", params={"limit": 5, "period": "3d"}).json()
    assert again["inflow"] == snapshots["3d"]["inflow"]
    # Default period remains today for backward compatibility.
    default = client.get("/api/market/moneyflow", params={"limit": 3}).json()
    assert default["period"] == "today" and len(default["inflow"]) == 3

    bad = client.get("/api/market/moneyflow", params={"period": "10d"})
    assert bad.status_code == 400
    assert "today / 3d / 5d" in bad.json()["detail"]


def test_eastmoney_moneyflow_top_field_mapping(monkeypatch):
    provider = EastmoneyRealtimeProvider()
    calls: list[dict] = []
    row = {
        "f2": 1500.0,
        "f3": 99.0,
        "f127": 12.5,
        "f109": 23.4,
        "f12": "600519",
        "f13": 1,
        "f14": "贵州茅台",
        "f62": 111.0,
        "f184": 1.1,
        "f267": 222.0,
        "f268": 2.2,
        "f164": 333.0,
        "f165": 3.3,
    }
    sz_row = {
        "f2": 200.5,
        "f3": -1.5,
        "f127": -4.2,
        "f109": -8.8,
        "f12": "300750",
        "f13": 0,
        "f14": "宁德时代",
        "f62": -555.0,
        "f184": -2.5,
        "f267": -666.0,
        "f268": -3.6,
        "f164": -777.0,
        "f165": -4.7,
    }

    def fake_clist(fs, fields, *, fid="f3", po=1, pz=20):
        calls.append({"fs": fs, "fields": fields, "fid": fid, "po": po, "pz": pz})
        return [row, sz_row][:pz]

    monkeypatch.setattr(provider, "_clist", fake_clist)

    expectations = {
        "today": ("f62", ("f3", "f62", "f184"), 99.0, 111.0, 1.1, -1.5, -555.0, -2.5),
        "3d": ("f267", ("f127", "f267", "f268"), 12.5, 222.0, 2.2, -4.2, -666.0, -3.6),
        "5d": ("f164", ("f109", "f164", "f165"), 23.4, 333.0, 3.3, -8.8, -777.0, -4.7),
    }
    for period, (fid, fields, pct, flow, ratio, sz_pct, sz_flow, sz_ratio) in expectations.items():
        items = provider.get_moneyflow_top(period, 1, 2)
        assert [item["symbol"] for item in items] == ["sh.600519", "sz.300750"]
        assert items[0]["name"] == "贵州茅台" and items[0]["price"] == 1500.0
        assert items[0]["pct_chg"] == pct
        assert items[0]["main_inflow"] == flow
        assert items[0]["main_inflow_ratio"] == ratio
        assert items[1]["pct_chg"] == sz_pct
        assert items[1]["main_inflow"] == sz_flow
        assert items[1]["main_inflow_ratio"] == sz_ratio
        for item in items:
            assert item["volume"] is None and item["amount"] is None
            assert item["turnover"] is None and item["pe"] is None
            assert item["speed"] is None and item["change_5m"] is None
        call = calls[-1]
        assert call["fs"] == A_SHARE_FS
        assert call["fid"] == fid and call["po"] == 1 and call["pz"] == 2
        for field in fields:
            assert field in call["fields"].split(",")
        assert "f13" in call["fields"].split(",")

    # Invalid periods are rejected before touching the network.
    with pytest.raises(ProviderError):
        provider.get_moneyflow_top("10d", 1, 2)
