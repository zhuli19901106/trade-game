from __future__ import annotations

import math

import numpy as np
import pandas as pd

from tradegame_backend.config import Settings
from tradegame_backend.etf_data import (
    compute_tracking_window,
    parse_etf_index_kline,
    parse_holdings_js,
    parse_jbgk_html,
)
from tradegame_backend.etf_service import EtfService
from tradegame_backend.providers import ProviderRegistry


def test_parse_jbgk_holdings_and_index_kline():
    # Upstream HTML omits several closing </td> tags; parser must tolerate it.
    jbgk = (
        '<table class="info w790">'
        "<tr><th>基金全称</th><td>测试沪深300ETF</td><th>基金简称</th><td>测试ETF</td></tr>"
        "<tr><th>基金代码</th><td>510300（主代码）<th>基金类型</th><td>指数型-股票</td></tr>"
        "<tr><th>发行日期</th><td>2020年01月02日</td><th>成立日期/规模</th><td>2020年01月10日 / 10.50亿份</td></tr>"
        "<tr><th>净资产规模</th><td>12.34亿元（截止至：2026年09月30日）<th>份额规模</th>"
        "<td><a href='gmbd.html'>8.8800亿份</a>（截止至：2026年09月30日）</td></tr>"
        "<tr><th>基金管理人</th><td><a>测试基金</a></td><th>基金托管人</th><td>测试银行</td></tr>"
        "<tr><th>基金经理人</th><td><a>张三</a>、<a>李四</a></td><th>成立来分红</th><td>每份累计0.10元（2次）</td></tr>"
        "<tr><th>管理费率</th><td>0.15%（每年）</td><th>托管费率</th><td>0.05%（每年）</td></tr>"
        "<tr><th>销售服务费率</th><td>---（每年）</td><th>最高认购费率</th><td>1.00%</td></tr>"
        "<tr><th>最高赎回费率</th><td>0.50%</td><th>业绩比较基准</th><td>沪深300指数</td></tr>"
        "<tr><th>跟踪标的</th><td>沪深300指数</td></tr>"
        "</table>"
        "<div class='box'><label>投资目标</label><p>紧密跟踪标的指数。</p></div>"
    )
    basic = parse_jbgk_html(jbgk)
    assert basic["full_name"] == "测试沪深300ETF"
    assert basic["short_name"] == "测试ETF"
    assert basic["fund_type"] == "指数型-股票"
    assert basic["issue_date"] == "2020-01-02"
    assert basic["inception_date"] == "2020-01-10"
    assert basic["inception_scale"] == "10.50亿份"
    assert basic["aum"] == 12.34 and basic["aum_date"] == "2026-09-30"
    assert basic["shares"] == 8.88 and basic["shares_date"] == "2026-09-30"
    assert basic["company"] == "测试基金" and basic["custodian"] == "测试银行"
    assert basic["managers"] == ["张三", "李四"]
    assert basic["dividend"] == "每份累计0.10元（2次）"
    assert basic["management_fee"] == 0.0015 and basic["custody_fee"] == 0.0005
    assert basic["sales_service_fee"] is None
    assert basic["subscription_fee_max"] == 0.01 and basic["redemption_fee_max"] == 0.005
    assert basic["benchmark"] == "沪深300指数" and basic["tracking_target"] == "沪深300指数"
    assert basic["objective"] == "紧密跟踪标的指数。"
    assert parse_jbgk_html("")["management_fee"] is None

    stock_js = (
        'var apidata={ content:"'
        "<div class='box'><div class='boxitem'><h4 class='t'>测试ETF 2026年3季度股票投资明细"
        " 来源：天天基金 截止至：<font class='px12'>2026-09-30</font></h4>"
        "<table><tbody>"
        "<tr><td>1</td><td>300308</td><td>中际旭创</td><td>--</td><td>--</td><td>资讯</td>"
        "<td>3.56%</td><td>470.63</td><td>380,479.67</td></tr>"
        "<tr><td>2</td><td>600519</td><td>贵州茅台</td><td>--</td><td>--</td><td>资讯</td>"
        "<td>3.09%</td><td>262.74</td><td>330,685.92</td></tr>"
        "</tbody></table></div></div>"
        '",arryear:[2026]};'
    )
    stock = parse_holdings_js(stock_js, "jjcc")
    assert stock and stock["kind"] == "jjcc" and stock["report_date"] == "2026-09-30"
    assert stock["period_label"] == "2026年3季度股票投资明细"
    assert len(stock["items"]) == 2
    assert stock["items"][0] == {
        "rank": 1,
        "code": "300308",
        "name": "中际旭创",
        "weight_pct": 3.56,
        "shares_wan": 470.63,
        "market_value_wan": 380479.67,
    }
    assert stock["items"][1]["market_value_wan"] == 330685.92

    bond_js = (
        'var apidata={ content:"'
        "<div class='box'><div class='boxitem'><h4 class='t'>测试ETF 2026年3季度债券投资明细"
        " 截止至：<font class='px12'>2026-09-30</font></h4>"
        "<table><tbody>"
        "<tr><td>1</td><td>019834</td><td>26国债08</td><td>26.72%</td><td>195,775.03</td></tr>"
        "</tbody></table></div></div>"
        '",arryear:[2026]};'
    )
    bond = parse_holdings_js(bond_js, "zqcc")
    assert bond and bond["kind"] == "zqcc" and len(bond["items"]) == 1
    assert bond["items"][0]["weight_pct"] == 26.72
    assert bond["items"][0]["shares_wan"] is None
    assert bond["items"][0]["market_value_wan"] == 195775.03
    assert parse_holdings_js('var apidata={ content:"",arryear:[],curyear:2026};', "jjcc") is None

    index_payload = {
        "data": {
            "name": "沪深300",
            "klines": [
                "2026-12-17,1,4000.0,2,3,4,5,6,7,8,9",
                "2026-12-18,1,4010.5,2,3,4,5,6,7,8,9",
                "bad-line",
            ],
        }
    }
    parsed_index = parse_etf_index_kline(index_payload)
    assert parsed_index["name"] == "沪深300"
    assert parsed_index["closes"] == {"2026-12-17": 4000.0, "2026-12-18": 4010.5}


def test_compute_tracking_window_math():
    days = pd.bdate_range(end="2026-12-18", periods=130)
    index_close = {day.strftime("%Y-%m-%d"): 100.0 for day in days}
    # Fund returns alternate +0.1% / -0.1% while the index is flat: the daily
    # return difference is +/-0.001 (mean 0), so sample std ~= 0.001 (ddof=1),
    # annualized by sqrt(252).
    fund_nav: dict[str, float] = {}
    value = 1.0
    for index, day in enumerate(days):
        if index > 0:
            value *= 1.001 if index % 2 == 1 else 0.999
        fund_nav[day.strftime("%Y-%m-%d")] = value
    window = compute_tracking_window(fund_nav, index_close, 120, 60)
    assert window is not None
    n = window["trading_days"]
    expected_te = 0.001 * math.sqrt(n / (n - 1)) * math.sqrt(252.0)
    assert abs(window["tracking_error"] - expected_te) < 2e-4
    assert window["index_return"] == 0.0
    assert window["tracking_difference"] == window["fund_return"]
    assert compute_tracking_window(fund_nav, index_close, 120, 500) is None
    assert compute_tracking_window({}, index_close, 120, 10) is None


def _make_dataset(code: str) -> dict:
    days = pd.bdate_range(end="2026-12-18", periods=780)
    cumulative = {}
    unit = {}
    for index, day in enumerate(days):
        value = math.exp(0.0003 * index + 0.0006 * math.sin(index / 9.0))
        key = day.strftime("%Y-%m-%d")
        cumulative[key] = round(value, 6)
        unit[key] = round(value * 0.5, 6)
    if code == "511010":
        holdings = {
            "kind": "zqcc",
            "report_date": "2026-09-30",
            "period_label": "2026年3季度债券投资明细",
            "items": [
                {
                    "rank": 1,
                    "code": "019834",
                    "name": "26国债08",
                    "weight_pct": 26.72,
                    "shares_wan": None,
                    "market_value_wan": 195775.03,
                }
            ],
        }
    elif code == "518880":
        holdings = None
    else:
        holdings = {
            "kind": "jjcc",
            "report_date": "2026-09-30",
            "period_label": "2026年3季度股票投资明细",
            "items": [
                {
                    "rank": i,
                    "code": f"60000{i}",
                    "name": f"测试成分{i}",
                    "weight_pct": round(4.0 - i * 0.2, 2),
                    "shares_wan": 100.0 + i,
                    "market_value_wan": 10000.0 + i * 100,
                }
                for i in range(1, 11)
            ],
        }
    targets = {
        "510300": ("沪深300指数", "sh.000300"),
        "511010": ("上证5年期国债指数", None),
        "518880": ("黄金9999", None),
    }
    target, _ = targets.get(code, ("沪深300指数", "sh.000300"))
    return {
        "code": code,
        "name": f"测试ETF{code}",
        "unit_nav": unit,
        "cumulative_nav": cumulative,
        "aum": 12.34,
        "aum_date": "2026-09-30",
        "managers": ["测试经理"],
        "basic": {
            "full_name": f"测试基金{code}",
            "short_name": f"测试ETF{code}",
            "fund_type": "指数型-股票",
            "issue_date": "2020-01-02",
            "inception_date": "2020-01-10",
            "inception_scale": "10.50亿份",
            "aum": 12.34,
            "aum_date": "2026-09-30",
            "shares": 8.88,
            "shares_date": "2026-09-30",
            "company": "测试基金公司",
            "custodian": "测试银行",
            "managers": ["测试经理"],
            "dividend": "每份累计0.10元（2次）",
            "management_fee": 0.0015,
            "custody_fee": 0.0005,
            "sales_service_fee": None,
            "subscription_fee_max": 0.01,
            "redemption_fee_max": 0.005,
            "benchmark": target,
            "tracking_target": target,
            "objective": "紧密跟踪标的指数。",
        },
        "fees": {"management_fee": 0.0015, "custody_fee": 0.0005, "sales_service_fee": None},
        "holdings": holdings,
        "notes": [] if holdings else ["基金档案未披露股票/债券前十大持仓（可能为黄金等商品 ETF，或最新报告期尚未披露）"],
    }


def _make_index_closes() -> dict[str, float]:
    days = pd.bdate_range(end="2026-12-18", periods=780)
    return {
        day.strftime("%Y-%m-%d"): round(100.0 * math.exp(0.00028 * index), 4)
        for index, day in enumerate(days)
    }


class FakeEtfProvider:
    def __init__(self) -> None:
        self.profile_calls: list[str] = []
        self.index_calls: list[str] = []
        self.fail_profile = False
        self.fail_index = False

    def fetch_etf_profile(self, code: str, year: int | None = None) -> dict:
        self.profile_calls.append(code)
        if self.fail_profile:
            raise RuntimeError(f"模拟 {code} 获取失败")
        return _make_dataset(code)

    def fetch_index_kline(self, index_symbol: str, bars: int = 800) -> dict:
        self.index_calls.append(index_symbol)
        if self.fail_index:
            raise RuntimeError("模拟指数日线失败")
        name = "黄金9999" if index_symbol == "118.AU9999" else "沪深300"
        return {"name": name, "closes": _make_index_closes()}


class FakeTencent:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False
        self.quote: dict = {
            "symbol": "sh.510300",
            "price": 4.065,
            "iopv": 4.0643,
            "premium_rate": 0.0002,
            "latest_nav": 4.0694,
            "timestamp": "2026-12-21 15:00:00",
        }
        self.override_quote: dict | None = None

    def get_quotes(self, symbols: list[str]) -> dict:
        self.calls += 1
        if self.fail:
            raise RuntimeError("模拟腾讯行情失败")
        quote = dict(self.override_quote if self.override_quote is not None else self.quote)
        quote["symbol"] = symbols[0]
        return {symbols[0]: quote}


def _settings(tmp_path, force_demo: bool = False) -> Settings:
    return Settings(data_dir=tmp_path / "data", docs_dir=tmp_path / "docs", force_demo=force_demo)


def test_etf_service_real_premium_tracking_holdings_and_cache(tmp_path):
    provider = FakeEtfProvider()
    tencent = FakeTencent()
    service = EtfService(_settings(tmp_path), ProviderRegistry(), provider, tencent)
    body = service.get_etf("sh.510300")
    assert body["is_demo"] is False and body["stale"] is False
    assert body["source"] == "eastmoney_fund"
    assert "腾讯" in body["source_label"]
    assert body["data_note"] is None
    assert body["profile"]["full_name"] == "测试基金510300"
    assert body["profile"]["shares"] == 8.88
    assert body["profile"]["managers"] == ["测试经理"]
    assert body["fees"]["management_fee"] == 0.0015 and body["fees"]["custody_fee"] == 0.0005
    assert body["fees"]["source"] == "eastmoney_fund"
    premium = body["premium"]
    assert premium["basis"] == "iopv" and premium["source"] == "tencent"
    assert premium["price"] == 4.065 and premium["iopv"] == 4.0643
    assert abs(premium["premium_rate"] - (4.065 / 4.0643 - 1.0)) < 1e-5
    expected_nav = _make_dataset("510300")["unit_nav"]["2026-12-18"]
    assert premium["latest_nav"] == expected_nav and premium["nav_date"] == "2026-12-18"
    tracking = body["tracking"]
    assert tracking["available"] is True and tracking["source"] == "eastmoney_index"
    assert tracking["index_symbol"] == "sh.000300" and tracking["index_name"] == "沪深300"
    assert [window["key"] for window in tracking["windows"]] == ["1y", "3y"]
    for window in tracking["windows"]:
        assert window["tracking_error"] > 0
        assert window["trading_days"] > 100
        assert window["fund_return"] is not None and window["index_return"] is not None
    holdings = body["holdings"]
    assert holdings["kind"] == "jjcc" and holdings["report_date"] == "2026-09-30"
    assert len(holdings["items"]) == 10 and holdings["top10_weight_pct"] > 0
    assert holdings["is_demo"] is False
    assert provider.profile_calls == ["510300"] and provider.index_calls == ["sh.000300"]
    assert tencent.calls == 1

    # Second call within TTL uses profile/quote/index caches.
    again = service.get_etf("sh.510300")
    assert again["is_demo"] is False
    assert provider.profile_calls == ["510300"] and provider.index_calls == ["sh.000300"]
    assert tencent.calls == 1


def test_etf_service_unsupported_tracking_nav_fallback_and_stale(tmp_path):
    provider = FakeEtfProvider()
    tencent = FakeTencent()
    # 511010: no index mapping; quote has price but no IOPV -> NAV fallback.
    tencent.override_quote = {
        "price": 100.0,
        "iopv": None,
        "premium_rate": None,
        "latest_nav": None,
        "timestamp": "2026-12-21 15:00:00",
    }
    service = EtfService(_settings(tmp_path), ProviderRegistry(), provider, tencent)
    body = service.get_etf("sh.511010")
    assert body["is_demo"] is False
    assert body["tracking"]["available"] is False
    assert "债券" in body["tracking"]["reason"] and body["tracking"]["windows"] == []
    assert body["premium"]["basis"] == "nav" and body["premium"]["source"] == "eastmoney_fund"
    nav_latest = body["premium"]["latest_nav"]
    assert abs(body["premium"]["premium_rate"] - (100.0 / nav_latest - 1.0)) < 1e-6
    assert "滞后" in body["premium"]["note"]
    assert body["holdings"]["kind"] == "zqcc" and len(body["holdings"]["items"]) == 1
    assert "日频" in str(body["premium"]["frequency"])
    assert provider.index_calls == []

    # 518880: gold ETF with no stock/bond holdings -> note only, no data_note error.
    # S5-012: tracking now uses Eastmoney SGE gold spot (118.AU9999) same-currency series.
    tencent.override_quote = None
    gold = service.get_etf("sh.518880")
    assert gold["is_demo"] is False
    assert gold["holdings"]["items"] == [] and "未披露" in gold["holdings"]["note"]
    assert gold["data_note"] is None
    gold_tracking = gold["tracking"]
    assert gold_tracking["available"] is True and gold_tracking["stale"] is False
    assert gold_tracking["index_symbol"] == "118.AU9999"
    assert gold_tracking["index_name"] == "黄金9999"
    assert "黄金现货" in gold_tracking["source_label"]
    assert [window["key"] for window in gold_tracking["windows"]] == ["1y", "3y"]
    assert all(window["tracking_error"] > 0 for window in gold_tracking["windows"])
    assert any("黄金 9999 现货" in caveat for caveat in gold_tracking["caveats"])
    assert provider.index_calls == ["118.AU9999"]

    # Expire caches and fail network: stale profile/quote served with stale flags.
    with service._lock:
        for code, (_, dataset) in list(service._profile_cache.items()):
            service._profile_cache[code] = (0.0, dataset)
        for symbol, (_, quote) in list(service._quote_cache.items()):
            service._quote_cache[symbol] = (0.0, quote)
    provider.fail_profile = True
    tencent.fail = True
    stale = service.get_etf("sh.518880")
    assert stale["is_demo"] is False and stale["stale"] is True
    assert stale["premium"]["stale"] is True
    assert "缓存" in str(stale["data_note"])


def test_etf_service_fallback_demo_and_force_demo(tmp_path):
    provider = FakeEtfProvider()
    provider.fail_profile = True
    tencent = FakeTencent()
    service = EtfService(_settings(tmp_path), ProviderRegistry(), provider, tencent)
    fallback = service.get_etf("sh.510300")
    assert fallback["is_demo"] is True and fallback["source"] == "demo"
    assert "回退演示数据" in fallback["data_note"]
    assert fallback["premium"]["source"] == "demo"
    assert fallback["tracking"]["is_demo"] is True
    assert fallback["holdings"]["is_demo"] is True and len(fallback["holdings"]["items"]) == 10
    assert tencent.calls == 0

    # Force-demo never calls the providers and marks every block as demo.
    calls = FakeEtfProvider()
    spy_tencent = FakeTencent()
    demo_service = EtfService(
        _settings(tmp_path / "demo", force_demo=True), None, calls, spy_tencent
    )
    demo = demo_service.get_etf("sh.510300")
    assert demo["is_demo"] is True and demo["source"] == "demo"
    assert calls.profile_calls == [] and calls.index_calls == []
    assert spy_tencent.calls == 0
    assert demo["premium"]["basis"] == "iopv" and demo["premium"]["iopv"] > 0
    assert demo["profile"]["fund_type"].startswith("演示")
    assert len(demo["tracking"]["windows"]) == 2
    assert all(window["tracking_error"] > 0 for window in demo["tracking"]["windows"])
    assert demo["fees"]["source"] == "demo"
    gold = demo_service.get_etf("sh.518880")
    assert gold["holdings"]["items"] == [] and gold["holdings"]["is_demo"] is True
    assert gold["tracking"]["available"] is True and gold["tracking"]["is_demo"] is True
    assert gold["tracking"]["index_symbol"] == "118.AU9999"
    assert all(window["tracking_error"] > 0 for window in gold["tracking"]["windows"])
    bond = demo_service.get_etf("sh.511010")
    assert bond["tracking"]["available"] is False and "债券" in bond["tracking"]["reason"]
    assert bond["holdings"]["kind"] == "bond"
