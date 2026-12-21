from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone

import numpy as np
import pandas as pd

from tradegame_backend.config import Settings
from tradegame_backend.fund_data import (
    merge_nav_series,
    parse_fee_html,
    parse_lsjz_payload,
    parse_pingzhongdata,
)
from tradegame_backend.providers import ProviderRegistry
from tradegame_backend.services import FundService


def _ms_cst(year: int, month: int, day: int) -> int:
    dt = datetime(year, month, day, tzinfo=timezone(timedelta(hours=8)))
    return int(dt.timestamp() * 1000)


def test_parse_pingzhongdata_lsjz_and_fee_html():
    ping = (
        'var fS_name = "测试基金A";\n'
        'var Data_netWorthTrend = ['
        + json.dumps({"x": _ms_cst(2026, 12, 17), "y": 1.5, "equityReturn": 0.5, "unitMoney": ""})
        + ","
        + json.dumps({"x": _ms_cst(2026, 12, 18), "y": 1.52, "equityReturn": 1.33, "unitMoney": ""})
        + "];\n"
        'var Data_ACWorthTrend = ['
        + json.dumps([_ms_cst(2026, 12, 17), 1.8])
        + ","
        + json.dumps([_ms_cst(2026, 12, 18), 1.82])
        + "];\n"
        'var Data_fluctuationScale = {"categories": ["2026-06-30", "2026-09-30"], "series": [{"y": 88.1}, {"y": 90.5}]};\n'
        'var Data_currentFundManager = [{"name": "张三"}, {"name": "李四"}, {"name": "张三"}];\n'
    )
    parsed = parse_pingzhongdata(ping)
    assert parsed["name"] == "测试基金A"
    assert parsed["cumulative_nav"] == {"2026-12-17": 1.8, "2026-12-18": 1.82}
    assert parsed["unit_nav"] == {"2026-12-17": 1.5, "2026-12-18": 1.52}
    assert parsed["aum"] == 90.5 and parsed["aum_date"] == "2026-09-30"
    assert parsed["managers"] == ["张三", "李四"]

    lsjz = parse_lsjz_payload(
        {
            "Data": {
                "LSJZList": [
                    {"FSRQ": "2026-12-21", "DWJZ": "1.5300", "LJJZ": "1.8300", "JZZZL": "0.66"},
                    {"FSRQ": "bad-date", "DWJZ": "1.0", "LJJZ": "1.0"},
                    {"FSRQ": "2026-12-18", "DWJZ": "1.5200", "LJJZ": "--", "JZZZL": ""},
                ]
            }
        }
    )
    assert [row["date"] for row in lsjz] == ["2026-12-18", "2026-12-21"]
    assert lsjz[0]["cumulative_nav"] is None and lsjz[1]["unit_nav"] == 1.53
    unit, cumulative = merge_nav_series(parsed, lsjz)
    assert unit["2026-12-21"] == 1.53 and cumulative["2026-12-21"] == 1.83
    assert cumulative["2026-12-18"] == 1.82  # existing cumulative kept when lsjz has --
    assert unit["2026-12-17"] == 1.5

    fee_html = (
        "<table><tr><th>管理费率</th><td>1.20%（每年）</td></tr>"
        "<tr><th>托管费率</th><td>0.20%（每年）</td></tr>"
        "<tr><th>销售服务费率</th><td>---</td></tr></table>"
    )
    fees = parse_fee_html(fee_html)
    assert fees == {"management_fee": 0.012, "custody_fee": 0.002, "sales_service_fee": None}
    assert parse_fee_html("") == {"management_fee": None, "custody_fee": None, "sales_service_fee": None}


def _make_dataset(code: str) -> dict:
    end = pd.Timestamp("2026-12-18")
    index = pd.bdate_range(end=end, periods=252 * 4)
    t = np.arange(len(index), dtype=float)
    nav = 1.0 * np.exp(0.06 * t / 252.0 + 0.01 * np.sin(t / 30.0))
    cumulative = {ts.strftime("%Y-%m-%d"): round(float(value), 4) for ts, value in zip(index, nav)}
    unit = {day: round(value * 0.9, 4) for day, value in cumulative.items()}
    return {
        "code": code,
        "name": f"真实基金{code}",
        "unit_nav": unit,
        "cumulative_nav": cumulative,
        "aum": 123.4,
        "aum_date": "2026-09-30",
        "managers": ["基金经理甲"],
        "fees": {"management_fee": 0.012, "custody_fee": 0.002, "sales_service_fee": None},
        "latest_rows": 5,
    }


class FakeFundProvider:
    def __init__(self, failing_codes: set[str] | None = None) -> None:
        self.failing_codes = failing_codes or set()
        self.calls: list[str] = []
        self.fail_all = False

    def fetch_fund(self, code: str) -> dict:
        self.calls.append(code)
        if self.fail_all or code in self.failing_codes:
            raise RuntimeError(f"模拟 {code} 获取失败")
        return _make_dataset(code)


def test_fund_service_real_mode_metrics_rating_and_cache(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", docs_dir=tmp_path / "docs", force_demo=False)
    provider = FakeFundProvider()
    service = FundService(settings=settings, registry=None, provider=provider)
    body = service.overview()
    assert body["is_demo"] is False and body["mixed"] is False
    assert body["source"] == "eastmoney_fund" and "东方财富" in body["source_label"]
    assert body["real_count"] == 10 and body["demo_count"] == 0 and body["stale_count"] == 0
    assert body["summary"]["count"] == 10
    assert "非晨星官方评级" in body["disclaimer"] and "不构成投资建议" in body["disclaimer"]
    assert body["data_as_of"] == "2026-12-18"
    assert len(provider.calls) == 10  # all ten funds fetched once
    for fund in body["funds"]:
        assert fund["is_demo"] is False and fund["source"] == "eastmoney_fund"
        assert fund["source_label"] == "东方财富（基金）"
        assert fund["name"].startswith("真实基金")
        assert fund["nav_basis"] == "cumulative_nav"
        assert fund["nav_date"] == "2026-12-18"
        assert fund["latest_nav"] > 0 and fund["latest_cumulative_nav"] > fund["latest_nav"]
        assert len(fund["nav_series"]) >= 30
        assert fund["metrics"]["return_1y"] is not None and fund["metrics"]["return_1y"] > 0
        assert fund["metrics"]["return_3y_annualized"] > 0
        assert fund["metrics"]["max_drawdown"] <= 0
        assert fund["metrics"]["return_3m"] is not None and fund["metrics"]["return_6m"] is not None
        assert fund["rating"] in {1, 2, 3, 4, 5}
        assert "非晨星官方" in fund["rating_note"]
        assert fund["aum"] == 123.4 and fund["aum_date"] == "2026-09-30"
        assert fund["managers"] == ["基金经理甲"]
        assert fund["fee_rate"] == 0.012 and fund["custody_fee"] == 0.002
        assert fund["fee_source"] == "eastmoney_fund"

    # Second call within TTL uses memory cache (no new provider fetches).
    again = service.overview()
    assert len(provider.calls) == 10
    assert again["real_count"] == 10 and again["is_demo"] is False

    # Expire cache and make provider fail: stale cache should be served, not demo.
    with service._cache_lock:
        for code, (created, dataset) in list(service._cache.items()):
            service._cache[code] = (created - 99999.0, dataset)
    provider.fail_all = True
    stale = service.overview()
    assert stale["is_demo"] is False
    assert stale["source"] == "eastmoney_fund"
    assert stale["real_count"] == 10 and stale["stale_count"] == 10
    assert all(fund["stale"] is True for fund in stale["funds"])
    assert "上次成功缓存" in stale["disclaimer"]


def test_fund_service_partial_demo_fallback_and_registry_health(tmp_path):
    settings = Settings(data_dir=tmp_path / "data", docs_dir=tmp_path / "docs", force_demo=False)
    provider = FakeFundProvider(failing_codes={"110022"})
    registry = ProviderRegistry()
    service = FundService(settings=settings, registry=registry, provider=provider)
    body = service.overview()
    assert body["is_demo"] is True and body["mixed"] is True
    assert body["real_count"] == 9 and body["demo_count"] == 1
    assert body["source"] == "mixed"
    demo = next(fund for fund in body["funds"] if fund["code"] == "110022")
    assert demo["is_demo"] is True and demo["source"] == "demo"
    assert "回退演示数据" in demo["data_note"]
    assert demo["rating"] in {3, 4, 5} and "演示星级" in demo["rating_note"]
    real = next(fund for fund in body["funds"] if fund["code"] != "110022")
    assert real["is_demo"] is False
    snapshot = {item["name"]: item for item in registry.snapshot()}
    assert "eastmoney_fund" in snapshot
    assert snapshot["eastmoney_fund"]["success_count"] >= 1
    assert snapshot["eastmoney_fund"]["error_count"] >= 1
    assert "eastmoney_fund" in ProviderRegistry.LABELS

    # Force demo mode never calls the network provider.
    demo_provider = FakeFundProvider()
    demo_service = FundService(
        settings=Settings(data_dir=tmp_path / "data2", docs_dir=tmp_path / "docs", force_demo=True),
        registry=None,
        provider=demo_provider,
    )
    demo_body = demo_service.overview()
    assert demo_provider.calls == []
    assert demo_body["is_demo"] is True and demo_body["mixed"] is False
    assert demo_body["source"] == "demo" and demo_body["real_count"] == 0
