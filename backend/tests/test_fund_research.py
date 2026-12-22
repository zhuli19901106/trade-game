from __future__ import annotations

import math

import pandas as pd

from tradegame_backend.config import Settings
from tradegame_backend.fund_research import (
    FundResearchService,
    _holding_symbol,
    build_risk_stats,
    weighted_median,
)


def test_weighted_median_and_risk_stats_helpers():
    assert weighted_median([(10.0, 1.0), (20.0, 2.0), (100.0, 1.0)]) == 20.0
    assert weighted_median([(None, 1.0), (5.0, None), (8.0, 0.0)]) is None
    assert weighted_median([(12.0, 1.0), (30.0, 1.0)]) == 12.0
    assert _holding_symbol("600519") == "sh.600519"
    assert _holding_symbol("300750") == "sz.300750"
    assert _holding_symbol("00700") == "hk.00700"
    assert _holding_symbol("NVDA") is None

    days = pd.bdate_range(end="2026-12-18", periods=253)
    value = 1.0
    nav = {}
    for index, day in enumerate(days):
        if index > 0:
            value *= 1.0005
        nav[day.strftime("%Y-%m-%d")] = value
    stats = build_risk_stats(nav)
    assert stats["trading_days"] == 252
    assert abs(stats["return_3y_annualized"] - round(1.0005**252 - 1.0, 4)) < 1e-4
    assert stats["max_drawdown"] == 0.0
    assert stats["sharpe"] is None and stats["calmar"] is None
    assert stats["positive_day_ratio"] == 1.0
    assert stats["sortino"] is None  # no downside days with MAR=2%
    empty = build_risk_stats({})
    assert empty["trading_days"] == 0 and empty["sharpe"] is None


def _fund(code: str, name: str, category: str, metrics: dict, *, demo: bool = False, **kwargs) -> dict:
    base = {
        "symbol": f"fund.{code}",
        "code": code,
        "name": name,
        "category": category,
        "company": "测试基金公司",
        "fee_rate": 0.012,
        "custody_fee": 0.002,
        "sales_service_fee": None,
        "fee_source": "eastmoney_fund",
        "benchmark": "测试基准",
        "risk": "中高风险",
        "description": "测试基金",
        "rating": 3,
        "rating_note": "演示星级" if demo else "教学星级（演示方法，非晨星官方评级）",
        "aum": 100.0,
        "aum_date": "2026-09-30",
        "managers": ["经理甲"],
        "source": "demo" if demo else "eastmoney_fund",
        "source_label": "演示数据" if demo else "东方财富（基金）",
        "is_demo": demo,
        "stale": False,
        "data_note": "演示数据" if demo else None,
        "nav_date": "2026-12-18",
        "latest_nav": 1.2,
        "latest_cumulative_nav": 1.5,
        "nav_basis": "unit_nav" if demo else "cumulative_nav",
        "metrics": metrics,
        "nav_series": [],
    }
    base.update(kwargs)
    return base


def _metrics(r1y: float, r3y: float, sharpe: float, maxdd: float) -> dict:
    return {
        "return_1m": 0.01,
        "return_3m": 0.02,
        "return_6m": 0.03,
        "return_1y": r1y,
        "return_3y_annualized": r3y,
        "annualized_vol": 0.2,
        "max_drawdown": maxdd,
        "sharpe": sharpe,
        "calmar": 0.2,
    }


def _overview(demo: bool = False) -> dict:
    active = [
        _fund("519736", "交银新成长混合", "主动权益", _metrics(0.20, 0.15, 0.80, -0.15), demo=demo, rating=4, fee_rate=0.012, aum=35.0),
        _fund("003096", "中欧医疗健康混合C", "主动权益", _metrics(0.10, 0.08, 0.50, -0.20), demo=demo, rating=3, fee_rate=0.012, aum=122.0, managers=["经理乙", "经理丙"]),
        _fund("110022", "易方达消费行业股票A", "主动权益", _metrics(0.05, 0.04, 0.20, -0.25), demo=demo, rating=2, fee_rate=0.015, aum=101.0, managers=["经理甲"]),
        _fund("005827", "易方达蓝筹精选混合A", "主动权益", _metrics(-0.05, -0.02, -0.10, -0.30), demo=demo, rating=1, fee_rate=0.012, aum=189.0),
    ]
    index = [
        _fund("000961", "天弘沪深300ETF联接A", "指数基金", _metrics(0.12, 0.10, 0.40, -0.18), demo=demo, rating=3, fee_rate=0.005, aum=23.0),
        _fund("110020", "易方达沪深300ETF联接A", "指数基金", _metrics(0.11, 0.09, 0.35, -0.19), demo=demo, rating=3, fee_rate=0.005, aum=158.0),
    ]
    bond = [
        _fund("000171", "易方达裕丰回报债券A", "债券", _metrics(0.05, 0.04, 0.60, -0.05), demo=demo, rating=4, fee_rate=0.008, aum=288.0),
    ]
    commodity = [
        _fund("000216", "华安黄金ETF联接A", "商品", _metrics(0.18, 0.15, 0.70, -0.30), demo=demo, rating=5, fee_rate=0.005, aum=104.0),
    ]
    funds = active + index + bond + commodity
    return {
        "funds": funds,
        "categories": ["主动权益", "指数基金", "债券", "商品"],
        "summary": {
            "count": len(funds),
            "sample_count": len(funds),
            "avg_return_1y": 0.1,
            "avg_fee_rate": 0.009,
            "avg_rating": 3.0,
        },
        "source": "demo" if demo else "eastmoney_fund",
        "source_label": "演示数据" if demo else "东方财富（基金）",
        "is_demo": demo,
        "mixed": False,
        "real_count": 0 if demo else len(funds),
        "demo_count": len(funds) if demo else 0,
        "stale_count": 0,
        "data_as_of": "2026-12-18",
        "updated_at": "2026-12-21T10:00:00+08:00",
        "disclaimer": "测试免责声明",
    }


class FakeFunds:
    def __init__(self, demo: bool = False) -> None:
        self.demo = demo

    def overview(self) -> dict:
        return _overview(self.demo)

    def find_raw_fund(self, code: str) -> dict | None:
        from tradegame_backend.catalog import get_raw_fund

        return get_raw_fund(f"fund.{code}")

    def research_series(self, code: str) -> dict:
        days = pd.bdate_range(end="2026-12-18", periods=780)
        nav = {}
        for index, day in enumerate(days):
            value = math.exp(0.0002 * index) * (1.0 + 0.01 * math.sin(index / 5.0))
            nav[day.strftime("%Y-%m-%d")] = round(value, 6)
        return {"code": code, "cumulative_nav": nav, "is_demo": self.demo, "stale": False}


class FakeProfileProvider:
    def __init__(self) -> None:
        self.calls: list[str] = []
        self.fail = False

    def fetch_etf_profile(self, code: str, year: int | None = None) -> dict:
        self.calls.append(code)
        if self.fail:
            raise RuntimeError("模拟档案失败")
        if code == "000961":
            return {
                "name": "天弘沪深300ETF联接A",
                "unit_nav": {},
                "cumulative_nav": {},
                "aum": 23.0,
                "aum_date": "2026-09-30",
                "managers": ["陈瑶"],
                "basic": {"fund_type": "指数型-股票"},
                "fees": {},
                "holdings": {
                    "kind": "jjcc",
                    "report_date": "2026-09-30",
                    "period_label": "2026年3季度股票投资明细",
                    "items": [
                        {
                            "rank": 1,
                            "code": "688825",
                            "name": "长鑫科技",
                            "weight_pct": 0.14,
                            "shares_wan": 1.0,
                            "market_value_wan": 100.0,
                        }
                    ],
                },
                "notes": [],
            }
        if code == "000171":
            return {
                "name": "易方达裕丰回报债券A",
                "unit_nav": {},
                "cumulative_nav": {},
                "aum": 288.0,
                "aum_date": "2026-09-30",
                "managers": ["张清华"],
                "basic": {"fund_type": "债券型-混合二级"},
                "fees": {},
                "holdings": {
                    "kind": "jjcc",
                    "report_date": "2026-09-30",
                    "period_label": "2026年3季度股票投资明细",
                    "items": [
                        {
                            "rank": 1,
                            "code": "300502",
                            "name": "新易盛",
                            "weight_pct": 1.67,
                            "shares_wan": 1.0,
                            "market_value_wan": 100.0,
                        }
                    ],
                },
                "notes": [],
            }
        items = [
            {
                "rank": index,
                "code": f"60051{index}",
                "name": f"重仓股{index}",
                "weight_pct": 8.0 - index * 0.2,
                "shares_wan": 100.0 + index,
                "market_value_wan": 10000.0 + index,
            }
            for index in range(1, 10)
        ]
        return {
            "name": "易方达消费行业股票A",
            "unit_nav": {},
            "cumulative_nav": {},
            "aum": 101.0,
            "aum_date": "2026-09-30",
            "managers": ["经理甲"],
            "basic": {"fund_type": "股票型"},
            "fees": {},
            "holdings": {
                "kind": "jjcc",
                "report_date": "2026-09-30",
                "period_label": "2026年3季度股票投资明细",
                "items": items,
            },
            "notes": [],
        }


class FakeTencent:
    def __init__(self) -> None:
        self.calls = 0
        self.fail = False

    def get_quotes(self, symbols: list[str]) -> dict:
        self.calls += 1
        if self.fail:
            raise RuntimeError("模拟行情失败")
        return {
            symbol: {
                "symbol": symbol,
                "price": 10.0,
                "total_market_cap": 3000e8 if symbol != "sh.600518" else 300e8,
                "pe": 35.0 if symbol != "sh.600518" else 12.0,
                "pb": 5.0 if symbol != "sh.600518" else 1.0,
            }
            for symbol in symbols
        }


def _settings(tmp_path, force_demo: bool = False) -> Settings:
    return Settings(data_dir=tmp_path / "data", docs_dir=tmp_path / "docs", force_demo=force_demo)


def test_fund_research_real_style_box_rating_and_peers(tmp_path):
    provider = FakeProfileProvider()
    tencent = FakeTencent()
    service = FundResearchService(
        _settings(tmp_path), None, FakeFunds(demo=False), provider, tencent
    )
    body = service.research("110022")
    assert body["is_demo"] is False and body["stale"] is False
    assert body["source"] == "eastmoney_fund"
    assert body["fund"]["code"] == "110022"
    assert body["fund"]["managers"] == ["经理甲"]
    assert body["fund"]["aum"] == 101.0 and body["fund"]["fee_rate"] == 0.015

    risk = body["risk_stats"]
    assert risk["is_demo"] is False and risk["trading_days"] > 500
    assert risk["sortino"] is not None and risk["positive_day_ratio"] is not None
    assert risk["max_drawdown"] <= 0

    style = body["style_box"]
    assert style["available"] is True and style["not_official"] is True
    assert style["size_key"] == "large" and style["size"] == "大盘"
    assert style["style_key"] == "growth" and style["style"] == "成长"
    assert style["metrics"]["matched_holdings"] == 9
    assert style["metrics"]["weighted_median_pe"] == 35.0
    assert style["report_date"] == "2026-09-30"
    assert len(style["holdings_preview"]) == 9
    assert "非晨星" in style["method"]

    rating = body["rating_explanation"]
    assert rating["not_official"] is True
    assert rating["sample_size"] == 8  # all 8 fake funds have a sharpe ratio
    assert rating["sample_rank"] == 7  # 110022 sharpe 0.20 ranks 7/8
    assert rating["peer_rank"] == 3 and rating["peer_total"] == 4
    assert "不是晨星官方评级" in rating["explanation"] or "不是晨星" in rating["explanation"]
    assert len(rating["missing_for_official"]) >= 3

    peers = body["peers"]
    assert peers["group"] == "主动权益" and peers["size"] == 4
    assert len(peers["rows"]) == 4
    selected_row = next(row for row in peers["rows"] if row["selected"])
    assert selected_row["code"] == "110022"
    assert selected_row["ranks"]["return_3y_annualized"] == {"rank": 3, "total": 4}
    assert selected_row["ranks"]["fee_rate"] == {"rank": 4, "total": 4}  # highest fee -> worst
    best = next(row for row in peers["rows"] if row["code"] == "519736")
    assert best["ranks"]["sharpe"] == {"rank": 1, "total": 4}
    assert all("managers" in row and "aum" in row and "fee_rate" in row for row in peers["rows"])
    assert "非" in peers["note"] or "不是晨星" in peers["note"]
    assert provider.calls == ["110022"] and tencent.calls == 1

    # Cached profile + quotes: repeated research does not refetch.
    again = service.research("110022")
    assert again["style_box"]["size_key"] == "large"
    assert provider.calls == ["110022"] and tencent.calls == 1


def test_fund_research_unavailable_style_cases_and_demo(tmp_path):
    provider = FakeProfileProvider()
    tencent = FakeTencent()
    service = FundResearchService(
        _settings(tmp_path), None, FakeFunds(demo=False), provider, tencent
    )
    # ETF feeder fund: tiny top-10 stock weight -> cannot infer style.
    index_body = service.research("000961")
    style = index_body["style_box"]
    assert style["available"] is False and style["size"] is None
    assert "前十大" in style["reason"] and "不足" in style["reason"]
    assert style["metrics"]["top10_weight_pct"] == 0.14
    assert index_body["peers"]["group"] == "指数基金" and index_body["peers"]["size"] == 2
    assert index_body["rating_explanation"]["peer_total"] == 2
    assert tencent.calls == 0  # low-weight holdings skip quote request

    # Bond fund: style box not applicable and no quote call.
    bond_body = service.research("000171")
    assert bond_body["style_box"]["available"] is False
    assert "不适用股票风格箱" in bond_body["style_box"]["reason"]
    assert bond_body["peers"]["size"] == 1
    assert "不是晨星" in bond_body["peers"]["note"]
    assert tencent.calls == 0

    # Profile failure only disables the style box; risk/peers still work.
    provider.fail = True
    failed = service.research("005827")
    assert failed["style_box"]["available"] is False
    assert "基金档案/持仓数据暂不可用" in failed["style_box"]["reason"]
    assert any("基金档案/持仓获取失败" in note for note in failed["data_notes"])
    assert failed["risk_stats"]["trading_days"] > 500

    # Force-demo never calls network providers/tencent and marks demo flags.
    demo_provider = FakeProfileProvider()
    demo_tencent = FakeTencent()
    demo_service = FundResearchService(
        _settings(tmp_path / "demo", force_demo=True),
        None,
        FakeFunds(demo=True),
        demo_provider,
        demo_tencent,
    )
    demo = demo_service.research("110022")
    assert demo["is_demo"] is True and demo["source"] == "demo"
    assert demo["risk_stats"]["is_demo"] is True
    assert demo["style_box"]["is_demo"] is True and demo["style_box"]["available"] is True
    assert demo["rating_explanation"]["not_official"] is True
    assert "演示" in demo["rating_explanation"]["explanation"]
    assert demo_provider.calls == [] and demo_tencent.calls == 0
    gold = demo_service.research("000216")
    assert gold["style_box"]["available"] is False and gold["style_box"]["is_demo"] is True
