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
    settings = Settings(
        data_dir=tmp_path / "data",
        docs_dir=docs_dir,
        force_demo=True,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_health(client):
    response = client.get("/api/health")
    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "ok"
    assert body["app"] == "Trade Game"


def test_instruments_search_and_detail(client):
    listing = client.get("/api/instruments", params={"q": "沪深300"})
    assert listing.status_code == 200
    symbols = {item["symbol"] for item in listing.json()["items"]}
    assert "sh.000300" in symbols
    assert "sh.510300" in symbols

    detail = client.get("/api/instruments/sh.600519")
    assert detail.status_code == 200
    body = detail.json()
    assert body["name"] == "贵州茅台"
    assert body["quote"]["is_demo"] is True
    assert body["quote"]["price"] > 0
    assert "_base_price" not in body

    missing = client.get("/api/instruments/sh.999999")
    assert missing.status_code == 404

    # pinyin-initial, full-pinyin and code search (offline catalog)
    for term, expected in [
        ("gzmt", "sh.600519"),
        ("GZMT", "sh.600519"),
        ("guizhoumaotai", "sh.600519"),
        ("maotai", "sh.600519"),
        ("wuliangye", "sz.000858"),
        ("zhaoshangyinhang", "sh.600036"),
        ("zsyh", "sh.600036"),
        ("wly", "sz.000858"),
        ("zhongguopingan", "sh.601318"),
        ("ningdeshidai", "sz.300750"),
        ("hushen300", "sh.000300"),
        ("zhongzheng500", "sh.000905"),
        ("kechuang50", "sh.000688"),
        ("huangjinetf", "sh.518880"),
        ("guozhaietf", "sh.511010"),
        ("yifangdaxiaofei", "fund.110022"),
        ("tianhonghushen300", "fund.000961"),
        ("600519", "sh.600519"),
        ("510300", "sh.510300"),
        ("hs300", "sh.000300"),
    ]:
        result = client.get("/api/instruments", params={"q": term})
        assert result.status_code == 200
        symbols = [item["symbol"] for item in result.json()["items"]]
        assert expected in symbols, (term, symbols)
        assert result.json()["items"][0]["symbol"] == expected, (term, symbols[:3])

    # mixed Chinese + pinyin (space separated tokens all must match)
    mixed = client.get("/api/instruments", params={"q": "茅台 gzmt"})
    assert mixed.status_code == 200
    assert mixed.json()["items"][0]["symbol"] == "sh.600519"


def test_catalog_pinyin_coverage():
    from tradegame_backend.catalog import (
        get_pinyin,
        get_pinyin_full,
        list_funds,
        list_instruments,
    )

    for item in [*list_instruments(), *list_funds()]:
        symbol = item["symbol"]
        names = (get_pinyin(symbol), get_pinyin_full(symbol))
        assert all(names), f"{symbol} missing pinyin initials/full pinyin"


def test_smartbox_parser():
    from tradegame_backend.realtime import parse_smartbox_hint

    sample = (
        'v_hint="sh~600519~\\u8d35\\u5dde\\u8305\\u53f0~gzmt~GP-A'
        "^sz~000858~\\u4e94\\u7cae\\u6db2~wly~GP-A"
        "^sh~510300~\\u6caa\\u6df1300ETF\\u534e\\u6cf0\\u67cf\\u745e~hs300etfhtbr~ETF"
        "^hk~00700~\\u817e\\u8baf\\u63a7\\u80a1~txkg~GP"
        "^hk~89988~\\u963f\\u91cc\\u5df4\\u5df4WR~albbwr~GP"
        "^hk~13011~\\u5c0f\\u7c73\\u4fe1\\u8bc1\\u4e03\\u4e8c\\u6cbdA~xmxzqega~QZ"
        "^hk~06682~\\u8303\\u5f0f\\u667a\\u80fd~fszn~GP"
        '^us~aapl.oq~\\u82f9\\u679c~pg~GP";'
    )
    items = parse_smartbox_hint(sample)
    assert [(item["symbol"], item["name"], item["type"], item["currency"]) for item in items] == [
        ("sh.600519", "贵州茅台", "stock", "CNY"),
        ("sz.000858", "五粮液", "stock", "CNY"),
        ("sh.510300", "沪深300ETF华泰柏瑞", "etf", "CNY"),
        ("hk.00700", "腾讯控股", "stock", "HKD"),
        ("hk.06682", "范式智能", "stock", "HKD"),
    ]
    hk_item = items[4]
    assert hk_item["asset_class"] == "港股"
    assert hk_item["exchange"] == "港交所"
    assert hk_item["pinyin"] == "fszn"
    assert parse_smartbox_hint('v_hint="";') == []


def test_hk_quote_and_kline_parsing():
    from tradegame_backend.realtime import TencentProvider

    class FakeResponse:
        def __init__(self, text: str = "", payload: dict | None = None) -> None:
            self.text = text
            self._payload = payload or {}
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict]] = []

        def get(self, url: str, params: dict | None = None, timeout: float = 0) -> FakeResponse:
            self.calls.append((url, dict(params or {})))
            if "qt.gtimg.cn" in url:
                fields = ["0"] * 78
                fields[0], fields[1], fields[2] = "100", "范式智能", "06682"
                fields[3], fields[4], fields[5] = "20.780", "19.950", "20.160"
                fields[30], fields[31], fields[32] = "2026/12/18 16:08:50", "0.830", "4.16"
                fields[33], fields[34], fields[37], fields[39], fields[43] = "20.960", "19.980", "106535417.400", "-398.04", "4.91"
                fields[44], fields[45], fields[46], fields[47], fields[48], fields[63] = "74.4274", "115.7524", "PHANCY", "0.00", "61.950", "GP"
                return FakeResponse(text=f'v_hk06682="{"~".join(fields)}";')
            if "hkfqkline" in url:
                param = params["param"]
                end = param.split(",")[3]
                all_rows = [
                    ["2026-12-16", "19.5", "19.6", "19.8", "19.4", "3500000.00", {}, "1.00", "6900.00"],
                    ["2026-12-17", "19.6", "19.95", "20.1", "19.5", "4000000.00", {}, "1.10", "8000.00"],
                    ["2026-12-18", "20.16", "20.78", "20.96", "19.98", "5202292.00", {}, "1.45", "10653.54"],
                ]
                # Like the real hkfqkline endpoint: ignore start, return rows <= end
                rows = [row for row in all_rows if row[0] <= end]
                return FakeResponse(payload={"code": 0, "data": {"hk06682": {"qfqday": rows}}})
            raise AssertionError(url)

    provider = TencentProvider()
    session = FakeSession()
    provider._local.session = session
    quotes = provider.get_quotes(["hk.06682"])
    quote = quotes["hk.06682"]
    assert quote["name"] == "范式智能"
    assert quote["price"] == 20.78 and quote["pct_chg"] == 4.16
    assert quote["amount"] == 106535417.4
    assert quote["currency"] == "HKD" and quote["hk_type"] == "GP"
    assert quote["limit_up"] is None and quote["pb"] is None and quote["turnover"] is None

    frame = provider.get_daily_kline(
        {"symbol": "hk.06682"}, "2026-12-15", "2026-12-18", "qfq"
    )
    assert list(frame["date"]) == ["2026-12-16", "2026-12-17", "2026-12-18"]
    assert round(frame["amount"].iloc[-1], 2) == 106535400.0
    assert round(float(frame["pct_chg"].iloc[-1]), 2) == 4.16
    # hkfqkline ignores start, so a second page was requested ending 2026-12-15
    kline_calls = [params["param"] for url, params in session.calls if "hkfqkline" in url]
    assert len(kline_calls) == 2
    assert kline_calls[0].endswith("2026-12-18,1200,qfq")
    assert kline_calls[1].split(",")[3] == "2026-12-15"


def test_tape_quote_book_and_trades_parsing():
    from tradegame_backend.realtime import TencentProvider

    class FakeResponse:
        def __init__(self, text: str) -> None:
            self.text = text
            self.encoding = "utf-8"

        def raise_for_status(self) -> None:
            return None

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[tuple[str, dict]] = []

        def get(self, url: str, params: dict | None = None, timeout: float = 0) -> FakeResponse:
            self.calls.append((url, dict(params or {})))
            if "qt.gtimg.cn" in url:
                fields = ["0"] * 88
                fields[0], fields[1], fields[2] = "1", "贵州茅台", "600519"
                fields[3], fields[4], fields[5], fields[6] = "1516.44", "1486.40", "1490.00", "33470"
                levels = ["1516.44", "1", "1516.42", "7", "1516.27", "1", "1516.01", "2", "1516.00", "4",
                          "1517.34", "7", "1518.00", "39", "1518.11", "1", "1519.00", "2", "1519.10", "3"]
                fields[9:29] = levels
                fields[30], fields[31], fields[32] = "20261218150000", "30.04", "2.02"
                fields[37], fields[47], fields[48] = "504442.50", "1635.04", "1337.76"
                return FakeResponse(text='v_sh600519="' + "~".join(fields) + '";')
            if "action=timeline" in url or params.get("action") == "timeline":
                return FakeResponse(text='v_detail_time_sh600519=[20261218,"09:25:02~09:31:00|13:00:00~15:00:30|15:05:00~15:10:00"];')
            if params.get("action") == "data":
                page = str(params.get("p"))
                if page == "2":
                    return FakeResponse(text='v_detail_data_sh600519=[0,"0/15:05:00/1516.44/0.00/5/758220/B|1/15:09:00/1516.44/0.00/2/303288/S"];')
                if page == "1":
                    return FakeResponse(text='v_detail_data_sh600519=[0,"0/13:00:00/1500.00/0.10/10/1500000/M|1/14:59:59/1515.00/-0.10/4/606000/S|2/15:00:02/1516.44/0.00/2283/346000000/B"];')
                if page == "0":
                    return FakeResponse(text='v_detail_data_sh600519=[0,"0/09:25:02/1490.00/-0.01/358/53342000/S|1/09:30:03/1490.00/0.00/339/50522167/B"];')
                return FakeResponse(text="")
            raise AssertionError((url, params))

    provider = TencentProvider()
    session = FakeSession()
    provider._local.session = session
    quote = provider.get_quotes(["sh.600519"])["sh.600519"]
    assert len(quote["bids"]) == 5 and len(quote["asks"]) == 5
    assert quote["bids"][0] == {"price": 1516.44, "volume": 1.0}
    assert quote["bids"][4] == {"price": 1516.00, "volume": 4.0}
    assert quote["asks"][0] == {"price": 1517.34, "volume": 7.0}
    assert quote["asks"][4] == {"price": 1519.10, "volume": 3.0}

    trades = provider.get_recent_trades("sh.600519", limit=5)
    assert [trade["time"] for trade in trades] == [
        "15:00:02",
        "14:59:59",
        "13:00:00",
        "09:30:03",
        "09:25:02",
    ]
    assert trades[0]["side"] == "buy" and trades[1]["side"] == "sell" and trades[2]["side"] == "neutral"
    assert trades[0]["amount"] == 346000000.0
    # after-hours ticks (15:05+) were excluded even though page 2 was read first
    assert all(trade["time"] <= "15:00:59" for trade in trades)
    data_pages = [params.get("p") for _, params in session.calls if params.get("action") == "data"]
    assert data_pages[0] == 2


def test_instrument_search_merges_remote(tmp_path, monkeypatch):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-x.md").write_text("---\ntitle: X\norder: 1\n---\n# X\n", encoding="utf-8")
    app = create_app(Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=False))
    services = app.state.services
    monkeypatch.setattr(
        services.situation.tencent,
        "search",
        lambda query: (
            [
                {
                    "symbol": "sh.600000",
                    "code": "600000",
                    "name": "浦发银行",
                    "type": "stock",
                    "exchange": "上交所",
                    "asset_class": "A股",
                    "currency": "CNY",
                    "description": "全市场检索结果",
                    "pinyin": "pfyh",
                }
            ]
            if query.lower() == "pfyh"
            else [
                {
                    "symbol": "hk.06682",
                    "code": "06682",
                    "name": "范式智能",
                    "type": "stock",
                    "exchange": "港交所",
                    "asset_class": "港股",
                    "currency": "HKD",
                    "description": "港股主板证券",
                    "pinyin": "fszn",
                }
            ]
            if query in ("范式智能", "fszn")
            else []
        ),
    )
    with TestClient(app) as client:
        response = client.get("/api/instruments", params={"q": "pfyh"})
        assert response.status_code == 200
        items = response.json()["items"]
        assert items[0]["symbol"] == "sh.600000"
        assert items[0]["name"] == "浦发银行"
        assert items[0]["pinyin"] == "pfyh"
        assert items[0]["type"] == "stock"
        assert items[0]["currency"] == "CNY"

        hk = client.get("/api/instruments", params={"q": "范式智能"})
        assert hk.status_code == 200
        hk_item = hk.json()["items"][0]
        assert hk_item["symbol"] == "hk.06682"
        assert hk_item["name"] == "范式智能"
        assert hk_item["pinyin"] == "fszn"
        assert hk_item["asset_class"] == "港股"
        assert hk_item["currency"] == "HKD"
        hk_by_pinyin = client.get("/api/instruments", params={"q": "fszn"})
        assert hk_by_pinyin.json()["items"][0]["symbol"] == "hk.06682"
    resolved = services.situation.resolve_instrument("sh.600000")
    assert resolved is not None and resolved["name"] == "浦发银行"
    hk_resolved = services.situation.resolve_instrument("hk.06682")
    assert hk_resolved is not None and hk_resolved["name"] == "范式智能"
    assert hk_resolved["currency"] == "HKD"


def test_kline_daily_weekly_and_errors(client):
    daily = client.get("/api/instruments/sh.510300/kline", params={"range": "1y", "adjust": "qfq"})
    assert daily.status_code == 200
    body = daily.json()
    assert body["is_demo"] is True
    assert body["source"] == "demo"
    assert body["adjust_label"] == "前复权"
    assert body["count"] > 200
    assert len(body["bars"]) == body["count"]
    first_bar = body["bars"][0]
    assert {"date", "open", "high", "low", "close", "volume", "amount", "pct_chg"} <= set(first_bar)
    assert first_bar["high"] >= first_bar["low"]

    weekly = client.get("/api/instruments/sh.510300/kline", params={"range": "1y", "period": "weekly"})
    assert weekly.status_code == 200
    assert 40 <= weekly.json()["count"] <= 60

    bad_adjust = client.get("/api/instruments/sh.510300/kline", params={"adjust": "bad"})
    assert bad_adjust.status_code == 400

    fund = client.get("/api/instruments/fund.110022/kline")
    assert fund.status_code == 400

    bad_range = client.get("/api/instruments/sh.510300/kline", params={"range": "nope"})
    assert bad_range.status_code == 400


def test_minute_kline_demo_and_parsing(client):
    for period in ("m1", "m5", "m15", "m30", "m60"):
        response = client.get("/api/instruments/sh.600519/kline", params={"period": period})
        assert response.status_code == 200, (period, response.text)
        body = response.json()
        assert body["period"] == period
        assert body["is_demo"] is True and body["source"] == "demo"
        assert body["adjust"] == "none" and "分钟" in body["adjust_label"]
        assert body["count"] == len(body["bars"]) and body["count"] >= 60
        first_bar = body["bars"][0]
        assert len(first_bar["date"]) == 16 and first_bar["date"][4] == "-" and ":" in first_bar["date"]
        assert first_bar["high"] >= first_bar["low"]

    # Hong Kong minute K is rejected explicitly (Tencent has no HK minute bars)
    hk_minute = client.get("/api/instruments/hk.06682/kline", params={"period": "m5"})
    assert hk_minute.status_code == 400
    assert "港股" in hk_minute.json()["detail"]
    # bad period still rejected
    assert client.get("/api/instruments/sh.600519/kline", params={"period": "m7"}).status_code == 400

    from tradegame_backend.realtime import TencentProvider

    class FakeResponse:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeSession:
        def __init__(self) -> None:
            self.urls: list[str] = []

        def get(self, url: str, params: dict | None = None, timeout: float = 0) -> FakeResponse:
            self.urls.append(url)
            if url.endswith("m5") or (params and "m5" in str(params.get("param"))):
                rows = [
                    ["202612181500", "1518.50", "1516.44", "1521.80", "1516.44", "2984.00", {}, "2.39"],
                    ["202612181455", "1520.00", "1519.84", "1522.00", "1518.00", "2491.00", {}, "1.99"],
                    ["bad-row"],
                ]
                return FakeResponse({"code": 0, "data": {"sh600519": {"m5": rows, "prec": 1486.4}}})
            if params and "hk00700" in str(params.get("param")):
                return FakeResponse({"code": 0, "data": {"hk00700": {"version": "16"}}})
            return FakeResponse({"code": 0, "data": {}})

    provider = TencentProvider()
    session = FakeSession()
    provider._local.session = session
    bars = provider.get_minute_kline("sh.600519", "m5", 320)
    assert [bar["date"] for bar in bars] == ["2026-12-18 14:55", "2026-12-18 15:00"]
    last = bars[-1]
    assert last["open"] == 1518.5 and last["close"] == 1516.44
    assert last["high"] == 1521.8 and last["low"] == 1516.44
    assert last["volume"] == 2984.0 and last["amount"] is None
    assert any("ifzq.gtimg.cn" in url and "web.ifzq" not in url for url in session.urls)
    from tradegame_backend.providers import NoDataError

    try:
        provider.get_minute_kline("hk.00700", "m5", 320)
        raise AssertionError("HK minute K should be rejected")
    except NoDataError as exc:
        assert "港股" in str(exc)
    try:
        provider.get_minute_kline("sh.600519", "m7", 320)
        raise AssertionError("bad period should be rejected")
    except NoDataError:
        pass


def test_market_overview(client):
    response = client.get("/api/market/overview")
    assert response.status_code == 200
    body = response.json()
    assert len(body["indices"]) == 8
    assert body["is_demo"] is True
    assert body["breadth"]["is_demo"] is True
    assert body["breadth"]["up"] + body["breadth"]["down"] + body["breadth"]["flat"] == body["breadth"]["total"]
    assert body["indices"][0]["price"] > 0


def test_funds_overview(client):
    response = client.get("/api/funds/overview")
    assert response.status_code == 200
    body = response.json()
    assert body["is_demo"] is True
    assert body["summary"]["count"] == len(body["funds"]) == 10
    assert "主动权益" in body["categories"]
    fund = body["funds"][0]
    assert fund["rating"] in {3, 4, 5}
    assert len(fund["nav_series"]) >= 30
    assert fund["metrics"]["max_drawdown"] <= 0


def test_funds_search_and_my_endpoints(client):
    search = client.get("/api/funds/search", params={"q": "易方达"})
    assert search.status_code == 200
    body = search.json()
    assert body["is_demo"] is True and body["remote_available"] is False
    assert "演示模式" in body["note"]
    codes = [item["code"] for item in body["items"]]
    assert "110022" in codes
    item = next(entry for entry in body["items"] if entry["code"] == "110022")
    assert item["is_catalog"] is True and item["source"] == "catalog"
    assert client.get("/api/funds/search", params={"q": ""}).json()["items"] == []

    sample = client.post("/api/funds/my", json={"code": "110022"})
    assert sample.status_code == 200
    assert sample.json()["added"] is False and sample.json()["is_demo"] is True
    assert client.post("/api/funds/my", json={"code": "abc"}).status_code == 400
    unknown = client.post("/api/funds/my", json={"code": "999999"})
    assert unknown.status_code == 400
    assert "演示模式" in unknown.json()["detail"]

    assert client.delete("/api/funds/my/110022").status_code == 404
    assert client.delete("/api/funds/my/999999").status_code == 404
    overview = client.get("/api/funds/overview").json()
    assert overview["my_fund_codes"] == []


def test_fund_research_endpoint(client):
    response = client.get("/api/funds/110022/research")
    assert response.status_code == 200
    body = response.json()
    assert body["code"] == "110022" and body["is_demo"] is True
    assert body["source"] == "demo"
    assert body["fund"]["is_demo"] is True and isinstance(body["fund"]["managers"], list)
    assert body["risk_stats"]["is_demo"] is True
    assert body["risk_stats"]["return_3y_annualized"] is not None
    assert body["rating_explanation"]["not_official"] is True
    assert "演示" in body["rating_explanation"]["explanation"]
    assert body["manager_profiles"]["is_demo"] is True
    assert body["manager_profiles"]["items"][0]["name"] == "演示经理"
    assert body["manager_history"]["is_demo"] is True
    assert body["manager_history"]["items"][0]["is_current"] is True
    assert body["scale_history"]["is_demo"] is True
    assert len(body["scale_history"]["items"]) == 5
    assert body["style_box"]["is_demo"] is True
    assert body["style_box"]["available"] is True
    assert body["style_box"]["size_key"] in {"large", "mid", "small"}
    assert body["style_box"]["style_key"] in {"value", "blend", "growth"}
    assert body["peers"]["group"] == "主动权益" and body["peers"]["size"] == 4
    assert any(row["selected"] for row in body["peers"]["rows"])
    assert len(body["caveats"]) >= 4

    gold = client.get("/api/funds/000216/research")
    assert gold.status_code == 200
    gold_body = gold.json()
    assert gold_body["style_box"]["available"] is False
    assert "不适用" in gold_body["style_box"]["reason"]

    missing = client.get("/api/funds/999999/research")
    assert missing.status_code == 404


def test_fund_compare_endpoint(client):
    response = client.post("/api/funds/compare", json={"codes": ["110022", "519736"]})
    assert response.status_code == 200
    body = response.json()
    assert body["codes"] == ["110022", "519736"]
    assert len(body["items"]) == 2
    assert body["is_demo"] is True
    for item in body["items"]:
        assert item["is_demo"] is True
        assert item["fund"]["is_demo"] is True
        assert item["risk_stats"]["is_demo"] is True
        assert item["style_box"]["is_demo"] is True
        assert item["manager_profiles"]["is_demo"] is True
        assert "peers" not in item
    assert len(body["caveats"]) == 4

    assert client.post("/api/funds/compare", json={"codes": ["110022"]}).status_code == 400
    assert (
        client.post("/api/funds/compare", json={"codes": ["110022", "110022"]}).status_code
        == 400
    )
    too_many = client.post(
        "/api/funds/compare",
        json={"codes": ["110022", "519736", "003096", "005827", "000961"]},
    )
    assert too_many.status_code == 400
    unknown = client.post("/api/funds/compare", json={"codes": ["110022", "999999"]})
    assert unknown.status_code == 404


def test_etf_profile_endpoint(client):
    response = client.get("/api/instruments/sh.510300/etf")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "sh.510300" and body["is_demo"] is True
    assert body["source"] == "demo" and body["source_label"] == "演示数据"
    assert body["profile"]["fund_type"].startswith("演示")
    assert body["premium"]["basis"] == "iopv" and body["premium"]["iopv"] > 0
    assert body["premium"]["premium_rate"] is not None
    assert body["tracking"]["available"] is True
    assert [window["key"] for window in body["tracking"]["windows"]] == ["1y", "3y"]
    assert len(body["holdings"]["items"]) == 10
    assert body["fees"]["source"] == "demo" and len(body["caveats"]) >= 4

    bond = client.get("/api/instruments/sh.511010/etf").json()
    assert bond["tracking"]["available"] is False and "债券" in bond["tracking"]["reason"]
    assert bond["holdings"]["kind"] == "bond"
    gold = client.get("/api/instruments/sh.518880/etf").json()
    assert gold["holdings"]["items"] == [] and gold["holdings"]["note"]

    stock = client.get("/api/instruments/sh.600519/etf")
    assert stock.status_code == 400
    fund = client.get("/api/instruments/fund.110022/etf")
    assert fund.status_code == 400
    missing = client.get("/api/instruments/sh.999999/etf")
    assert missing.status_code == 404


def test_lab_compare(client):
    response = client.post(
        "/api/lab/compare",
        json={"symbols": ["sh.510300", "sh.511010", "sh.518880"], "range": "3y"},
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_demo"] is True
    assert body["trading_days"] > 500
    assert len(body["dates"]) == body["trading_days"]
    assert set(body["series"]) == {"sh.510300", "sh.511010", "sh.518880"}
    assert body["series"]["sh.510300"][0] == 1.0
    assert len(body["metrics"]) == 3
    for metric in body["metrics"]:
        assert metric["max_drawdown"] <= 0
        assert metric["annualized_vol"] >= 0
    matrix = body["correlation"]["matrix"]
    assert len(matrix) == 3 and len(matrix[0]) == 3
    assert abs(matrix[0][0] - 1.0) < 1e-6
    assert abs(matrix[0][1] - matrix[1][0]) < 1e-6

    too_many = client.post(
        "/api/lab/compare",
        json={"symbols": ["sh.510300"] * 1 + ["sh.510500", "sz.159915", "sh.588000", "sh.512100", "sh.510880", "sh.518880"]},
    )
    assert too_many.status_code == 422

    empty = client.post("/api/lab/compare", json={"symbols": []})
    assert empty.status_code == 422


def test_lab_attribution_helpers():
    import numpy as np
    import pandas as pd
    from tradegame_backend.services import _capm_stats, _drawdown_episodes

    x = [0.010, -0.008, 0.015, -0.012, 0.006, 0.009, -0.004, 0.011, -0.002, 0.007, -0.006, 0.004, -0.009, 0.005]
    e = [0.001, -0.0005, 0.0008, -0.0012, 0.0003, 0.0009, -0.0006, 0.0002, -0.0004, 0.0005, 0.0001, -0.0002, 0.0004, -0.0001]
    y = [0.0004 + 1.25 * a + b for a, b in zip(x, e)]
    stats = _capm_stats(pd.Series(y), pd.Series(x), 0.0)
    beta_fit, alpha_fit = np.polyfit(x, y, 1)
    assert stats["beta"] == round(float(beta_fit), 4)
    assert stats["alpha_daily"] == round(float(alpha_fit), 6)
    assert stats["alpha_annual"] == round(float(alpha_fit) * 252.0, 4)
    r2 = float(np.corrcoef(x, y)[0, 1]) ** 2
    assert abs(stats["r_squared"] - round(r2, 4)) < 1e-4
    assert abs(stats["correlation"] - round(float(np.corrcoef(x, y)[0, 1]), 4)) < 1e-4
    active = np.array(y) - np.array(x)
    te = float(np.std(active, ddof=1) * np.sqrt(252.0))
    assert abs(stats["tracking_error"] - round(te, 4)) < 1e-4
    assert stats["active_return_annual"] == round(float(np.mean(active) * 252.0), 4)
    assert abs(stats["information_ratio"] - round(float(np.mean(active) * 252.0) / te, 3)) < 1e-3
    up = np.array(x) > 0
    down = np.array(x) < 0
    assert stats["up_capture"] == round(float(np.mean(np.array(y)[up]) / np.mean(np.array(x)[up])), 4)
    assert stats["down_capture"] == round(float(np.mean(np.array(y)[down]) / np.mean(np.array(x)[down])), 4)
    assert isinstance(stats["alpha_significant"], bool) and stats["beta_t"] is not None

    dates = [f"2026-01-0{i}" for i in range(1, 8)]
    values = np.array([100.0, 120.0, 90.0, 100.0, 125.0, 110.0, 115.0])
    episodes = _drawdown_episodes(dates, values, top_n=2)
    assert len(episodes) == 2
    first = episodes[0]
    assert first["peak_date"] == "2026-01-02" and first["trough_date"] == "2026-01-03"
    assert first["recovery_date"] == "2026-01-05"
    assert first["drawdown"] == -0.25 and first["decline_pct"] == 25.0
    assert first["peak_to_trough_days"] == 1 and first["trough_to_recovery_days"] == 2
    assert first["total_days"] == 3 and first["recovered"] is True
    second = episodes[1]
    assert second["peak_date"] == "2026-01-05" and second["trough_date"] == "2026-01-06"
    assert second["recovery_date"] is None and second["recovered"] is False
    assert second["drawdown"] == -0.12 and second["trough_to_recovery_days"] is None


def test_lab_attribution_demo(client):
    payload = {
        "symbols": ["sh.600519", "sh.510300"],
        "benchmark": "sh.000300",
        "range": "1y",
        "risk_free_rate": 0.02,
        "rolling_window": 60,
    }
    response = client.post("/api/lab/attribution", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["is_demo"] is True and body["model"] == "CAPM-OLS" and body["price_adjust"] == "qfq"
    days = body["trading_days"]
    assert days > 200 and len(body["dates"]) == days
    assert body["benchmark"]["symbol"] == "sh.000300" and body["benchmark"]["name"]
    assert body["benchmark"]["annualized_vol"] >= 0
    assert len(body["benchmark_series"]) == days and body["benchmark_series"][0] == 1.0
    assert len(body["metrics"]) == 2
    by_symbol = {item["symbol"]: item for item in body["metrics"]}
    first = by_symbol["sh.600519"]
    for key in (
        "beta", "alpha_daily", "alpha_annual", "alpha_t", "alpha_p_approx",
        "alpha_significant", "beta_t", "r_squared", "correlation",
        "residual_vol_annual", "tracking_error", "information_ratio",
        "active_return_annual", "up_capture", "down_capture", "sortino",
        "sharpe", "annualized_vol", "max_drawdown", "annualized_return",
    ):
        assert key in first, key
    assert first["r_squared"] is not None and 0.0 <= first["r_squared"] <= 1.0
    assert first["tracking_error"] is not None and first["tracking_error"] >= 0
    assert abs(first["alpha_annual"] - first["alpha_daily"] * 252.0) < 0.0002
    assert isinstance(first["alpha_significant"], bool)
    assert first["sortino"] is not None and first["annualized_vol"] >= 0
    assert first["source_label"]
    assert by_symbol["sh.510300"]["beta"] is not None

    rolling = body["rolling"]
    assert rolling["window"] == 60 and rolling["available"] is True
    assert len(rolling["dates"]) == days - 60
    for key in ("beta", "alpha_annual", "volatility", "sharpe", "correlation"):
        assert len(rolling[key]["sh.600519"]) == days - 60
        assert rolling[key]["sh.600519"][0] is not None
        assert len(rolling[key]["sh.510300"]) == days - 60

    episodes = body["drawdown_episodes"]
    assert 1 <= len(episodes["sh.600519"]) <= 3
    assert 1 <= len(episodes["__benchmark__"]) <= 3
    for ep in episodes["sh.600519"]:
        assert ep["drawdown"] <= 0 and ep["decline_pct"] >= 0
        assert ep["peak_date"] <= ep["trough_date"]
        if ep["recovered"]:
            assert ep["recovery_date"] is not None and ep["recovery_date"] >= ep["trough_date"]

    annual = body["annual_returns"]
    assert len(annual["years"]) >= 1 and len(annual["benchmark"]) == len(annual["years"])
    rows = annual["by_symbol"]["sh.600519"]
    assert len(rows) == len(annual["years"])
    assert all({"year", "return", "benchmark_return", "excess_return"} <= set(row) for row in rows)
    monthly = body["monthly_returns"]
    assert len(monthly["months"]) >= 6
    assert len(monthly["by_symbol"]["sh.600519"]) == len(monthly["months"])
    assert len(monthly["benchmark"]) == len(monthly["months"])
    assert any("CAPM" in note for note in body["notes"])
    assert any("不构成投资建议" in note for note in body["notes"])

    # Rolling window longer than the sample: endpoint still succeeds, flags unavailable.
    short = client.post(
        "/api/lab/attribution",
        json={"symbols": ["sh.600519"], "benchmark": "sh.000300", "range": "6m", "rolling_window": 250},
    )
    assert short.status_code == 200
    short_body = short.json()
    assert short_body["rolling"]["available"] is False and short_body["rolling"]["dates"] == []
    assert any("滚动窗口" in note for note in short_body["notes"])

    # Validation
    assert client.post("/api/lab/attribution", json={"symbols": []}).status_code == 422
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["hk.06682"], "benchmark": "sh.000300"}
    ).status_code == 400
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["sh.600519"], "benchmark": "hk.00700"}
    ).status_code == 400
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["sh.600519"], "risk_free_rate": 0.5}
    ).status_code == 400
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["sh.600519"], "rolling_window": 10}
    ).status_code == 422
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["sh.600519"], "rolling_window": 251}
    ).status_code == 422
    assert client.post(
        "/api/lab/attribution", json={"symbols": ["sh.600519"], "benchmark": "sh.999999"}
    ).status_code in (400, 404)


def _synthetic_market(periods: int = 15, hold: int = 10, stocks: int = 20):
    """Synthetic matrices with known per-period returns increasing in stock index."""
    import numpy as np
    import pandas as pd

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-02", periods=22 + periods * hold + 5)]
    symbols = [f"sh.60{i:04d}" for i in range(stocks)]
    n_dates = len(dates)
    open_matrix = np.full((n_dates, stocks), np.nan)
    base = np.full(stocks, 10.0)
    returns = np.array([0.002 * j for j in range(stocks)])
    # start_idx = max(lookback, 20) + 1 = 21 for a factor with lookback <= 20.
    signal_indices = list(range(21, n_dates - 1, hold))
    entry_indices = [i + 1 for i in signal_indices]
    exit_indices = [min(e + hold, n_dates - 1) for e in entry_indices]
    price = base.copy()
    for entry, exit_ in zip(entry_indices, exit_indices):
        if exit_ == entry:
            continue
        open_matrix[entry] = price
        price = price * (1.0 + returns)
        open_matrix[exit_] = price
    # fill forward open for readability
    for row in range(1, n_dates):
        missing = np.isnan(open_matrix[row])
        open_matrix[row, missing] = open_matrix[row - 1, missing]
    open_matrix[0] = base
    open_df = pd.DataFrame(open_matrix, index=dates, columns=symbols)
    close_df = open_df.copy()
    tradable = pd.DataFrame(True, index=dates, columns=symbols)
    false_frame = pd.DataFrame(False, index=dates, columns=symbols)
    matrices = {
        "dates": dates,
        "symbols": symbols,
        "close": close_df,
        "open_raw": open_df,
        "tradable": tradable,
        "limit_up": false_frame,
        "limit_down": false_frame.copy(),
    }
    return matrices, dates, symbols, entry_indices, exit_indices, returns


def test_factor_engine_signal_and_noise():
    import numpy as np
    import pandas as pd
    from tradegame_backend.research.factors import analyse_factor_values

    matrices, dates, symbols, entry_indices, exit_indices, returns = _synthetic_market()
    meta = {
        "dataset_id": "synthetic",
        "universe": "synthetic",
        "is_demo": True,
        "membership": {dates[0]: symbols},
        "caveats": ["合成测试数据"],
    }
    factor_def = {"id": "test_signal", "name": "测试信号", "lookback": 5, "caveats": []}
    # Perfect signal: factor value equals the known forward return of each stock.
    signal_frame = pd.DataFrame(
        np.tile(returns, (len(dates), 1)), index=dates, columns=symbols
    )
    result = analyse_factor_values(
        signal_frame, matrices, meta, factor_def, rebalance_days=10, groups=5, cost_bps=10.0
    )
    n_expected = len(entry_indices)
    assert n_expected == 16
    assert result["n_periods"] == n_expected
    assert result["ic"]["mean"] == 1.0 and result["ic"]["n_periods"] == n_expected
    assert result["ic"]["icir"] is None  # zero dispersion of a perfect signal
    assert result["ic"]["positive_ratio"] == 1.0
    assert len(result["groups"]["list"]) == 5
    assert len(result["groups"]["dates"]) == result["n_periods"] + 1
    for group in result["groups"]["list"]:
        assert len(group["series"]) == result["n_periods"] + 1
        assert group["series"][0] == 1.0
    annualized = [g["metrics"]["annualized_return"] for g in result["groups"]["list"]]
    assert annualized == sorted(annualized), annualized
    long_short = result["long_short"]
    expected_gross = float(np.mean(returns[-4:]) - np.mean(returns[:4]))
    assert abs(result["periods"][0]["long_short_gross"] - round(expected_gross, 4)) < 1e-4
    assert long_short["metrics_gross"]["annualized_return"] > 0
    assert long_short["metrics_net"]["annualized_return"] < long_short["metrics_gross"]["annualized_return"]
    assert result["turnover"]["periods"][0]["top_turnover"] == 1.0
    assert all(p["top_turnover"] == 0.0 for p in result["turnover"]["periods"][1:])
    assert result["by_year"] and result["by_year"][0]["ic_mean"] == 1.0
    assert any("不构成投资建议" in item for item in result["caveats"])
    first_period = result["periods"][0]
    assert first_period["entry_date"] == dates[22] and first_period["exit_date"] == dates[32]
    assert first_period["n"] == len(symbols)
    assert result["is_demo"] is True

    # Pure noise factor: IC centered near zero, groups not monotonic in a stable way.
    rng = np.random.default_rng(42)
    noise = pd.DataFrame(
        rng.normal(size=(len(dates), len(symbols))), index=dates, columns=symbols
    )
    noise_result = analyse_factor_values(
        noise, matrices, meta, factor_def, rebalance_days=10, groups=5, cost_bps=10.0
    )
    assert noise_result["n_periods"] == n_expected
    assert noise_result["ic"]["mean"] is not None
    assert abs(noise_result["ic"]["mean"]) < 0.25, noise_result["ic"]["mean"]
    assert noise_result["ic"]["std"] is not None and noise_result["ic"]["std"] > 0.1

    # Limit-up / untradable entry day removes stocks from that period, never crashes.
    limited = {**matrices, "tradable": matrices["tradable"].copy()}
    limited["tradable"].iloc[entry_indices[0], :] = False
    skipped = analyse_factor_values(
        signal_frame, limited, meta, factor_def, rebalance_days=10, groups=5, cost_bps=0.0
    )
    assert skipped["n_periods"] == n_expected - 1
    assert skipped["periods"][0]["signal_date"] == dates[31]

    # Cost-free long-short equals gross.
    free = analyse_factor_values(
        signal_frame, matrices, meta, factor_def, rebalance_days=10, groups=5, cost_bps=0.0
    )
    assert free["long_short"]["net"] == free["long_short"]["gross"]


def test_factor_formulas_no_lookahead():
    import numpy as np
    import pandas as pd
    from tradegame_backend.research.factors import FACTOR_DEFS, compute_factor_frame, prepare_matrices

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-02", periods=90)]
    rows = []
    rng = np.random.default_rng(7)
    for idx, day in enumerate(dates):
        price = float(10.0 * np.exp(0.001 * idx))
        rows.append(
            {
                "date": day,
                "symbol": "sh.600519",
                "open": price,
                "high": price * 1.01,
                "low": price * 0.99,
                "close": price,
                "volume": 100000.0,
                "amount": 1.0e6,
                "turn": 2.0 + idx * 0.01,
                "pct_chg": 0.1,
                "trade_status": 1,
                "is_st": 0,
                "limit_up": False,
                "limit_down": False,
            }
        )
    panel = pd.DataFrame(rows)
    matrices = prepare_matrices(panel)
    for definition in FACTOR_DEFS:
        if definition.get("requires_financials"):
            continue
        frame = compute_factor_frame(definition["id"], matrices)
        assert list(frame.columns) == ["sh.600519"]
        assert np.isfinite(frame.iloc[-1, 0]), definition["id"]

    close = matrices["close"]["sh.600519"]
    mom = compute_factor_frame("mom_60_5", matrices)["sh.600519"]
    assert abs(mom.iloc[80] - (close.iloc[75] / close.iloc[15] - 1.0)) < 1e-12
    rev20 = compute_factor_frame("rev_20", matrices)["sh.600519"]
    assert abs(rev20.iloc[80] - (-(close.iloc[80] / close.iloc[60] - 1.0))) < 1e-12

    # Changing prices strictly after index 80 must not change factor values at 80.
    panel_future = panel.copy()
    mask = panel_future["date"] > dates[80]
    panel_future.loc[mask, ["open", "high", "low", "close"]] *= 5.0
    matrices_future = prepare_matrices(panel_future)
    for factor_id in ("mom_60_5", "rev_20", "rev_5", "vol_20", "turn_20", "amt_20"):
        before = compute_factor_frame(factor_id, matrices)[0].iloc[80] if False else compute_factor_frame(factor_id, matrices).iloc[80, 0]
        after = compute_factor_frame(factor_id, matrices_future).iloc[80, 0]
        assert abs(before - after) < 1e-12, factor_id


def _make_validation_periods(dates, step, ics, ls_scale=1.0):
    from tradegame_backend.research.factors import _period_metrics

    start = 31
    indices = list(range(start, len(dates) - 2, step))
    periods = []
    for order, idx in enumerate(indices):
        ic = ics[order % len(ics)]
        entry_idx = idx + 1
        exit_idx = min(entry_idx + step, len(dates) - 1)
        long_short = 0.004 * ls_scale if ic > 0 else -0.003 * ls_scale
        top_gross = 0.006 * ls_scale if ic > 0 else -0.004 * ls_scale
        top_net = top_gross * 0.95
        bottom_gross = top_gross - long_short
        bottom_net = bottom_gross * 0.97
        periods.append(
            {
                "signal_date": dates[idx],
                "entry_date": dates[entry_idx],
                "exit_date": dates[exit_idx],
                "n": 30,
                "rank_ic": ic,
                "top_return_gross": round(top_gross, 4),
                "top_return_net": round(top_net, 4),
                "bottom_return_gross": round(bottom_gross, 4),
                "bottom_return_net": round(bottom_net, 4),
                "long_short_gross": round(long_short, 4),
                "long_short_net": round(long_short * 0.9, 4),
                "top_turnover": 0.5,
                "long_short_turnover": 0.5,
            }
        )
    return periods


def test_build_validation_holdout_and_walk_forward():
    import numpy as np
    import pandas as pd
    from tradegame_backend.research.factors import build_validation

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2024-01-02", periods=220)]
    rng = np.random.default_rng(11)
    # 5-day trial: mostly negative IC; 10-day trial: highest positive IC; 20-day: weaker; 60-day: sparse.
    ic5 = [-0.08 + float(v) for v in rng.normal(0, 0.03, 8)]
    ic10 = [0.10 + float(v) for v in rng.normal(0, 0.04, 8)]
    ic20 = [0.04 + float(v) for v in rng.normal(0, 0.05, 8)]
    ic60 = [0.06, 0.02, 0.04]
    trials = {
        5: _make_validation_periods(dates, 5, ic5, ls_scale=0.5),
        10: _make_validation_periods(dates, 10, ic10, ls_scale=1.0),
        20: _make_validation_periods(dates, 20, ic20, ls_scale=0.7),
        60: _make_validation_periods(dates, 60, ic60, ls_scale=0.8),
    }
    result = build_validation(trials, dates, 20, risk_free_rate=0.02, oos_fraction=0.4, folds=3)
    assert result["enabled"] is True
    assert result["grid"] == [5, 10, 20, 60]
    holdout = result["holdout"]
    assert holdout["available"] is True
    assert holdout["trial_count"] == 4
    assert holdout["best_rebalance_days"] == 10
    assert len(holdout["trials"]) == 4
    assert {row["rebalance_days"] for row in holdout["trials"]} == {5, 10, 20, 60}
    for row in holdout["trials"]:
        assert row["status"] in {"ok", "skipped"} and "reason" in row
    best = next(row for row in holdout["trials"] if row["rebalance_days"] == 10)
    assert best["is_summary"]["periods"] >= 2 and best["oos_summary"]["periods"] >= 2
    assert best["score"] and best["score"] > 0
    assert holdout["is_summary"]["ic_mean"] > 0 and holdout["oos_summary"]["ic_mean"] > 0
    assert holdout["oos_summary"]["ls_net_annualized"] > 0
    assert any("尝试了 4 组" in item for item in holdout["warnings"])

    wf = result["walk_forward"]
    assert wf["available"] is True and wf["folds"] == 3
    assert wf["total_attempts"] == 12
    assert len(wf["fold_details"]) == 3
    for fold in wf["fold_details"]:
        assert fold["chosen_rebalance_days"] == 10
        assert fold["train_summary"]["periods"] >= 2
        assert fold["oos_summary"]["periods"] >= 1
        assert fold["train_score"] > 0
    assert wf["oos_aggregate"]["periods"] >= 3
    assert wf["oos_aggregate"]["ic_mean"] > 0
    assert wf["oos_aggregate"]["average_rebalance_days"] == 10.0
    assert any("滚动前推" in item for item in wf["warnings"])

    # Flipping the second half to negative IC must trigger overfit / instability warnings.
    bad_trials = {}
    for rebalance, base_ics in ((5, ic5), (10, ic10), (20, ic20), (60, ic60)):
        periods = _make_validation_periods(dates, rebalance, base_ics, ls_scale=0.8)
        flipped = []
        for period in periods:
            if period["signal_date"] >= dates[150]:
                flipped.append(
                    {
                        **period,
                        "rank_ic": -0.12 if period["rank_ic"] is not None else None,
                        "long_short_gross": -0.008,
                        "long_short_net": -0.0085,
                    }
                )
            else:
                flipped.append(period)
        bad_trials[rebalance] = flipped
    bad = build_validation(bad_trials, dates, 20, risk_free_rate=0.02, oos_fraction=0.4, folds=3)
    assert any("样本外" in item for item in bad["holdout"]["warnings"])
    assert any("转负" in item or "差异较大" in item for item in bad["warnings"])


def test_experiment_archive_demo(client):
    import json as _json
    from pathlib import Path

    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"

    saved = client.post(
        "/api/lab/experiments/factor",
        json={
            "universe": "demo",
            "factor": "mom_60_5",
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "title": "测试因子档案",
            "note": "记录假设：动量是否在样本外延续",
        },
    )
    assert saved.status_code == 200, saved.text
    meta = saved.json()
    exp_id = meta["id"]
    assert exp_id.startswith("exp-") and meta["kind"] == "factor"
    assert meta["title"] == "测试因子档案" and meta["markdown_available"] is True
    assert meta["summary"]["factor_id"] == "mom_60_5" and meta["summary"]["is_demo"] is True
    assert "holdout_best_rebalance_days" in meta["summary"]

    exp_dir = Path(client.app.state.services.settings.data_dir) / "experiments"
    json_path = exp_dir / f"{exp_id}.json"
    md_path = exp_dir / f"{exp_id}.md"
    assert json_path.exists() and md_path.exists()
    stored = _json.loads(json_path.read_text(encoding="utf-8"))
    assert stored["kind"] == "factor" and stored["request"]["factor"] == "mom_60_5"
    assert stored["note"] == "记录假设：动量是否在样本外延续"
    assert stored["result"]["validation"]["grid"] == [5, 10, 20, 60]
    assert stored["data_version"].startswith("demo:")

    listing = client.get("/api/lab/experiments")
    assert listing.status_code == 200
    body = listing.json()
    assert body["total"] == 1 and len(body["items"]) == 1
    item = body["items"][0]
    assert item["id"] == exp_id and item["kind"] == "factor" and item["title"] == "测试因子档案"
    assert item["summary"]["ic_mean"] is not None and "result" not in item
    assert client.get("/api/lab/experiments", params={"kind": "attribution"}).json()["total"] == 0
    assert client.get("/api/lab/experiments", params={"kind": "bad"}).status_code == 400

    detail = client.get(f"/api/lab/experiments/{exp_id}")
    assert detail.status_code == 200
    record = detail.json()
    assert record["id"] == exp_id and "markdown" in record
    assert record["result"]["factor"]["id"] == "mom_60_5"
    assert record["result"]["validation"]["holdout"]["trial_count"] == 4
    assert "# 测试因子档案" in record["markdown"]
    assert "RankIC" in record["markdown"] and "不构成投资建议" in record["markdown"]
    assert "样本外与参数台账" in record["markdown"]

    md = client.get(f"/api/lab/experiments/{exp_id}/markdown")
    assert md.status_code == 200
    assert md.json()["filename"] == f"{exp_id}.md"
    assert "复现" in md.json()["markdown"]

    attribution = client.post(
        "/api/lab/experiments/attribution",
        json={
            "symbols": ["sh.600519"],
            "benchmark": "sh.000300",
            "range": "1y",
            "rolling_window": 60,
            "title": "茅台归因档案",
        },
    )
    assert attribution.status_code == 200, attribution.text
    attr_id = attribution.json()["id"]
    assert attribution.json()["kind"] == "attribution"
    assert attribution.json()["summary"]["metrics"][0]["symbol"] == "sh.600519"
    assert attribution.json()["summary"]["metrics"][0]["beta"] is not None
    assert client.get("/api/lab/experiments").json()["total"] == 2
    assert client.get("/api/lab/experiments", params={"kind": "attribution"}).json()["total"] == 1
    attr_detail = client.get(f"/api/lab/experiments/{attr_id}").json()
    assert "# 茅台归因档案" in attr_detail["markdown"]
    assert "CAPM 归因结果" in attr_detail["markdown"] and "Beta" in attr_detail["markdown"]

    deleted = client.delete(f"/api/lab/experiments/{exp_id}")
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert not json_path.exists() and not md_path.exists()
    assert client.get(f"/api/lab/experiments/{exp_id}").status_code == 404
    assert client.delete(f"/api/lab/experiments/{exp_id}").status_code == 404
    assert client.get("/api/lab/experiments/bad-id").status_code == 404
    assert client.get(f"/api/lab/experiments/{attr_id}").status_code == 200


def test_composite_factor_helpers():
    import numpy as np
    import pandas as pd
    from tradegame_backend.research.factors import combine_factor_frames, normalize_factor_frame

    frame_a = pd.DataFrame(
        [[1.0, 2.0, 3.0], [3.0, 2.0, 1.0]], index=["d1", "d2"], columns=["s1", "s2", "s3"]
    )
    z_a = normalize_factor_frame(frame_a)
    expected = float(np.sqrt(1.5))
    assert abs(z_a.loc["d1", "s1"] + expected) < 1e-6
    assert abs(z_a.loc["d1", "s2"]) < 1e-9
    assert abs(z_a.loc["d1", "s3"] - expected) < 1e-6
    assert abs(z_a.loc["d1"].mean()) < 1e-9
    assert abs(z_a.loc["d1"].std(ddof=0) - 1.0) < 1e-9

    same = combine_factor_frames([frame_a, frame_a], [0.5, 0.5], 2)
    assert np.allclose(same.to_numpy(), z_a.to_numpy())
    # Equal weights on an opposite factor cancel out.
    opposite = frame_a.iloc[:, ::-1].set_axis(["s1", "s2", "s3"], axis=1)
    cancel = combine_factor_frames([frame_a, opposite], [0.5, 0.5], 2)
    assert np.allclose(cancel.to_numpy(), 0.0, atol=1e-9)
    # Missing handling: minimum valid factor count and weight renormalization.
    missing = frame_a.copy()
    missing.loc["d1", "s1"] = np.nan
    one_valid = combine_factor_frames([missing, missing], [0.5, 0.5], 2)
    assert np.isnan(one_valid.loc["d1", "s1"])
    # With one NaN the remaining two stocks rank 0.5 / 1.0 -> standardized -1 / +1.
    assert abs(one_valid.loc["d1", "s2"] + 1.0) < 1e-9
    assert abs(one_valid.loc["d1", "s3"] - 1.0) < 1e-9
    strict = combine_factor_frames([missing, opposite], [0.5, 0.5], 2)
    # d1/s1: A missing, only B valid -> fewer than 2 valid factors -> NaN.
    assert np.isnan(strict.loc["d1", "s1"])
    # With min_periods=1 and only B weighted, the B-only cell is valid.
    relaxed = combine_factor_frames([missing, opposite], [0.0, 1.0], 1)
    assert np.isfinite(relaxed.loc["d1", "s1"])
    assert not np.isnan(relaxed.loc["d1", "s2"])


def test_factor_neutralization_unit():
    import numpy as np
    import pandas as pd
    import pytest as _pytest
    from tradegame_backend.errors import ServiceError
    from tradegame_backend.research.factors import (
        NEUTRALIZE_MIN_STOCKS,
        build_size_exposure,
        decorate_factor_for_neutralization,
        neutralize_factor_frame,
        normalize_neutralize_dims,
    )

    rng = np.random.default_rng(7)
    n_dates, n_syms = 6, 24
    dates = [f"2026-01-{i + 1:02d}" for i in range(n_dates)]
    symbols = [f"s{i:02d}" for i in range(n_syms)]
    size = pd.DataFrame(
        np.array(
            [np.linspace(1.0, 5.0, n_syms) + rng.normal(0, 0.2, n_syms) for _ in range(n_dates)]
        ),
        index=dates,
        columns=symbols,
    )
    frame = pd.DataFrame(0.8 * size.to_numpy() + rng.normal(0, 0.6, (n_dates, n_syms)), index=dates, columns=symbols)

    # Empty dims is a pass-through copy.
    plain = neutralize_factor_frame(frame, [])
    pd.testing.assert_frame_equal(plain, frame)

    # Size neutralization: each date mean 0, population std 1, residual orthogonal to size.
    neutral = neutralize_factor_frame(frame, ["size"], size_exposure=size)
    for date in dates:
        row = neutral.loc[date].to_numpy()
        assert np.isfinite(row).all()
        assert abs(row.mean()) < 1e-9
        assert abs(row.std(ddof=0) - 1.0) < 1e-9
        assert abs(float(np.corrcoef(row, size.loc[date].to_numpy())[0, 1])) < 1e-8
        assert float(np.corrcoef(frame.loc[date].to_numpy(), size.loc[date].to_numpy())[0, 1]) > 0.7

    # Industry neutralization: total mean 0; non-baseline categories have zero residual sum.
    industries = {
        sym: ("A" if i < 8 else "B" if i < 14 else "C" if i < 17 else f"S{i}")
        for i, sym in enumerate(symbols)
    }
    ind = neutralize_factor_frame(frame, ["industry"], industry_labels=industries)
    for date in dates:
        row = ind.loc[date]
        assert abs(float(row.to_numpy().mean())) < 1e-8
        # Largest group A is baseline; B (6), C (3) and singleton-merged 其他 (7) are dummies.
        for members in (
            [s for s in symbols if industries[s] == "B"],
            [s for s in symbols if industries[s] == "C"],
            [s for s in symbols if industries[s].startswith("S")],
        ):
            assert len(members) >= 2
            assert abs(float(row[members].mean())) < 1e-8

    both = neutralize_factor_frame(
        frame, ["size", "industry"], size_exposure=size, industry_labels=industries
    )
    for date in dates:
        row = both.loc[date].to_numpy()
        assert abs(row.mean()) < 1e-9
        assert abs(float(np.corrcoef(row, size.loc[date].to_numpy())[0, 1])) < 1e-8

    # Too few usable stocks -> all NaN.
    small = frame.iloc[:, : NEUTRALIZE_MIN_STOCKS - 1]
    out_small = neutralize_factor_frame(
        small, ["size"], size_exposure=size.iloc[:, : NEUTRALIZE_MIN_STOCKS - 1]
    )
    assert out_small.isna().all().all()

    # Validation and decorations.
    assert normalize_neutralize_dims(["industry", "size", "size"]) == ["size", "industry"]
    assert normalize_neutralize_dims(None) == []
    with _pytest.raises(ServiceError):
        normalize_neutralize_dims(["momentum"])
    with _pytest.raises(ServiceError):
        neutralize_factor_frame(frame, ["size"], size_exposure=None)
    with _pytest.raises(ServiceError):
        neutralize_factor_frame(frame, ["industry"], industry_labels=None)
    decorated = decorate_factor_for_neutralization(
        {"id": "x", "name": "某因子", "caveats": ["原始局限"]}, ["size", "industry"]
    )
    assert decorated["name"].endswith("市值+行业中性化")
    assert decorated["neutralize"] == ["size", "industry"]
    assert any("证监会" in item for item in decorated["caveats"])
    assert any("流通市值" in item for item in decorated["caveats"])
    assert "原始局限" in decorated["caveats"]

    # Size exposure: log(amount*100/turn) trailing mean; zero-turn day ffilled.
    amount = pd.DataFrame([[1e8 * (i + 1) for i in range(12)]] * 2, index=["d1", "d2"], columns=symbols[:12])
    turn = pd.DataFrame([[1.0] * 12, [0.0] + [2.0] * 11], index=["d1", "d2"], columns=symbols[:12])
    exposure = build_size_exposure({"amount": amount, "turn": turn})
    assert np.isfinite(exposure.to_numpy()).all()
    assert abs(exposure.loc["d1", "s00"] - np.log(1e8 * 100.0)) < 1e-6
    # d2 s00 turn=0: mcap ffilled from d1 (1e10); trailing mean of [1e10, 1e10].
    assert abs(exposure.loc["d2", "s00"] - np.log(1e10)) < 1e-6
    # d2 s01: d1 mcap=2e10, d2 mcap=2e8*100/2=1e10 → mean of logs.
    assert abs(exposure.loc["d2", "s01"] - (np.log(2e10) + np.log(1e10)) / 2) < 1e-6


def test_composite_orthogonalize_unit():
    import numpy as np
    import pandas as pd
    from tradegame_backend.research.factors import (
        normalize_factor_frame,
        orthogonalize_factor_frames,
    )

    rng = np.random.default_rng(11)
    dates = [f"2026-02-{i + 1:02d}" for i in range(4)]
    symbols = [f"s{i:02d}" for i in range(20)]
    f1 = pd.DataFrame(rng.normal(size=(4, 20)), index=dates, columns=symbols)
    f2 = pd.DataFrame(
        0.9 * normalize_factor_frame(f1).to_numpy() + rng.normal(0, 0.4, (4, 20)),
        index=dates,
        columns=symbols,
    )
    orth = orthogonalize_factor_frames([f1, f2])
    assert len(orth) == 2
    np.testing.assert_allclose(orth[0].to_numpy(), normalize_factor_frame(f1).to_numpy())
    for date in dates:
        x = orth[0].loc[date].to_numpy()
        y = orth[1].loc[date].to_numpy()
        assert np.isfinite(y).all()
        assert abs(y.mean()) < 1e-9 and abs(y.std(ddof=0) - 1.0) < 1e-9
        assert abs(float(np.corrcoef(x, y)[0, 1])) < 1e-8
        assert abs(float(np.dot(x, y))) < 1e-8

    # Partial missing in the second factor: residual only on stocks where both are finite.
    f2_missing = f2.copy()
    f2_missing.iloc[0, :5] = np.nan
    orth_m = orthogonalize_factor_frames([f1, f2_missing])
    row = orth_m[1].iloc[0]
    assert row.iloc[:5].isna().all()
    assert np.isfinite(row.iloc[5:]).all()
    assert abs(float(np.corrcoef(orth_m[0].iloc[0, 5:], row.iloc[5:])[0, 1])) < 1e-8

    # First factor entirely NaN on a date -> second factor stays normalized as-is.
    f1_nan = f1.copy()
    f1_nan.iloc[1, :] = np.nan
    orth_n = orthogonalize_factor_frames([f1_nan, f2])
    np.testing.assert_allclose(
        orth_n[1].iloc[1].to_numpy(),
        normalize_factor_frame(f2).iloc[1].to_numpy(),
        equal_nan=True,
    )
    # Too few usable stocks (<10) -> NaN row for the residualised factor.
    small1 = f1.iloc[:10, :8]
    small2 = f2.iloc[:10, :8]
    assert orthogonalize_factor_frames([small1, small2])[1].isna().all().all()
    assert orthogonalize_factor_frames([]) == []


def test_ic_weighted_composite_unit(monkeypatch):
    import numpy as np
    import pandas as pd
    from tradegame_backend.research import factors as factors_mod

    dates = [ts.strftime("%Y-%m-%d") for ts in pd.bdate_range("2025-01-02", periods=90)]
    symbols = [f"s{i:02d}" for i in range(6)]
    # mom_60_5 lookback 65 & rev_5 lookback 5 -> common lookback 65 -> start_idx 66;
    # rebalance 5 -> signal indices 66, 71, 76, 81, 86.
    signals = [dates[i] for i in (66, 71, 76, 81, 86)]
    frame_a = pd.DataFrame(np.tile(np.arange(6, dtype=float), (90, 1)), index=dates, columns=symbols)
    frame_b = pd.DataFrame(
        np.tile(np.arange(6, dtype=float)[::-1], (90, 1)), index=dates, columns=symbols
    )
    matrices = {"dates": dates, "symbols": symbols}
    exit_dates = [dates[i] for i in (71, 76, 81, 86, 89)]

    def make_fake(values_a, values_b, future_a=None, future_b=None):
        def fake_ic(frame, matrices_, meta, factor_def, **kwargs):
            if frame is frame_a:
                rows = [
                    {"signal_date": signals[k], "exit_date": exit_dates[k], "rank_ic": values_a[k]}
                    for k in range(4)
                ]
                if future_a is not None:
                    rows.append(
                        {"signal_date": signals[4], "exit_date": exit_dates[4], "rank_ic": future_a}
                    )
                return rows
            rows = [
                {"signal_date": signals[k], "exit_date": exit_dates[k], "rank_ic": values_b[k]}
                for k in range(4)
            ]
            if future_b is not None:
                rows.append(
                    {"signal_date": signals[4], "exit_date": exit_dates[4], "rank_ic": future_b}
                )
            return rows

        return fake_ic

    # A positive IC, B negative IC; future period (exit at dates[89]) for B has huge IC but
    # must be ignored at signal date dates[86] (exit_date > signal_date -> no lookahead).
    monkeypatch.setattr(
        factors_mod,
        "_component_ic_periods",
        make_fake([0.2, 0.2, 0.2, 0.2], [-0.05, -0.05, -0.05, -0.05], future_a=0.2, future_b=9.0),
    )
    composite, history, meta_info = factors_mod.build_ic_weighted_composite(
        ["mom_60_5", "rev_5"],
        {"mom_60_5": frame_a, "rev_5": frame_b},
        matrices,
        {"is_demo": True},
        rebalance_days=5,
        groups=5,
        cost_bps=10.0,
        risk_free_rate=0.0,
        ic_lookback_periods=6,
    )
    assert [h["signal_date"] for h in history] == signals
    # Fewer than 3 realised exits <= signal date -> warm-up equal weights.
    for h in history[:3]:
        assert h["fallback"] == "warmup"
        assert [item["weight"] for item in h["weights"]] == [0.5, 0.5]
    # T=81: 3 realised ICs -> A 0.2, B clipped to 0 -> weights 1 / 0.
    assert history[3]["fallback"] is None
    assert history[3]["ic_counts"] == {"mom_60_5": 3, "rev_5": 3}
    assert [item["weight"] for item in history[3]["weights"]] == [1.0, 0.0]
    # T=86: 4 realised; the future exit at dates[89] is still ignored.
    assert history[4]["ic_counts"] == {"mom_60_5": 4, "rev_5": 4}
    assert [item["weight"] for item in history[4]["weights"]] == [1.0, 0.0]
    z_a = factors_mod.normalize_factor_frame(frame_a)
    np.testing.assert_allclose(
        composite.loc[dates[81]].to_numpy(), z_a.loc[dates[81]].to_numpy(), atol=1e-9
    )
    # Warm-up equal weights on opposite factors cancel to zero.
    np.testing.assert_allclose(composite.loc[dates[66]].to_numpy(), 0.0, atol=1e-9)
    assert meta_info["ic_lookback_periods"] == 6 and meta_info["common_lookback"] == 65

    # All-negative realised ICs -> equal-weight fallback labelled nonpositive.
    monkeypatch.setattr(
        factors_mod,
        "_component_ic_periods",
        make_fake([-0.05, -0.05, -0.05, -0.05], [-0.02, -0.02, -0.02, -0.02]),
    )
    _, neg_history, _ = factors_mod.build_ic_weighted_composite(
        ["mom_60_5", "rev_5"],
        {"mom_60_5": frame_a, "rev_5": frame_b},
        matrices,
        {},
        rebalance_days=5,
        groups=5,
        cost_bps=10.0,
        risk_free_rate=0.0,
    )
    assert neg_history[3]["fallback"] == "nonpositive"
    assert [item["weight"] for item in neg_history[3]["weights"]] == [0.5, 0.5]

    # Rolling window truncation (N=3): at signal T=86 the 4 realised ICs give
    # A [-0.2, 0.1, 0.2] last-3 mean 0.0333 vs B 0.1 -> weights 0.25 / 0.75
    # (untruncated 4-period mean would be 0.125 vs 0.1).
    monkeypatch.setattr(
        factors_mod,
        "_component_ic_periods",
        make_fake([0.4, -0.2, 0.1, 0.2], [0.1, 0.1, 0.1, 0.1]),
    )
    _, win_history, _ = factors_mod.build_ic_weighted_composite(
        ["mom_60_5", "rev_5"],
        {"mom_60_5": frame_a, "rev_5": frame_b},
        matrices,
        {},
        rebalance_days=5,
        groups=5,
        cost_bps=10.0,
        risk_free_rate=0.0,
        ic_lookback_periods=3,
    )
    weights = {item["id"]: item["weight"] for item in win_history[4]["weights"]}
    assert abs(weights["mom_60_5"] - 0.25) < 1e-3
    assert abs(weights["rev_5"] - 0.75) < 1e-3


def test_factor_composite_and_correlation_demo(client):
    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"

    # Financial factors require financials for both composite and correlation.
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "ep_ttm"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/correlation",
        json={"universe": "demo", "factors": ["mom_60_5", "ep_ttm"]},
    ).status_code == 400

    fin = client.post("/api/lab/research/financials/build", json={"universe": "demo"})
    assert fin.status_code == 200 and fin.json()["state"] == "ready"
    fin_id = fin.json()["meta"]["dataset_id"]

    corr = client.post(
        "/api/lab/factors/correlation",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5", "ep_ttm"]},
    )
    assert corr.status_code == 200, corr.text
    cb = corr.json()
    assert [item["id"] for item in cb["factors"]] == ["mom_60_5", "rev_5", "ep_ttm"]
    assert len(cb["matrix"]) == 3 and all(len(row) == 3 for row in cb["matrix"])
    for i in range(3):
        assert cb["matrix"][i][i] == 1.0
        for j in range(3):
            assert cb["matrix"][i][j] == cb["matrix"][j][i]
            if i != j:
                value = cb["matrix"][i][j]
                assert value is None or -1.0 <= value <= 1.0
    assert len(cb["pairs"]) == 3
    assert cb["dates_count"] > 0 and cb["start"] and cb["end"]
    assert cb["financials"]["dataset_id"] == fin_id
    assert cb["dataset"]["financial_dataset_id"] == fin_id
    assert cb["is_demo"] is True
    assert any("Spearman" in item for item in cb["caveats"])
    assert any("不构成投资建议" in item for item in cb["caveats"])
    assert any("演示" in item for item in cb["caveats"])
    assert any("0.7" in item for item in cb["caveats"])
    assert cb["notes"]

    # Validation / errors for correlation
    assert client.post(
        "/api/lab/factors/correlation",
        json={"universe": "demo", "factors": ["mom_60_5", "mom_60_5"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/correlation",
        json={"universe": "demo", "factors": ["mom_60_5", "nope"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/correlation", json={"universe": "demo", "factors": ["mom_60_5"]}
    ).status_code == 422

    # Composite with two price factors
    comp = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
        },
    )
    assert comp.status_code == 200, comp.text
    body = comp.json()
    assert body["factor"]["id"] == "composite" and body["factor"]["category"] == "多因子"
    assert [c["id"] for c in body["composite"]["components"]] == ["mom_60_5", "rev_5"]
    assert all(abs(c["weight"] - 0.5) < 1e-9 for c in body["composite"]["components"])
    assert body["composite"]["weights_mode"] == "equal" and body["composite"]["min_factors"] == 2
    assert body["n_periods"] >= 3 and len(body["groups"]["list"]) == 5
    assert len(body["long_short"]["gross"]) == body["n_periods"] + 1
    assert body["validation"]["grid"] == [5, 10, 20, 60]
    assert body["validation"]["holdout"]["trial_count"] == 4
    assert body["is_demo"] is True and body.get("financials") is None
    assert any("等权" in item for item in body["factor"]["caveats"])
    assert any("不构成投资建议" in item for item in body["caveats"])
    assert body["factor"]["lookback"] == 65

    # Composite including a financial factor (3 equal weights, min 2 valid factors)
    comp_fin = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5", "ep_ttm"],
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "include_validation": False,
        },
    )
    assert comp_fin.status_code == 200, comp_fin.text
    cf = comp_fin.json()
    assert len(cf["composite"]["components"]) == 3
    assert all(abs(c["weight"] - 1.0 / 3.0) < 1e-5 for c in cf["composite"]["components"])
    assert cf["composite"]["min_factors"] == 2
    assert cf["financials"]["dataset_id"] == fin_id
    assert cf["validation"] is None and cf["factor"]["requires_financials"] is True
    assert any("pub_date" in item or "公告日" in item for item in cf["caveats"])

    # Custom weights + sequential orthogonalisation.
    weighted = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "weights": [1, 3],
            "orthogonalize": True,
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "include_validation": False,
        },
    )
    assert weighted.status_code == 200, weighted.text
    wb = weighted.json()
    assert wb["composite"]["weights_mode"] == "custom"
    assert [c["weight"] for c in wb["composite"]["components"]] == [0.25, 0.75]
    assert wb["composite"]["orthogonalize"] is True
    assert wb["composite"]["orthogonalize_order"] == ["mom_60_5", "rev_5"]
    assert wb["factor"]["name"].endswith("自定义权重）")
    assert wb["factor"]["orthogonalize"] is True
    assert wb["composite"]["raw_weights"] == [1.0, 3.0]
    assert any("正交化" in item for item in wb["factor"]["caveats"])
    assert any("正交化" in item for item in wb["caveats"])
    assert "正交" in wb["factor"]["formula"]
    assert wb["validation"] is None
    # Archiving a weighted/orthogonalised composite replays raw weights and reproduces results.
    saved_w = client.post(
        "/api/lab/experiments/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "weights": [1, 3],
            "orthogonalize": True,
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "title": "加权正交合成",
        },
    )
    assert saved_w.status_code == 200, saved_w.text
    sw = saved_w.json()
    assert sw["summary"]["orthogonalize"] is True
    assert sw["summary"]["composite"]["raw_weights"] == [1.0, 3.0]
    assert sw["summary"]["ic_mean"] == wb["ic"]["mean"]
    assert (
        sw["summary"]["ls_net_annualized"]
        == wb["long_short"]["metrics_net"]["annualized_return"]
    )
    wd = client.get(f"/api/lab/experiments/{sw['id']}").json()
    assert wd["request"]["weights"] == [1.0, 3.0]
    assert wd["request"]["orthogonalize"] is True
    assert "已按顺序正交化" in wd["markdown"] and "正交化" in wd["markdown"]
    assert client.delete(f"/api/lab/experiments/{sw['id']}").status_code == 200
    # Weight validation errors -> 400.
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "weights": [1.0]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "weights": [1.0, 0.0]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "weights": [-1.0, 2.0]},
    ).status_code == 400

    # IC-weighted composite (rolling realised RankIC; warm-up equal weights).
    ic_comp = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "weight_mode": "ic",
            "ic_lookback_periods": 4,
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "include_validation": False,
        },
    )
    assert ic_comp.status_code == 200, ic_comp.text
    icb = ic_comp.json()
    assert icb["composite"]["weights_mode"] == "ic"
    assert icb["factor"]["name"].endswith("IC 加权）")
    assert icb["composite"]["ic_lookback_periods"] == 4
    assert icb["composite"]["min_ic_periods"] == 3
    history = icb["composite"]["weights_history"]
    assert len(history) == icb["n_periods"]
    assert history[0]["fallback"] == "warmup"
    assert abs(sum(item["weight"] for item in history[0]["weights"]) - 1.0) < 0.01
    assert any("IC 加权" in item for item in icb["factor"]["caveats"])
    assert any("IC 加权" in item for item in icb["caveats"])
    assert "w_i(t)" in icb["factor"]["formula"]
    assert abs(sum(c["weight"] for c in icb["composite"]["components"]) - 1.0) < 0.01
    # IC + orthogonalisation + neutralisation together.
    ic_all = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "weight_mode": "ic",
            "orthogonalize": True,
            "neutralize": ["size"],
            "include_validation": False,
        },
    )
    assert ic_all.status_code == 200, ic_all.text
    ic_all_body = ic_all.json()
    assert ic_all_body["factor"]["name"].endswith("市值中性化")
    assert ic_all_body["factor"]["orthogonalize"] is True
    assert ic_all_body["composite"]["weights_mode"] == "ic"
    # IC composite archived as kind=factor with weight_mode=ic and replayable request.
    ic_saved = client.post(
        "/api/lab/experiments/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "weight_mode": "ic",
            "ic_lookback_periods": 4,
            "title": "IC 加权合成",
        },
    )
    assert ic_saved.status_code == 200, ic_saved.text
    icm = ic_saved.json()
    assert icm["summary"]["composite"]["weights_mode"] == "ic"
    assert icm["summary"]["ic_mean"] == icb["ic"]["mean"]
    assert (
        icm["summary"]["ls_net_annualized"]
        == icb["long_short"]["metrics_net"]["annualized_return"]
    )
    icd = client.get(f"/api/lab/experiments/{icm['id']}").json()
    assert icd["request"]["weight_mode"] == "ic"
    assert icd["request"]["weights"] is None
    assert icd["request"]["ic_lookback_periods"] == 4
    assert "IC 加权" in icd["markdown"] and "各期平均" in icd["markdown"]
    assert client.delete(f"/api/lab/experiments/{icm['id']}").status_code == 200
    # weight_mode validation errors.
    assert (
        client.post(
            "/api/lab/factors/composite",
            json={
                "universe": "demo",
                "factors": ["mom_60_5", "rev_5"],
                "weight_mode": "ic",
                "weights": [1, 2],
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/lab/factors/composite",
            json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "weight_mode": "custom"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/lab/factors/composite",
            json={
                "universe": "demo",
                "factors": ["mom_60_5", "rev_5"],
                "weight_mode": "equal",
                "weights": [1, 2],
            },
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/lab/factors/composite",
            json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "weight_mode": "bogus"},
        ).status_code
        == 400
    )
    assert (
        client.post(
            "/api/lab/factors/composite",
            json={
                "universe": "demo",
                "factors": ["mom_60_5", "rev_5"],
                "weight_mode": "ic",
                "ic_lookback_periods": 2,
            },
        ).status_code
        == 422
    )

    # Errors
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "mom_60_5"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "nope"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/composite", json={"universe": "demo", "factors": ["mom_60_5"]}
    ).status_code == 422
    assert client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5", "rev_20", "vol_20", "turn_20", "amt_20", "bp"],
        },
    ).status_code == 422
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "rebalance_days": 7},
    ).status_code == 400

    # Composite experiments can be archived (JSON + Markdown) and recomputed on save.
    saved = client.post(
        "/api/lab/experiments/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
            "neutralize": ["size"],
            "title": "合成因子测试",
            "note": "等权合成",
        },
    )
    assert saved.status_code == 200, saved.text
    sm = saved.json()
    assert sm["kind"] == "factor" and sm["title"] == "合成因子测试"
    assert sm["summary"]["factor_id"] == "composite"
    assert sm["summary"]["factor_name"].startswith("多因子合成")
    assert sm["summary"]["factor_name"].endswith("市值中性化")
    assert sm["summary"]["neutralize"] == ["size"]
    detail = client.get(f"/api/lab/experiments/{sm['id']}").json()
    assert detail["request"]["factors"] == ["mom_60_5", "rev_5"]
    assert detail["request"]["neutralize"] == ["size"]
    assert [c["id"] for c in detail["result"]["composite"]["components"]] == ["mom_60_5", "rev_5"]
    md = detail["markdown"]
    assert "多因子合成" in md and "POST /api/lab/factors/composite" in md
    assert "等权" in md and "不构成投资建议" in md
    assert "中性化：市值中性化" in md
    assert client.delete(f"/api/lab/experiments/{sm['id']}").status_code == 200

    # Neutralization on single factors: size / industry snapshots / both.
    import json as _json
    from pathlib import Path

    neutralized = client.post(
        "/api/lab/factors/test",
        json={
            "universe": "demo",
            "factor": "mom_60_5",
            "neutralize": ["size"],
            "include_validation": False,
        },
    )
    assert neutralized.status_code == 200, neutralized.text
    sn = neutralized.json()
    assert sn["factor"]["neutralize"] == ["size"]
    assert sn["factor"]["name"].endswith("市值中性化")
    assert sn["params"]["neutralize"] == ["size"]
    assert sn["n_periods"] >= 3 and sn["validation"] is None
    assert any("中性化" in item for item in sn["caveats"])
    assert any("流通市值" in item for item in sn["caveats"])

    industry_file = Path(client.app.state.services.settings.data_dir) / "research" / "industry_demo.json"
    assert not industry_file.exists()
    both_neut = client.post(
        "/api/lab/factors/test",
        json={
            "universe": "demo",
            "factor": "rev_5",
            "neutralize": ["industry", "size"],
        },
    )
    assert both_neut.status_code == 200, both_neut.text
    bn = both_neut.json()
    assert bn["factor"]["neutralize"] == ["size", "industry"]
    assert bn["factor"]["name"].endswith("市值+行业中性化")
    assert bn["params"]["neutralize"] == ["size", "industry"]
    assert bn["validation"] is not None
    assert industry_file.exists()
    industry_record = _json.loads(industry_file.read_text(encoding="utf-8"))
    assert industry_record["is_demo"] is True and len(industry_record["industries"]) >= 10
    assert any("证监会" in item for item in bn["caveats"])
    # Composite with neutralization (demo industry snapshot is reused from cache).
    comp_neut = client.post(
        "/api/lab/factors/composite",
        json={
            "universe": "demo",
            "factors": ["mom_60_5", "rev_5"],
            "neutralize": ["industry"],
            "include_validation": False,
        },
    )
    assert comp_neut.status_code == 200, comp_neut.text
    cn = comp_neut.json()
    assert cn["factor"]["id"] == "composite" and cn["factor"]["neutralize"] == ["industry"]
    assert cn["factor"]["name"].endswith("行业中性化")
    assert cn["params"]["neutralize"] == ["industry"]
    assert any("中性化" in item for item in cn["caveats"])
    # Duplicate dims are normalized; unknown dim -> 400; too many dims -> 422.
    assert client.post(
        "/api/lab/factors/composite",
        json={"universe": "demo", "factors": ["mom_60_5", "rev_5"], "neutralize": ["size", "size"], "include_validation": False},
    ).status_code == 200
    assert client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "mom_60_5", "neutralize": ["momentum"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "mom_60_5", "neutralize": ["size", "industry", "size"]},
    ).status_code == 422


def test_event_study_synthetic():
    import numpy as np
    import pandas as pd
    from tradegame_backend.errors import ServiceError
    from tradegame_backend.research.events import compute_event_study

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2025-01-02", periods=40)]
    rows = []
    for idx, day in enumerate(dates):
        close_a = 10.0 if idx < 20 else (10.2 if idx == 20 else (10.404 if idx == 21 else 10.404))
        for symbol, close in (("sh.600001", close_a), ("sh.600002", 10.0)):
            rows.append(
                {
                    "date": day,
                    "symbol": symbol,
                    "name": "股票A" if symbol.endswith("1") else "股票B",
                    "open": close,
                    "high": close,
                    "low": close,
                    "close": close,
                    "volume": 1e6,
                    "amount": close * 1e6,
                    "turn": 1.0,
                    "pct_chg": 0.0,
                    "trade_status": 1,
                    "is_st": 0,
                    "limit_up": symbol == "sh.600001" and idx == 20,
                    "limit_down": False,
                }
            )
    panel = pd.DataFrame(rows)
    meta = {"dataset_id": "test", "universe": "test", "universe_label": "测试池", "is_demo": False, "size_basis": "full"}
    financials = pd.DataFrame(
        [
            {
                "symbol": "sh.600001",
                "pub_date": dates[19],
                "stat_date": "2024-12-31",
                "eps_ttm": 1.0,
                "net_profit": 1e9,
                "roe_avg": 0.2,
                "total_share": 1e9,
                "yoy_ni": 0.12,
                "is_annual": True,
            }
        ]
    )
    with pytest.raises(ServiceError):
        compute_event_study(panel, meta, "earnings", financial_rows=None)

    result = compute_event_study(panel, meta, "earnings", financial_rows=financials)
    assert result["n_events"] == 1 and result["n_candidates"] == 1
    assert result["event"]["id"] == "earnings"
    windows = {item["label"]: item for item in result["windows"]}
    assert set(windows) == {"[-1, 0]", "[0, +1]", "[-2, +2]", "[0, +5]", "[+1, +5]"}
    # Event day is strictly after pub_date: day 20; AR = 0.02 - mean(0.02, 0) = 0.01 on days 20 and 21.
    assert abs(windows["[0, +1]"]["mean"] - 0.02) < 1e-9
    assert abs(windows["[0, +1]"]["mean_car_bps"] - 200.0) < 1e-6
    assert windows["[0, +1]"]["win_rate"] == 1.0
    assert abs(windows["[-1, 0]"]["mean"] - 0.01) < 1e-9
    window_map = result["window_map"]
    assert abs(window_map["[-2, +2]"]["mean"] - 0.02) < 1e-9
    assert abs(window_map["[+1, +5]"]["mean"] - 0.01) < 1e-9
    assert result["timeline"]["relative_days"] == list(range(-5, 11))
    mean_ar = result["timeline"]["mean_ar"]
    assert len(mean_ar) == 16 and abs(mean_ar[5] - 0.01) < 1e-9 and abs(mean_ar[6] - 0.01) < 1e-9
    assert abs(mean_ar[4]) < 1e-12
    assert result["events_sample"][0]["event_date"] == dates[20]
    assert result["events_sample"][0]["pub_date"] == dates[19]
    assert result["events_sample"][0]["report_type"] == "年报"
    assert result["by_year"][0]["year"] == dates[20][:4] and result["by_group"][0]["group"] == "年报"
    assert any("pub_date" in item or "公告日" in item for item in result["caveats"])
    assert any("不构成投资建议" in item for item in result["caveats"])

    # limit-up event uses the same event-day abnormal returns; no financials needed.
    up = compute_event_study(panel, meta, "limit_up")
    assert up["n_events"] == 1 and up["event"]["id"] == "limit_up"
    assert abs(up["window_map"]["[0, +1]"]["mean"] - 0.02) < 1e-9
    assert up["events_sample"][0]["event_date"] == dates[20]
    down = compute_event_study(panel, meta, "limit_down")
    assert down["n_events"] == 0 and down["timeline"]["mean_ar"] == []
    assert all(item["n"] == 0 and item["mean"] is None for item in down["windows"])
    assert any("涨停" in item or "跌停" in item for item in up["caveats"])
    assert any("事件日 0" in item for item in up["caveats"])
    assert abs(up["window_map"]["[+1, +5]"]["mean"] - 0.01) < 1e-9


def test_event_study_endpoint_demo(client):
    catalog = client.get("/api/lab/events")
    assert catalog.status_code == 200
    cat = catalog.json()
    assert [item["id"] for item in cat["event_types"]] == ["earnings", "limit_up", "limit_down"]
    assert len(cat["windows"]) == 5
    assert cat["demo_mode"] is True and cat["datasets"]

    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"

    missing_fin = client.post(
        "/api/lab/events/study", json={"universe": "demo", "event_type": "earnings"}
    )
    assert missing_fin.status_code == 400
    assert "PIT 财务" in missing_fin.json()["detail"]
    assert client.post(
        "/api/lab/events/study", json={"universe": "nope", "event_type": "earnings"}
    ).status_code == 400
    assert client.post(
        "/api/lab/events/study", json={"universe": "demo", "event_type": "bad"}
    ).status_code == 400

    fin_built = client.post("/api/lab/research/financials/build", json={"universe": "demo"})
    assert fin_built.status_code == 200 and fin_built.json()["state"] == "ready"
    fin_meta = fin_built.json()["meta"]

    earnings = client.post(
        "/api/lab/events/study", json={"universe": "demo", "event_type": "earnings"}
    )
    assert earnings.status_code == 200, earnings.text
    body = earnings.json()
    assert body["event"]["id"] == "earnings" and body["is_demo"] is True
    assert body["dataset"]["is_demo"] is True
    assert body["financials"]["dataset_id"] == fin_meta["dataset_id"]
    assert body["n_events"] >= 10 and body["n_candidates"] >= body["n_events"]
    assert len(body["windows"]) == 5
    for item in body["windows"]:
        assert item["n"] == body["n_events"]
        assert item["mean"] is not None and item["win_rate"] is not None
        assert item["label"] in body["window_map"]
    assert len(body["timeline"]["relative_days"]) == 16
    assert len(body["timeline"]["mean_ar"]) == 16
    assert body["by_year"] and body["by_year"][0]["events"] >= 1
    assert {item["group"] for item in body["by_group"]} == {"年报", "季报/中报"}
    assert body["events_sample"]
    sample = body["events_sample"][0]
    assert sample["event_date"] > sample["pub_date"]
    assert set(sample["cars"]) == {"[-1, 0]", "[0, +1]", "[-2, +2]", "[0, +5]", "[+1, +5]"}
    assert any("公告日" in item or "pub_date" in item for item in body["caveats"])
    assert any("不构成投资建议" in item for item in body["caveats"])
    assert any("演示" in item for item in body["caveats"])

    for event_type, keyword in (("limit_up", "涨停"), ("limit_down", "跌停")):
        other = client.post(
            "/api/lab/events/study", json={"universe": "demo", "event_type": event_type}
        )
        assert other.status_code == 200, other.text
        payload = other.json()
        assert payload["event"]["id"] == event_type and payload["is_demo"] is True
        assert payload["n_events"] >= 0
        assert payload["n_events"] + payload["skipped_boundary"] + payload["skipped_missing"] == payload["n_candidates"]
        assert any(keyword in item for item in payload["caveats"])
        assert payload["financials"] is None


def test_event_experiment_archive_demo(client):
    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"
    # Earnings event needs PIT financials: archive endpoint returns 400 before build.
    missing = client.post(
        "/api/lab/experiments/event",
        json={"universe": "demo", "event_type": "earnings"},
    )
    assert missing.status_code == 400
    assert "PIT 财务" in missing.json()["detail"]
    fin_built = client.post("/api/lab/research/financials/build", json={"universe": "demo"})
    assert fin_built.status_code == 200 and fin_built.json()["state"] == "ready"
    fin_id = fin_built.json()["meta"]["dataset_id"]

    saved = client.post(
        "/api/lab/experiments/event",
        json={
            "universe": "demo",
            "event_type": "earnings",
            "title": "财报事件研究",
            "note": "观察公告日之后首个交易日的异常收益",
        },
    )
    assert saved.status_code == 200, saved.text
    meta = saved.json()
    exp_id = meta["id"]
    assert exp_id.startswith("exp-") and meta["kind"] == "event"
    assert meta["title"] == "财报事件研究" and meta["markdown_available"] is True
    summary = meta["summary"]
    assert summary["event_id"] == "earnings" and summary["is_demo"] is True
    assert summary["n_events"] >= 10 and summary["n_candidates"] >= summary["n_events"]
    assert [w["label"] for w in summary["windows"]] == [
        "[-1, 0]",
        "[0, +1]",
        "[-2, +2]",
        "[0, +5]",
        "[+1, +5]",
    ]
    assert summary["financial_dataset_id"] == fin_id
    assert summary["size_basis"] == "demo" and summary["end"]

    listing = client.get("/api/lab/experiments", params={"kind": "event"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1
    assert listing.json()["items"][0]["id"] == exp_id
    assert listing.json()["items"][0]["kind"] == "event"
    assert client.get("/api/lab/experiments", params={"kind": "factor"}).json()["total"] == 0

    detail = client.get(f"/api/lab/experiments/{exp_id}")
    assert detail.status_code == 200
    record = detail.json()
    assert record["kind"] == "event"
    assert record["request"] == {"universe": "demo", "event_type": "earnings"}
    assert record["data_version"].startswith("demo:")
    md = record["markdown"]
    assert "# 财报事件研究" in md and "类型：事件研究" in md
    assert "## 事件窗统计" in md and "CAR" in md and "[0, +1]" in md
    assert "## 逐日异常收益时间线" in md and "## 分年度稳健性" in md
    assert "## 分组对照" in md and "## 事件样本明细" in md
    assert "## 局限与注意事项" in md and "## 复现" in md
    assert "POST /api/lab/events/study" in md and "不构成投资建议" in md
    assert "PIT 财务版本" in md
    md_export = client.get(f"/api/lab/experiments/{exp_id}/markdown")
    assert md_export.status_code == 200 and "事件窗统计" in md_export.json()["markdown"]

    # Limit-up event (no financials needed) archived with default title.
    limit_saved = client.post(
        "/api/lab/experiments/event",
        json={"universe": "demo", "event_type": "limit_up"},
    )
    assert limit_saved.status_code == 200, limit_saved.text
    lmeta = limit_saved.json()
    assert lmeta["summary"]["event_id"] == "limit_up"
    ldetail = client.get(f"/api/lab/experiments/{lmeta['id']}").json()
    assert "事件窗统计" in ldetail["markdown"]
    assert "事件样本明细" not in ldetail["markdown"] or "最近" in ldetail["markdown"]

    # Unknown event type -> 400; bad kind filter -> 400.
    assert (
        client.post(
            "/api/lab/experiments/event",
            json={"universe": "demo", "event_type": "nope"},
        ).status_code
        == 400
    )
    assert client.get("/api/lab/experiments", params={"kind": "bad"}).status_code == 400

    assert client.delete(f"/api/lab/experiments/{exp_id}").status_code == 200
    assert client.delete(f"/api/lab/experiments/{lmeta['id']}").status_code == 200
    assert client.get("/api/lab/experiments", params={"kind": "event"}).json()["total"] == 0


def test_strategy_lab_demo(client):
    overview = client.get("/api/lab/strategies")
    assert overview.status_code == 200
    meta = overview.json()
    assert [s["id"] for s in meta["strategies"]] == [
        "factor_top",
        "etf_momentum",
        "rebalance",
        "dca",
        "grid",
    ]
    assert len(meta["etf_pool"]) == 8 and len(meta["rebalance_presets"]) == 3
    assert meta["cost_grid"] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    assert meta["demo_mode"] is True and meta["notes"]

    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"

    common_keys = {
        "strategy", "params", "start", "end", "n_periods", "dates", "equity",
        "benchmark_equity", "benchmark_label", "drawdown", "benchmark_drawdown",
        "metrics", "benchmark_metrics", "gross_annualized_return", "average_turnover",
        "cost_drag_total", "excess_annualized", "cost_sensitivity", "periods",
        "data", "is_demo", "generated_at", "notes", "caveats",
    }

    # 1) factor top portfolio
    factor_run = client.post(
        "/api/lab/strategies/run",
        json={
            "strategy": "factor_top",
            "universe": "demo",
            "factor": "mom_60_5",
            "rebalance_days": 20,
            "cost_bps": 10,
        },
    )
    assert factor_run.status_code == 200, factor_run.text
    fb = factor_run.json()
    assert common_keys <= set(fb)
    assert fb["strategy"]["id"] == "factor_top" and fb["is_demo"] is True
    assert fb["params"]["factor"] == "mom_60_5" and fb["params"]["groups"] == 5
    assert fb["n_periods"] >= 3 and len(fb["dates"]) == fb["n_periods"] + 1
    assert len(fb["equity"]) == len(fb["dates"]) == len(fb["benchmark_equity"])
    assert fb["equity"][0] == 1.0 and fb["benchmark_equity"][0] == 1.0
    assert "股票池等权" in fb["benchmark_label"]
    assert abs((fb["equity"][-1] - 1.0) - fb["metrics"]["total_return"]) < 0.002
    assert fb["metrics"]["max_drawdown"] <= 0
    rows = fb["cost_sensitivity"]["rows"]
    assert [r["cost_bps"] for r in rows] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    assert rows[0]["annualized_return"] >= rows[-1]["annualized_return"] - 1e-9
    assert fb["cost_drag_total"] >= 0
    assert fb["factor_info"]["id"] == "mom_60_5" and fb["factor_info"]["formula"]
    first_period = fb["periods"][0]
    assert {
        "rebalance_date", "entry_date", "exit_date", "n_holdings", "rank_ic",
        "gross_return", "net_return", "turnover", "benchmark_return",
    } <= set(first_period)
    assert first_period["entry_date"] > first_period["rebalance_date"]
    assert any("不构成投资建议" in item for item in fb["caveats"] + fb["notes"])
    assert fb["data"]["dataset"]["dataset_id"].startswith("demo:")

    # 2) ETF momentum rotation
    etf_payload = {
        "strategy": "etf_momentum",
        "etfs": ["sh.510300", "sh.510880", "sh.511010", "sh.518880"],
        "lookback": 60,
        "hold_top": 2,
        "rebalance_days": 20,
        "cost_bps": 10,
        "years": 1,
    }
    etf_run = client.post("/api/lab/strategies/run", json=etf_payload)
    assert etf_run.status_code == 200, etf_run.text
    eb = etf_run.json()
    assert common_keys <= set(eb)
    assert eb["strategy"]["id"] == "etf_momentum" and eb["is_demo"] is True
    assert eb["params"]["etfs"] == etf_payload["etfs"] and eb["params"]["hold_top"] == 2
    assert eb["n_periods"] >= 3 and len(eb["dates"]) == eb["n_periods"] + 1
    assert len(eb["periods"]) == eb["n_periods"]
    assert "买入持有" in eb["benchmark_label"]
    for period in eb["periods"]:
        assert period["entry_date"] > period["rebalance_date"]
        assert isinstance(period["holdings"], list) and isinstance(period["cash"], bool)
        assert 0.0 <= period["turnover"] <= 1.0
        if period["cash"]:
            assert period["holdings"] == [] and period["gross_return"] == 0.0
        else:
            assert len(period["holdings"]) <= 2
    rows = eb["cost_sensitivity"]["rows"]
    assert rows[0]["annualized_return"] >= rows[-1]["annualized_return"] - 1e-9
    assert eb["cost_drag_total"] >= 0
    assert any("不构成投资建议" in item for item in eb["caveats"] + eb["notes"])
    assert any("买入持有" in item for item in eb["caveats"])

    free = client.post("/api/lab/strategies/run", json={**etf_payload, "cost_bps": 0}).json()
    expensive = client.post("/api/lab/strategies/run", json={**etf_payload, "cost_bps": 50}).json()
    assert free["metrics"]["total_return"] >= expensive["metrics"]["total_return"] - 1e-9
    assert free["cost_drag_total"] == 0.0

    # 3) constant-weight rebalance
    reb_payload = {
        "strategy": "rebalance",
        "preset": "60_20_20",
        "rebalance_days": 20,
        "cost_bps": 10,
        "years": 1,
    }
    reb_run = client.post("/api/lab/strategies/run", json=reb_payload)
    assert reb_run.status_code == 200, reb_run.text
    rb = reb_run.json()
    assert common_keys <= set(rb)
    assert rb["strategy"]["id"] == "rebalance" and rb["is_demo"] is True
    assert rb["params"]["preset"] == "60_20_20" and rb["params"]["weights"]["sh.510300"] == 0.6
    assert rb["n_periods"] >= 3
    assert rb["periods"][0]["turnover"] == 1.0
    assert all(0.0 <= p["turnover"] <= 0.5 for p in rb["periods"][1:])
    assert set(rb["periods"][0]["weights"]) == {"sh.510300", "sh.511010", "sh.518880"}
    assert set(rb["periods"][0]["asset_returns"]) == {"sh.510300", "sh.511010", "sh.518880"}
    assert abs(sum(rb["periods"][0]["weights"].values()) - 1.0) < 1e-6
    rows = rb["cost_sensitivity"]["rows"]
    assert rows[0]["annualized_return"] >= rows[-1]["annualized_return"] - 1e-9
    assert rb["preset_info"]["name"] == "股债金 60/20/20"
    assert any("不构成投资建议" in item for item in rb["caveats"] + rb["notes"])

    # 4) validation errors
    assert client.post("/api/lab/strategies/run", json={"strategy": "unknown"}).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "factor_top", "universe": "demo", "factor": "bad_factor"},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "factor_top", "universe": "demo", "factor": "mom_60_5", "rebalance_days": 7},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "factor_top", "universe": "hs300_sample", "factor": "mom_60_5"},
    ).status_code == 404
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "etf_momentum", "etfs": ["sh.510300"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "etf_momentum", "etfs": ["sh.510300", "sh.999999"]},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "etf_momentum", "etfs": ["sh.510300", "sh.510880"], "hold_top": 5},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "etf_momentum", "etfs": ["sh.510300", "sh.510880"], "lookback": 250, "rebalance_days": 60, "years": 1},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "rebalance", "preset": "nope"},
    ).status_code == 400
    assert client.post(
        "/api/lab/strategies/run",
        json={"strategy": "etf_momentum", "etfs": ["sh.510300", "sh.510880"], "lookback": 5},
    ).status_code == 422


def test_strategy_walk_forward_selection_unit():
    from tradegame_backend.research.strategies import StrategyLabService, _period_metrics

    base_dates = [f"2026-{m:02d}-{d:02d}" for m in range(1, 7) for d in (5, 20)][:12]
    exits = base_dates[1:] + ["2026-07-05"]

    def pattern(combo):
        look, hold = combo
        if (look, hold) == (20, 1):
            # Great early, then bad: looks best in fold 1-2 training.
            return [0.02 if i < 6 else -0.05 for i in range(12)]
        if (look, hold) == (60, 2):
            # Bad early, good late: full-sample best, but not chosen by early folds.
            return [-0.01 if i < 6 else 0.03 for i in range(12)]
        return [0.0 for _ in range(12)]

    class FakeMomentum(StrategyLabService):
        def __init__(self):
            pass

        def _run_etf_momentum(self, etfs, lookback, hold_top, **kwargs):
            returns = pattern((lookback, hold_top))
            periods = [
                {
                    "rebalance_date": base_dates[i],
                    "entry_date": base_dates[i],
                    "exit_date": exits[i],
                    "net_return": returns[i],
                    "gross_return": returns[i],
                    "benchmark_return": 0.001,
                }
                for i in range(12)
            ]
            metrics = _period_metrics(returns, 252.0 / 20, 0.0)
            return {
                "n_periods": 12,
                "periods": periods,
                "metrics": metrics,
                "average_turnover": 0.5,
            }

    service = FakeMomentum()
    validation = service._etf_momentum_walk_forward(
        ["sh.510300", "sh.510880", "sh.511010", "sh.518880"],
        rebalance_days=20,
        cost_bps=10.0,
        benchmark="sh.510300",
        years=2,
        folds=3,
    )
    assert validation["available"] is True
    assert validation["grid"]["total_combos"] == 9
    assert validation["grid"]["tested_combos"] == 9
    assert validation["folds"] == 3 and validation["total_attempts"] == 27
    assert validation["initial_train_periods"] == 3
    folds = validation["fold_details"]
    assert [(f["fold"], f["train_periods"], f["periods"]) for f in folds] == [
        (1, 3, 3),
        (2, 6, 3),
        (3, 9, 3),
    ]
    # Fold 1 & 2 only saw early periods -> pick (20,1); fold 3 training includes
    # the bad late returns so switches to (60,2). No lookahead into future folds.
    assert [(f["chosen_lookback"], f["chosen_hold_top"]) for f in folds] == [
        (20, 1),
        (20, 1),
        (60, 2),
    ]
    # Full-sample best over all 12 periods is (60,2) (positive), not (20,1) (negative).
    best_rows = [row for row in validation["grid_results"] if row["is_full_sample_best"]]
    assert len(best_rows) == 1
    assert (best_rows[0]["lookback"], best_rows[0]["hold_top"]) == (60, 2)
    assert validation["full_sample_best"]["lookback"] == 60
    assert validation["full_sample_best"]["hold_top"] == 2
    # Chained OOS = three periods of +0.02 (fold1 A), three of -0.05 (fold2 A),
    # three of +0.03 (fold3 B).
    expected_total = (1.02 ** 3) * (0.95 ** 3) * (1.03 ** 3) - 1.0
    assert abs(validation["oos_summary"]["total_return"] - expected_total) < 1e-4
    assert validation["oos_summary"]["periods"] == 9
    assert len(validation["equity"]) == len(validation["equity_dates"]) == 10
    warnings = " ".join(validation["warnings"])
    assert "参数台账" in warnings and "各折选出的参数并不相同" in warnings
    assert "全样本最佳参数" in warnings and "不构成投资建议" in warnings
    # Fewer folds / invalid folds fall back safely or are clamped in the helper.
    short = service._etf_momentum_walk_forward(
        ["sh.510300", "sh.510880"],
        rebalance_days=20,
        cost_bps=10.0,
        benchmark="sh.510300",
        years=2,
        folds=4,
    )
    assert short["available"] is True and short["folds"] == 4
    assert short["grid"]["hold_top"] == [1, 2]


def test_strategy_walk_forward_endpoint_demo(client):
    # Rebalance strategy has no parameter grid -> explicit unavailable object.
    rebal = client.post(
        "/api/lab/strategies/run",
        json={"strategy": "rebalance", "preset": "60_20_20", "years": 1, "rebalance_days": 20},
    )
    assert rebal.status_code == 200, rebal.text
    rb = rebal.json()
    assert rb["validation"]["available"] is False
    assert "仅支持 ETF 动量轮动" in rb["validation"]["message"]
    assert rb["validation"]["warnings"] == []

    etf_payload = {
        "strategy": "etf_momentum",
        "etfs": ["sh.510300", "sh.510880", "sh.511010", "sh.518880"],
        "lookback": 60,
        "hold_top": 2,
        "rebalance_days": 20,
        "cost_bps": 10,
        "years": 2,
        "include_validation": True,
        "walk_forward_folds": 3,
    }
    run = client.post("/api/lab/strategies/run", json=etf_payload)
    assert run.status_code == 200, run.text
    body = run.json()
    validation = body["validation"]
    assert validation["available"] is True
    assert validation["grid"]["lookbacks"] == [20, 60, 120]
    assert validation["grid"]["hold_top"] == [1, 2, 3]
    assert validation["folds"] == 3
    assert validation["total_attempts"] == validation["grid"]["tested_combos"] * 3
    assert validation["initial_train_periods"] >= 3
    # Every non-final period has a benchmark return for aligned comparison.
    for period in body["periods"]:
        assert "benchmark_return" in period and period["benchmark_return"] is not None
    folds = validation["fold_details"]
    assert len(folds) == 3
    prev_train = 0
    for fold in folds:
        assert fold["chosen_lookback"] in [20, 60, 120]
        assert fold["chosen_hold_top"] in [1, 2, 3]
        assert fold["train_periods"] > prev_train
        assert fold["periods"] >= 1 and fold["oos_metrics"] is not None
        assert fold["test_start"] and fold["test_end"] and fold["test_start"] <= fold["test_end"]
        prev_train = fold["train_periods"]
    oos = validation["oos_summary"]
    assert oos["periods"] == sum(f["periods"] for f in folds)
    assert len(validation["equity"]) == len(validation["equity_dates"]) == oos["periods"] + 1
    assert len(validation["benchmark_equity"]) == len(validation["equity"])
    assert validation["equity"][0] == 1.0
    assert oos["benchmark_annualized_return"] is not None
    assert validation["full_sample_best"] is not None
    assert validation["full_sample_best"]["lookback"] in [20, 60, 120]
    assert len(validation["grid_results"]) == validation["grid"]["tested_combos"]
    assert sum(1 for row in validation["grid_results"] if row["is_full_sample_best"]) == 1
    joined = " ".join(validation["warnings"])
    assert "参数台账" in joined and "不构成投资建议" in joined
    assert validation["notes"]

    # include_validation=false returns validation=None for ETF momentum.
    skipped = client.post(
        "/api/lab/strategies/run",
        json={**etf_payload, "include_validation": False, "years": 1},
    )
    assert skipped.status_code == 200, skipped.text
    assert skipped.json()["validation"] is None

    # Invalid folds rejected by schema.
    assert client.post(
        "/api/lab/strategies/run", json={**etf_payload, "walk_forward_folds": 1}
    ).status_code == 422
    assert client.post(
        "/api/lab/strategies/run", json={**etf_payload, "walk_forward_folds": 5}
    ).status_code == 422

    # Archive save keeps validation summary and Markdown section.
    saved = client.post(
        "/api/lab/experiments/strategy",
        json={**etf_payload, "title": "ETF 滚动验证", "note": "含参数选择台账"},
    )
    assert saved.status_code == 200, saved.text
    meta = saved.json()
    vs = meta["summary"]["validation"]
    assert vs["available"] is True and vs["folds"] == 3
    assert vs["oos_periods"] == oos["periods"]
    assert len(vs["chosen_params"]) == 3
    detail = client.get(f"/api/lab/experiments/{meta['id']}").json()
    assert detail["request"]["include_validation"] is True
    assert detail["request"]["walk_forward_folds"] == 3
    md = detail["markdown"]
    assert "策略级滚动前推" in md and "参数台账" in md and "不构成投资建议" in md
    assert "全样本最佳参数" in md
    assert client.delete(f"/api/lab/experiments/{meta['id']}").status_code == 200


def test_dca_money_weighted_unit():
    from tradegame_backend.research.strategies import money_weighted_annualized

    # 100 invested once, 110 after ~1 year -> ~10%.
    single = money_weighted_annualized(["2024-01-02"], [100.0], "2025-01-01", 110.0)
    assert single is not None and abs(single - 0.10) < 0.003
    # -100 at t0, -100 at +1y, +231 at +2y -> r = 10% (quadratic: 100x^2+100x-231=0, x=1.1).
    multi = money_weighted_annualized(
        ["2023-01-02", "2024-01-02"], [100.0, 100.0], "2025-01-02", 231.0
    )
    assert multi is not None and abs(multi - 0.10) < 0.004
    # Loss: 100 -> 90 after one year -> ~ -10%.
    loss = money_weighted_annualized(["2024-01-02"], [100.0], "2025-01-01", 90.0)
    assert loss is not None and abs(loss + 0.10) < 0.003
    assert money_weighted_annualized([], [100.0], "2025-01-01", 100.0) is None
    assert money_weighted_annualized(["2024-01-02"], [100.0], "2025-01-01", 0.0) is None


def test_strategy_dca_demo(client):
    overview = client.get("/api/lab/strategies")
    meta = overview.json()
    assert [s["id"] for s in meta["strategies"]] == [
        "factor_top",
        "etf_momentum",
        "rebalance",
        "dca",
        "grid",
    ]
    assert any("定投" in note for note in meta["notes"])

    payload = {
        "strategy": "dca",
        "dca_symbol": "sh.510300",
        "rebalance_days": 20,
        "cost_bps": 10,
        "years": 2,
    }
    run = client.post("/api/lab/strategies/run", json=payload)
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["strategy"]["id"] == "dca" and body["is_demo"] is True
    assert body["params"]["dca_symbol"] == "sh.510300"
    assert body["params"]["rebalance_days"] == 20 and body["params"]["risk_free_rate"] == 0.0
    dca = body["dca"]
    assert dca["buy_count"] == body["n_periods"] == len(body["periods"])
    assert dca["buy_count"] >= 2
    assert abs(dca["invested"] - dca["buy_count"] * 1.0) < 1e-9
    assert abs(dca["return_on_invested"] - (dca["final_value"] / dca["invested"] - 1.0)) < 1e-3
    assert dca["final_value"] > 0
    assert isinstance(dca["irr_annualized"], (int, float))
    assert dca["lump_sum_final_value"] > 0
    assert (
        abs(
            dca["lump_sum_return_on_invested"]
            - (dca["lump_sum_final_value"] / dca["invested"] - 1.0)
        )
        < 1e-3
    )
    assert dca["underlying_max_drawdown"] is not None and dca["underlying_max_drawdown"] <= 0
    points = body["dca_points"]
    assert len(points) == len(body["dates"]) == len(body["equity"]) == len(body["benchmark_equity"])
    assert abs(points[-1]["market_value"] - dca["final_value"]) < 1e-3
    assert abs(points[-1]["invested"] - dca["invested"]) < 1e-9
    assert points[0]["invested"] == 1.0 and points[0]["date"] == body["start"]
    prev_units = 0.0
    for item in body["periods"]:
        assert item["entry_date"] == item["rebalance_date"] and item["exit_date"] == body["end"]
        assert abs(item["amount"] - 1.0) < 1e-9
        assert abs(item["fee"] - 10 / 10000.0) < 1e-6
        assert item["cumulative_units"] > prev_units
        prev_units = item["cumulative_units"]
    rows = body["cost_sensitivity"]["rows"]
    assert [r["cost_bps"] for r in rows] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    assert rows[0]["final_value"] >= rows[-1]["final_value"] - 1e-9
    assert rows[0]["irr_annualized"] >= rows[-1]["irr_annualized"] - 1e-9
    assert body["cost_sensitivity"]["base_cost_bps"] == 10.0
    assert body["cost_drag_total"] >= 0
    assert dca["zero_cost_final_value"] >= dca["final_value"] - 1e-9
    assert body["gross_annualized_return"] == dca["zero_cost_irr_annualized"]
    assert body["validation"]["available"] is False and "定投" in body["validation"]["message"]
    joined = " ".join(body["caveats"] + body["notes"])
    assert "最低佣金" in joined and "IRR" in joined and "不构成投资建议" in joined
    assert body["data"]["price_adjust"] == "qfq" and body["data"]["data_version"].startswith("dca:")

    # Symbol / interval validation.
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "dca_symbol": "sh.999999"}).status_code
        == 400
    )
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "rebalance_days": 7}).status_code
        == 400
    )
    assert client.post("/api/lab/strategies/run", json={**payload, "years": 1}).status_code == 200

    # Archive stores DCA summary and dedicated Markdown sections.
    saved = client.post(
        "/api/lab/experiments/strategy",
        json={**payload, "title": "定投实验", "note": "月度定投对照一次性买入"},
    )
    assert saved.status_code == 200, saved.text
    sm = saved.json()
    assert sm["summary"]["strategy_id"] == "dca"
    assert sm["summary"]["dca"]["buy_count"] == dca["buy_count"]
    assert sm["summary"]["validation"]["available"] is False
    detail = client.get(f"/api/lab/experiments/{sm['id']}").json()
    assert detail["request"]["dca_symbol"] == "sh.510300"
    md = detail["markdown"]
    assert "定期定额定投" in md and "## 定投摘要" in md and "## 成本敏感性" in md
    assert "一次性买入" in md and "IRR" in md and "定投买入明细" in md
    assert "不构成投资建议" in md
    assert client.delete(f"/api/lab/experiments/{sm['id']}").status_code == 200


def test_grid_engine_synthetic():
    import pandas as pd
    from tradegame_backend.research.strategies import StrategyLabService, grid_band

    assert grid_band(100.0, 100.0, 5.0, 3) == 0
    assert grid_band(95.0, 100.0, 5.0, 3) == -1
    assert grid_band(94.9, 100.0, 5.0, 3) == -2
    assert grid_band(90.0, 100.0, 5.0, 3) == -2
    assert grid_band(89.9, 100.0, 5.0, 3) == -3
    assert grid_band(80.0, 100.0, 5.0, 3) == -3
    assert grid_band(120.0, 100.0, 5.0, 3) == 3
    assert grid_band(130.0, 100.0, 5.0, 3) == 3  # clamped
    assert grid_band(105.0, 100.0, 5.0, 3) == 1

    opens = [100.0] * 52 + [91.0, 100.0, 111.0, 100.0, 91.0, 126.0, 126.0, 100.0]
    closes = list(opens)
    dates = [ts.strftime("%Y-%m-%d") for ts in pd.bdate_range("2025-09-01", periods=len(opens))]
    assert len(dates) == 60

    class FakeGrid(StrategyLabService):
        def __init__(self):
            pass

        def _load_etf_bars(self, symbols, years):
            idx = [str(d) for d in dates]
            return {
                "dates": idx,
                "open": pd.DataFrame({"sh.510300": opens}, index=idx).astype(float),
                "close": pd.DataFrame({"sh.510300": closes}, index=idx).astype(float),
                "payloads": {"sh.510300": {"is_demo": True}},
            }

        def _etf_sources(self, payloads):
            return {
                "is_demo": True,
                "source_label": "演示数据（合成）",
                "sources": {},
                "source_labels": {},
            }

    res = FakeGrid()._run_grid("sh.510300", 10.0, 5, 0.5, 0.0, 1)
    assert res["strategy"]["id"] == "grid"
    trades = res["grid_trades"]
    # One grid step per day max; multi-band gap (100 -> 126 = band +2) sells on day 7
    # and catches up the second sell on day 8 while price stays in band +2.
    assert [(t["date"], t["side"], t["price"]) for t in trades] == [
        (dates[52], "buy", 91.0),
        (dates[53], "sell", 100.0),
        (dates[54], "sell", 111.0),
        (dates[55], "buy", 100.0),
        (dates[56], "buy", 91.0),
        (dates[57], "sell", 126.0),
        (dates[58], "sell", 126.0),
        (dates[59], "buy", 100.0),
    ]
    grid = res["grid"]
    assert grid["buy_count"] == 4 and grid["sell_count"] == 4 and grid["trade_count"] == 8
    expected_units = 0.005 + 0.1 / 91.0 * 2 + 0.1 / 100.0 * 2 - 0.004
    expected_cash = 0.5 - 4 * 0.1 + 0.001 * 100 + 0.001 * 111 + 0.001 * 126 * 2
    assert abs(grid["final_units"] - expected_units) < 1e-6
    assert abs(grid["final_cash"] - expected_cash) < 1e-3
    assert res["n_periods"] == 8
    assert res["dates"] == dates
    assert len(res["equity"]) == len(dates) == len(res["benchmark_equity"])
    assert res["metrics"]["total_return"] is not None
    rows = res["cost_sensitivity"]["rows"]
    assert [r["cost_bps"] for r in rows] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    assert rows[0]["total_return"] >= rows[-1]["total_return"] - 1e-9
    assert res["validation"]["available"] is False and "网格" in res["validation"]["message"]


def test_strategy_grid_demo(client):
    meta = client.get("/api/lab/strategies").json()
    assert "grid" in [s["id"] for s in meta["strategies"]]
    assert any("网格" in note for note in meta["notes"])
    payload = {
        "strategy": "grid",
        "grid_symbol": "sh.510300",
        "grid_step_pct": 5,
        "grid_levels": 8,
        "base_fraction": 0.5,
        "years": 2,
        "cost_bps": 10,
    }
    run = client.post("/api/lab/strategies/run", json=payload)
    assert run.status_code == 200, run.text
    body = run.json()
    assert body["strategy"]["id"] == "grid" and body["is_demo"] is True
    grid = body["grid"]
    assert grid["reference_price"] > 0
    assert grid["upper_bound"] > grid["reference_price"] > grid["lower_bound"]
    assert grid["trade_count"] == body["n_periods"] == len(body["grid_trades"])
    assert grid["buy_count"] + grid["sell_count"] == grid["trade_count"]
    assert 0.0 <= grid["final_position_pct"] <= 1.0
    assert grid["final_cash"] >= -1e-9
    assert body["params"]["grid_step_pct"] == 5.0
    assert body["params"]["grid_levels"] == 8 and body["params"]["base_fraction"] == 0.5
    assert len(body["dates"]) == len(body["equity"]) == len(body["benchmark_equity"]) == len(body["drawdown"])
    assert abs(body["equity"][-1] - (1.0 + body["metrics"]["total_return"])) < 0.01
    rows = body["cost_sensitivity"]["rows"]
    assert [r["cost_bps"] for r in rows] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    assert rows[0]["final_value"] >= rows[-1]["final_value"] - 1e-9
    assert body["validation"]["available"] is False and "网格" in body["validation"]["message"]
    joined = " ".join(body["caveats"] + body["notes"])
    assert "开盘价" in joined and "不构成投资建议" in joined
    assert "不是稳赚" in joined or "并非稳赚" in joined
    for trade in body["grid_trades"]:
        assert trade["side"] in ("buy", "sell") and trade["price"] > 0
        assert -8 <= trade["band_after"] <= 8
    assert body["data"]["price_adjust"] == "qfq" and body["data"]["data_version"].startswith("grid:")
    # Invalid params.
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "grid_symbol": "sh.999999"}).status_code
        == 400
    )
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "grid_step_pct": 1.0}).status_code
        == 422
    )
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "grid_levels": 2}).status_code == 422
    )
    assert (
        client.post("/api/lab/strategies/run", json={**payload, "base_fraction": 0.9}).status_code
        == 422
    )
    saved = client.post(
        "/api/lab/experiments/strategy",
        json={**payload, "title": "网格实验", "note": "5% 步长 8 格"},
    )
    assert saved.status_code == 200, saved.text
    sm = saved.json()
    assert sm["summary"]["strategy_id"] == "grid"
    assert sm["summary"]["grid"]["trade_count"] == grid["trade_count"]
    detail = client.get(f"/api/lab/experiments/{sm['id']}").json()
    assert detail["request"]["grid_step_pct"] == 5.0 and detail["request"]["grid_levels"] == 8
    md = detail["markdown"]
    assert "规则化网格" in md and "## 策略 vs 基准" in md and "## 网格成交明细" in md
    assert "## 成本敏感性" in md and "不构成投资建议" in md
    assert client.delete(f"/api/lab/experiments/{sm['id']}").status_code == 200


def test_strategy_experiment_archive_demo(client):
    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"
    saved = client.post(
        "/api/lab/experiments/strategy",
        json={
            "strategy": "rebalance",
            "preset": "60_20_20",
            "rebalance_days": 20,
            "cost_bps": 10,
            "years": 1,
            "title": "策略档案测试",
            "note": "再平衡与成本敏感性",
        },
    )
    assert saved.status_code == 200, saved.text
    meta = saved.json()
    exp_id = meta["id"]
    assert meta["kind"] == "strategy" and meta["title"] == "策略档案测试"
    summary = meta["summary"]
    assert summary["strategy_id"] == "rebalance" and summary["is_demo"] is True
    assert summary["annualized_return"] is not None and summary["benchmark_label"]
    assert [row["cost_bps"] for row in summary["cost_sensitivity"]["rows"]] == [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
    listing = client.get("/api/lab/experiments", params={"kind": "strategy"})
    assert listing.status_code == 200
    assert listing.json()["total"] == 1 and listing.json()["items"][0]["id"] == exp_id
    detail = client.get(f"/api/lab/experiments/{exp_id}")
    assert detail.status_code == 200
    record = detail.json()
    assert record["kind"] == "strategy" and record["result"]["strategy"]["id"] == "rebalance"
    markdown = record["markdown"]
    assert "# 策略档案测试" in markdown
    assert "策略 vs 基准" in markdown and "成本敏感性" in markdown
    assert "不构成投资建议" in markdown and "再平衡" in markdown
    md = client.get(f"/api/lab/experiments/{exp_id}/markdown")
    assert md.status_code == 200 and "策略 vs 基准" in md.json()["markdown"]
    assert client.delete(f"/api/lab/experiments/{exp_id}").status_code == 200
    assert client.get("/api/lab/experiments", params={"kind": "strategy"}).json()["total"] == 0


def test_pit_financial_asof_unit():
    import numpy as np
    import pandas as pd
    from tradegame_backend.errors import ServiceError
    from tradegame_backend.research.factors import compute_factor_frame, prepare_matrices

    dates = [d.strftime("%Y-%m-%d") for d in pd.bdate_range("2026-01-05", "2026-06-30")]
    rows = []
    for day in dates:
        for symbol in ("sh.600001", "sh.600002"):
            rows.append(
                {
                    "date": day,
                    "symbol": symbol,
                    "open": 10.0,
                    "high": 10.2,
                    "low": 9.8,
                    "close": 10.0,
                    "volume": 1e6,
                    "amount": 1e7,
                    "turn": 1.0,
                    "pct_chg": 0.0,
                    "trade_status": 1,
                    "is_st": 0,
                    "limit_up": False,
                    "limit_down": False,
                }
            )
    matrices = prepare_matrices(pd.DataFrame(rows))
    financials = pd.DataFrame(
        [
            {
                "symbol": "sh.600001", "pub_date": "2026-03-02", "stat_date": "2025-12-31",
                "eps_ttm": 2.0, "net_profit": 2e9, "roe_avg": 0.20, "total_share": 1e9,
                "yoy_ni": 0.15, "is_annual": True,
            },
            {
                "symbol": "sh.600001", "pub_date": "2026-05-04", "stat_date": "2026-03-31",
                "eps_ttm": 3.0, "net_profit": 3e9, "roe_avg": 0.05, "total_share": 1e9,
                "yoy_ni": 0.30, "is_annual": False,
            },
            {
                "symbol": "sh.600002", "pub_date": "2026-02-10", "stat_date": "2025-12-31",
                "eps_ttm": 1.0, "net_profit": 1e9, "roe_avg": 0.10, "total_share": 2e9,
                "yoy_ni": -0.10, "is_annual": True,
            },
        ]
    )
    with pytest.raises(ServiceError):
        compute_factor_frame("ep_ttm", matrices, None)

    ep = compute_factor_frame("ep_ttm", matrices, financials)
    before = "2026-01-20"
    feb = dates[dates.index("2026-02-10") + 3]
    mar = dates[dates.index("2026-03-02") + 2]
    may = dates[dates.index("2026-05-04") + 2]
    assert np.isnan(ep.loc[before, "sh.600001"]) and np.isnan(ep.loc[before, "sh.600002"])
    assert np.isnan(ep.loc[feb, "sh.600001"]) and abs(ep.loc[feb, "sh.600002"] - 0.1) < 1e-12
    assert abs(ep.loc[mar, "sh.600001"] - 0.2) < 1e-12 and abs(ep.loc[mar, "sh.600002"] - 0.1) < 1e-12
    assert abs(ep.loc[may, "sh.600001"] - 0.3) < 1e-12 and np.isnan(ep.loc[feb, "sh.600001"])

    bp = compute_factor_frame("bp", matrices, financials)
    assert np.isnan(bp.loc["2026-01-20", "sh.600001"])
    assert abs(bp.loc[mar, "sh.600001"] - 1.0) < 1e-12
    assert abs(bp.loc[may, "sh.600001"] - 6.0) < 1e-12
    assert abs(bp.loc[feb, "sh.600002"] - 0.5) < 1e-12

    roe = compute_factor_frame("roe_annual", matrices, financials)
    assert np.isnan(roe.loc["2026-01-20", "sh.600001"])
    assert abs(roe.loc[mar, "sh.600001"] - 0.20) < 1e-12
    assert abs(roe.loc[may, "sh.600001"] - 0.20) < 1e-12  # Q1 report does not overwrite annual ROE
    assert abs(roe.loc[feb, "sh.600002"] - 0.10) < 1e-12

    yoy = compute_factor_frame("np_yoy", matrices, financials)
    assert np.isnan(yoy.loc["2026-01-20", "sh.600001"])
    assert abs(yoy.loc[mar, "sh.600001"] - 0.15) < 1e-12
    assert abs(yoy.loc[may, "sh.600001"] - 0.30) < 1e-12
    assert abs(yoy.loc[feb, "sh.600002"] + 0.10) < 1e-12


def test_pit_financial_factors_demo(client):
    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200 and built.json()["state"] == "ready"

    idle = client.get("/api/lab/research/financials/status", params={"universe": "demo"}).json()
    assert idle["state"] == "idle"
    missing = client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "ep_ttm", "include_validation": False},
    )
    assert missing.status_code == 400
    assert "PIT 财务" in missing.json()["detail"] and "构建" in missing.json()["detail"]
    assert client.get(
        "/api/lab/research/financials/status", params={"universe": "nope"}
    ).status_code == 400
    assert client.post(
        "/api/lab/research/financials/build", json={"universe": "hs300_sample"}
    ).status_code == 400

    built_fin = client.post("/api/lab/research/financials/build", json={"universe": "demo"})
    assert built_fin.status_code == 200, built_fin.text
    fin_body = built_fin.json()
    assert fin_body["state"] == "ready"
    fin_meta = fin_body["meta"]
    assert fin_meta["is_demo"] is True and fin_meta["source"] == "demo"
    assert fin_meta["dataset_id"].startswith("fin_demo:") and fin_meta["symbols_covered"] >= 5
    assert fin_meta["rows"] >= fin_meta["symbols_covered"] * 4 and fin_meta["quarters"]
    assert any("pub_date" in item or "公告日" in item for item in fin_meta["caveats"])
    status = client.get("/api/lab/research/financials/status", params={"universe": "demo"}).json()
    assert status["state"] == "ready" and status["meta"]["dataset_id"] == fin_meta["dataset_id"]

    response = client.post(
        "/api/lab/factors/test",
        json={
            "universe": "demo",
            "factor": "ep_ttm",
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["factor"]["id"] == "ep_ttm" and body["factor"]["requires_financials"] is True
    assert body["financials"]["dataset_id"] == fin_meta["dataset_id"]
    assert body["financials"]["is_demo"] is True
    assert body["dataset"]["financial_dataset_id"] == fin_meta["dataset_id"]
    assert body["n_periods"] >= 3 and len(body["groups"]["list"]) == 5
    assert any("pub_date" in item or "公告日" in item for item in body["caveats"])
    assert body["validation"]["grid"] == [5, 10, 20, 60]
    assert body["validation"]["holdout"]["trial_count"] == 4

    for factor_id in ("bp", "roe_annual", "np_yoy"):
        other = client.post(
            "/api/lab/factors/test",
            json={
                "universe": "demo",
                "factor": factor_id,
                "rebalance_days": 20,
                "groups": 5,
                "cost_bps": 10,
                "include_validation": False,
            },
        )
        assert other.status_code == 200, (factor_id, other.text[:300])
        payload = other.json()
        assert payload["factor"]["id"] == factor_id and payload["factor"]["requires_financials"] is True
        assert payload["n_periods"] >= 3 and payload["validation"] is None
        assert payload["financials"]["dataset_id"] == fin_meta["dataset_id"]
        assert any("pub_date" in item or "公告日" in item for item in payload["caveats"])

    # Factor-top strategy also accepts PIT financial factors once financials exist.
    strategy = client.post(
        "/api/lab/strategies/run",
        json={
            "strategy": "factor_top",
            "universe": "demo",
            "factor": "roe_annual",
            "rebalance_days": 20,
            "cost_bps": 10,
        },
    )
    assert strategy.status_code == 200, strategy.text
    strat_body = strategy.json()
    assert strat_body["factor_info"]["id"] == "roe_annual"
    assert any("pub_date" in item or "公告日" in item for item in strat_body["caveats"])


def test_research_dataset_and_factor_endpoint_demo(client):
    overview = client.get("/api/lab/factors")
    assert overview.status_code == 200
    meta = overview.json()
    assert meta["demo_mode"] is True
    factor_ids = [item["id"] for item in meta["factors"]]
    assert factor_ids == [
        "mom_60_5", "rev_20", "rev_5", "vol_20", "turn_20", "amt_20",
        "ep_ttm", "bp", "roe_annual", "np_yoy",
    ]
    by_id = {item["id"]: item for item in meta["factors"]}
    assert all(not by_id[fid]["requires_financials"] for fid in factor_ids[:6])
    assert all(by_id[fid]["requires_financials"] for fid in factor_ids[6:])
    assert {item["id"] for item in meta["universes"]} == {"hs300", "zz500", "hs300_sample", "demo"}
    assert all(item["formula"] and item["summary"] for item in meta["factors"])

    idle = client.get("/api/lab/research/dataset/status", params={"universe": "demo"}).json()
    assert idle["state"] == "idle"
    assert client.post(
        "/api/lab/research/dataset/build", json={"universe": "nope", "years": 1}
    ).status_code == 400

    built = client.post("/api/lab/research/dataset/build", json={"universe": "demo", "years": 1})
    assert built.status_code == 200, built.text
    build_body = built.json()
    assert build_body["state"] == "ready"
    dataset = build_body["meta"]
    assert dataset["is_demo"] is True and dataset["source"] == "demo"
    assert dataset["actual_size"] >= 5 and dataset["trade_days"] > 240
    assert len(dataset["membership"]) >= 2 and dataset["dataset_id"].startswith("demo:demo")
    status = client.get("/api/lab/research/dataset/status", params={"universe": "demo"}).json()
    assert status["state"] == "ready" and status["meta"]["dataset_id"] == dataset["dataset_id"]

    response = client.post(
        "/api/lab/factors/test",
        json={
            "universe": "demo",
            "factor": "mom_60_5",
            "rebalance_days": 20,
            "groups": 5,
            "cost_bps": 10.0,
            "risk_free_rate": 0.02,
        },
    )
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["factor"]["id"] == "mom_60_5" and body["factor"]["formula"]
    assert body["dataset"]["is_demo"] is True and body["is_demo"] is True
    assert body["params"] == {
        "rebalance_days": 20,
        "groups": 5,
        "cost_bps": 10.0,
        "risk_free_rate": 0.02,
        "neutralize": [],
    }
    periods = body["n_periods"]
    assert periods >= 5 and len(body["periods"]) == periods
    ic = body["ic"]
    assert {"mean", "std", "icir", "t_stat", "positive_ratio", "n_periods"} <= set(ic)
    assert ic["n_periods"] <= periods
    assert ic["icir_formula"]
    assert len(body["groups"]["list"]) == 5
    assert len(body["groups"]["dates"]) == periods + 1
    for group in body["groups"]["list"]:
        assert len(group["series"]) == periods + 1 and group["series"][0] == 1.0
        assert {"annualized_return", "annualized_vol", "max_drawdown"} <= set(group["metrics"])
    ls = body["long_short"]
    assert len(ls["gross"]) == len(ls["net"]) == periods + 1
    assert {"metrics_gross", "metrics_net"} <= set(ls)
    assert len(body["turnover"]["periods"]) == periods
    period = body["periods"][0]
    assert {
        "signal_date", "entry_date", "exit_date", "n", "rank_ic",
        "top_return_gross", "top_return_net", "bottom_return_gross",
        "bottom_return_net", "long_short_gross", "long_short_net",
        "top_turnover", "long_short_turnover",
    } <= set(period)
    assert period["entry_date"] > period["signal_date"] and period["exit_date"] >= period["entry_date"]
    assert body["by_year"] and body["by_year"][0]["periods"] >= 1
    assert any("演示" in item for item in body["caveats"])
    assert any("不构成投资建议" in item for item in body["caveats"])
    assert body["dataset_caveats"]

    validation = body["validation"]
    assert validation is not None and validation["enabled"] is True
    assert validation["grid"] == [5, 10, 20, 60]
    assert validation["holdout"]["trial_count"] == 4
    assert len(validation["holdout"]["trials"]) == 4
    assert validation["holdout"]["selection_metric"]
    assert isinstance(validation["walk_forward"]["fold_details"], list)
    assert validation["walk_forward"]["folds"] == 3
    assert validation["notes"]

    no_validation = client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "mom_60_5", "include_validation": False},
    )
    assert no_validation.status_code == 200 and no_validation.json()["validation"] is None
    assert client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "mom_60_5", "oos_fraction": 0.9},
    ).status_code == 422
    assert client.post(
        "/api/lab/factors/test",
        json={"universe": "demo", "factor": "mom_60_5", "walk_forward_folds": 1},
    ).status_code == 422

    # Other demo-mode factors also run end-to-end.
    for factor_id in ("rev_20", "vol_20", "turn_20", "amt_20", "rev_5"):
        other = client.post(
            "/api/lab/factors/test",
            json={"universe": "demo", "factor": factor_id, "rebalance_days": 20, "groups": 5, "cost_bps": 0},
        )
        assert other.status_code == 200, (factor_id, other.text[:200])
        assert other.json()["factor"]["id"] == factor_id

    # Error handling
    assert client.post(
        "/api/lab/factors/test", json={"universe": "demo", "factor": "unknown"}
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/test", json={"universe": "hs300_sample", "factor": "mom_60_5"}
    ).status_code == 404
    assert client.post(
        "/api/lab/factors/test", json={"universe": "demo", "factor": "mom_60_5", "rebalance_days": 7}
    ).status_code == 400
    assert client.post(
        "/api/lab/factors/test", json={"universe": "demo", "factor": "mom_60_5", "groups": 2}
    ).status_code == 422
    assert client.post(
        "/api/lab/factors/test", json={"universe": "demo", "factor": "mom_60_5", "cost_bps": 500}
    ).status_code == 422


def test_backtest_dual_ma(client):
    payload = {
        "symbol": "sh.510300",
        "range": "3y",
        "fast_window": 20,
        "slow_window": 60,
        "initial_capital": 100000,
    }
    response = client.post("/api/lab/backtest", json=payload)
    assert response.status_code == 200, response.text
    body = response.json()
    assert body["strategy"]["id"] == "dual_ma"
    assert body["is_demo"] is True
    assert body["range"] == "3y"
    assert body["bars_count"] == len(body["dates"]) > 500
    correct = body["correct"]
    assert len(correct["equity"]) == body["bars_count"]
    assert len(correct["drawdown"]) == body["bars_count"]
    assert correct["label"].startswith("正确口径")
    metrics = correct["metrics"]
    expected_total = round(correct["equity"][-1] / payload["initial_capital"] - 1, 4)
    assert metrics["total_return"] == pytest.approx(expected_total, abs=1e-4)
    assert metrics["max_drawdown"] <= 0
    assert metrics["exposure"] >= 0
    assert metrics["trade_count"] == len(correct["trades"])
    assert metrics["total_fees"] >= 0
    sides = [trade["side"] for trade in correct["trades"]]
    for previous, current in zip(sides, sides[1:]):
        assert previous != current
    for trade in correct["trades"]:
        assert trade["shares"] > 0 and trade["shares"] % 100 == 0
        assert trade["price"] > 0
        assert trade["fee_total"] >= 0
        if trade["side"] == "sell":
            assert trade["pnl"] is not None and trade["return_ratio"] is not None
            assert trade["stamp_duty"] == 0  # ETF sells are exempt in this model
        else:
            assert trade["stamp_duty"] == 0

    benchmark = body["benchmark"]
    assert len(benchmark["equity"]) == body["bars_count"]
    assert benchmark["equity"][0] == pytest.approx(payload["initial_capital"])
    assert benchmark["metrics"]["trade_count"] == 1

    mistake = body["mistake"]
    assert mistake is not None
    assert mistake["label"].startswith("错误示范")
    assert mistake["metrics"]["total_fees"] == 0
    assert len(mistake["equity"]) == body["bars_count"]

    again = client.post("/api/lab/backtest", json=payload)
    assert again.status_code == 200
    assert again.json()["correct"]["metrics"] == metrics

    no_mistake = client.post(
        "/api/lab/backtest",
        json={**payload, "include_mistake_comparison": False},
    )
    assert no_mistake.status_code == 200
    assert no_mistake.json()["mistake"] is None


def test_backtest_validation_errors(client):
    base = {"symbol": "sh.510300", "range": "3y", "fast_window": 20, "slow_window": 60}

    wrong_windows = client.post("/api/lab/backtest", json={**base, "fast_window": 60, "slow_window": 20})
    assert wrong_windows.status_code == 400
    assert "慢线" in wrong_windows.json()["detail"]

    index_symbol = client.post("/api/lab/backtest", json={**base, "symbol": "sh.000300"})
    assert index_symbol.status_code == 400
    assert "股票与 ETF" in index_symbol.json()["detail"]

    fund_symbol = client.post("/api/lab/backtest", json={**base, "symbol": "fund.110022"})
    assert fund_symbol.status_code == 400

    poor = client.post(
        "/api/lab/backtest",
        json={**base, "symbol": "sh.600519", "initial_capital": 10000},
    )
    assert poor.status_code == 400
    assert "初始资金不足" in poor.json()["detail"]

    short_range = client.post("/api/lab/backtest", json={**base, "range": "1m"})
    assert short_range.status_code == 400
    assert "数据不足" in short_range.json()["detail"]

    missing = client.post("/api/lab/backtest", json={**base, "symbol": "sh.999999"})
    assert missing.status_code == 404

    invalid_schema = client.post(
        "/api/lab/backtest",
        json={**base, "initial_capital": 100},
    )
    assert invalid_schema.status_code == 422


def test_situation_endpoints_demo(client):
    status = client.get("/api/market/status")
    assert status.status_code == 200
    assert {"phase", "label", "is_trading", "trade_date"} <= set(status.json())

    strip = client.get("/api/market/index-strip")
    assert strip.status_code == 200
    body = strip.json()
    assert body["is_demo"] is True
    assert body["source"] == "demo"
    assert len(body["items"]) == 8
    assert {"symbol", "name", "price", "pct_chg", "amount"} <= set(body["items"][0])

    intraday = client.get("/api/market/intraday/sh.000001")
    assert intraday.status_code == 200
    data = intraday.json()
    assert data["is_demo"] is True
    assert len(data["points"]) == 242
    assert data["points"][0]["time"] == "09:30"
    assert data["points"][-1]["time"] == "15:00"
    assert data["points"][0]["avg_price"] > 0
    assert data["price"] > 0

    assert client.get("/api/market/intraday/sh.510300").status_code == 200
    assert client.get("/api/market/intraday/sh.999999").status_code == 404
    assert client.get("/api/market/intraday/fund.110022").status_code == 400

    breadth = client.get("/api/market/breadth")
    assert breadth.status_code == 200
    b = breadth.json()
    assert b["is_demo"] is True
    assert b["up"] + b["down"] + b["flat"] > 0
    assert 0 <= b["temperature"]["score"] <= 100
    assert "不含社区" in b["temperature"]["note"]
    assert b["limit_up"] >= 0 and b["limit_down"] >= 0

    for kind in ("industry", "concept", "region"):
        sectors = client.get("/api/market/sectors", params={"kind": kind, "limit": 12})
        assert sectors.status_code == 200
        items = sectors.json()["items"]
        assert 1 <= len(items) <= 12
        assert items[0]["lead_stock"]["symbol"].count(".") == 1
    assert client.get("/api/market/sectors", params={"kind": "style"}).status_code == 400

    sector = client.get("/api/market/sector/BK9000")
    assert sector.status_code == 200
    assert sector.json()["members"]
    assert client.get("/api/market/sector/bad-code").status_code == 400

    for metric in ("speed", "change_5m", "amount"):
        movers = client.get("/api/market/movers", params={"metric": metric, "limit": 10})
        assert movers.status_code == 200
        assert len(movers.json()["items"]) == 10
    assert client.get("/api/market/movers", params={"metric": "nope"}).status_code == 400

    flow = client.get("/api/market/moneyflow", params={"limit": 5})
    assert flow.status_code == 200
    assert len(flow.json()["inflow"]) == 5 and len(flow.json()["outflow"]) == 5

    news = client.get("/api/market/news", params={"limit": 12})
    assert news.status_code == 200
    assert len(news.json()["items"]) == 12
    assert news.json()["is_demo"] is True

    ann = client.get("/api/market/announcements", params={"symbols": "sh.600519,sh.510300,sh.000300"})
    assert ann.status_code == 200
    assert ann.json()["codes"] == ["600519"]
    assert ann.json()["items"]

    ann_etf = client.get("/api/market/announcements", params={"symbols": "sh.510300"})
    assert ann_etf.status_code == 200
    assert ann_etf.json()["items"] == []
    assert "note" in ann_etf.json()

    watchlist = client.get("/api/watchlist")
    assert watchlist.status_code == 200
    w = watchlist.json()
    assert w["is_demo"] is True
    assert len(w["items"]) == 5
    item = w["items"][0]
    assert item["price"] is not None and len(item["spark"]) > 0
    assert item["is_demo"] is True


def test_sector_stats_helper():
    from tradegame_backend.situation import SituationService

    members = [
        {"symbol": "sh.600519", "code": "600519", "name": "贵州茅台", "pct_chg": 2.5, "amount": 5e9},
        {"symbol": "sz.000858", "code": "000858", "name": "五粮液", "pct_chg": -1.2, "amount": 1.5e9},
        {"symbol": "sh.600809", "code": "600809", "name": "山西汾酒", "pct_chg": 0.0, "amount": 1e9},
        {"symbol": "sz.000568", "code": "000568", "name": "泸州老窖", "pct_chg": None, "amount": None},
    ]
    full = SituationService.sector_stats(members, total=4)
    assert full["up"] == 1 and full["down"] == 1 and full["flat"] == 2
    assert full["avg_pct"] == round((2.5 - 1.2 + 0.0) / 3, 2)
    assert full["amount_total"] == 7.5e9
    assert full["partial"] is False and "全部 4 只" in full["basis"]
    partial = SituationService.sector_stats(members[:2], total=24)
    assert partial["partial"] is True and "前 2 只" in partial["basis"] and "24" in partial["basis"]
    unknown = SituationService.sector_stats(members[:2])
    assert unknown["partial"] is True and "展示的 2 只" in unknown["basis"]
    empty = SituationService.sector_stats([])
    assert empty["up"] == 0 and empty["avg_pct"] is None and empty["amount_total"] is None


def test_sector_detail_demo_stats(client):
    industry = client.get("/api/market/sector/new_zzhy")
    assert industry.status_code == 200
    body = industry.json()
    assert body["is_demo"] is True
    members = body["members"]
    assert len(members) > 0
    stats = body["stats"]
    assert stats["up"] + stats["down"] + stats["flat"] == len(members)
    assert "展示的" in stats["basis"] and stats["partial"] is True
    assert body["members_partial"] is True
    assert body["lead_stock"] and body["lead_stock"]["symbol"] == members[0]["symbol"]
    board = client.get("/api/market/sector/BK1509")
    assert board.status_code == 200
    enriched = board.json()
    assert enriched["stats"]["up"] + enriched["stats"]["down"] + enriched["stats"]["flat"] == len(enriched["members"])
    assert enriched["lead_stock"] is not None
    assert client.get("/api/market/sector/bad-code").status_code == 400


def test_financial_medians_helper():
    from tradegame_backend.situation import SituationService

    items = [
        {"revenue_yoy": 10.0, "net_profit_yoy": -5.0, "roe": 20.0, "gross_margin": 50.0, "net_margin": 30.0, "debt_ratio": 40.0},
        {"revenue_yoy": 30.0, "net_profit_yoy": 15.0, "roe": None, "gross_margin": 70.0, "net_margin": 40.0, "debt_ratio": 20.0},
        {"revenue_yoy": 20.0, "net_profit_yoy": None, "roe": 10.0, "gross_margin": None, "net_margin": 35.0, "debt_ratio": 60.0},
    ]
    medians, samples = SituationService.financial_medians(items)
    assert medians["revenue_yoy"] == 20.0 and samples["revenue_yoy"] == 3
    assert medians["net_profit_yoy"] == 5.0 and samples["net_profit_yoy"] == 2
    assert medians["roe"] == 15.0 and samples["roe"] == 2
    assert medians["gross_margin"] == 60.0 and samples["gross_margin"] == 2
    assert medians["net_margin"] == 35.0 and samples["net_margin"] == 3
    assert medians["debt_ratio"] == 40.0 and samples["debt_ratio"] == 3
    empty_medians, empty_samples = SituationService.financial_medians([{"roe": None}])
    assert empty_medians["roe"] is None and empty_samples["roe"] == 0


def test_sector_fundamentals_demo(client):
    response = client.get("/api/market/sector/new_zzhy/fundamentals")
    assert response.status_code == 200
    body = response.json()
    assert body["is_demo"] is True and body["source"] == "demo"
    assert body["requested"] == 10 and body["selected"] == 10
    items, skipped = body["items"], body["skipped"]
    assert len(items) + len(skipped) == 10
    assert len(items) >= 1
    first = items[0]
    assert {
        "symbol", "code", "name", "pct_chg", "report_name", "report_date", "notice_date",
        "revenue", "revenue_yoy", "net_profit", "net_profit_yoy", "deducted_profit",
        "roe", "gross_margin", "net_margin", "debt_ratio", "eps", "bps", "ocf_per_share",
        "source", "source_label", "is_demo", "stale",
    } <= set(first)
    assert first["report_name"] and first["notice_date"] and first["revenue"] > 0
    assert body["medians"]["roe"] is not None and body["median_samples"]["roe"] >= 1
    assert body["period_mixed"] is False and body["report_periods"] == ["2026三季报"]
    assert "前 10 只" in body["basis"] and body["partial"] is True
    assert "选择偏差" in body["note"] and "累计口径" in body["note"]
    for skipped_item in skipped:
        assert skipped_item["symbol"] and "仅支持沪深 A 股股票" in skipped_item["reason"]
    small = client.get("/api/market/sector/new_zzhy/fundamentals", params={"limit": 3}).json()
    assert small["selected"] == 3 and len(small["items"]) + len(small["skipped"]) == 3
    assert "前 3 只" in small["basis"]
    clamped = client.get("/api/market/sector/new_zzhy/fundamentals", params={"limit": 0}).json()
    assert clamped["selected"] == 1
    assert client.get("/api/market/sector/bad-code/fundamentals").status_code == 400


def test_dynamic_instrument_resolution_demo(client):
    detail = client.get("/api/instruments/sh.600000")
    assert detail.status_code == 200
    body = detail.json()
    assert body["symbol"] == "sh.600000"
    assert body["type"] == "stock"
    kline = client.get("/api/instruments/sh.600000/kline", params={"range": "1y"})
    assert kline.status_code == 200
    assert kline.json()["bars"]

    # Hong Kong stocks resolve dynamically too (demo fallback offline).
    hk = client.get("/api/instruments/hk.06682")
    assert hk.status_code == 200
    hk_body = hk.json()
    assert hk_body["asset_class"] == "港股"
    assert hk_body["currency"] == "HKD"
    assert hk_body["exchange"] == "港交所"
    assert hk_body["quote"]["is_demo"] is True
    hk_kline = client.get("/api/instruments/hk.06682/kline", params={"range": "1y", "adjust": "hfq"})
    assert hk_kline.status_code == 200
    assert hk_kline.json()["is_demo"] is True and hk_kline.json()["bars"]
    # HK backtest is rejected with an explicit reason (different cost/T+0 rules).
    hk_bt = client.post(
        "/api/lab/backtest",
        json={"symbol": "hk.06682", "range": "3y", "fast_window": 20, "slow_window": 60},
    )
    assert hk_bt.status_code == 400
    assert "港股" in hk_bt.json()["detail"]
    hk_lab = client.post("/api/lab/compare", json={"symbols": ["hk.06682", "sh.510300"], "range": "1y"})
    assert hk_lab.status_code == 400
    assert "港股" in hk_lab.json()["detail"]
    # unsupported HK RMB dual counter
    assert client.get("/api/instruments/hk.89988").status_code == 404


def test_tape_endpoint_demo(client):
    response = client.get("/api/market/tape/sh.600519")
    assert response.status_code == 200
    tape = response.json()
    assert tape["is_demo"] is True and tape["source"] == "demo"
    assert tape["book_supported"] is True and tape["trades_supported"] is True
    assert tape["volume_unit"] == "手" and tape["currency"] == "CNY"
    assert len(tape["bids"]) == 5 and len(tape["asks"]) == 5
    assert tape["bids"][0]["price"] < tape["asks"][0]["price"]
    assert all(level["volume"] > 0 for level in tape["bids"] + tape["asks"])
    assert tape["trade_count"] == 40 and len(tape["trades"]) == 40
    times = [trade["time"] for trade in tape["trades"]]
    assert times == sorted(times, reverse=True)
    first_trade = tape["trades"][0]
    assert first_trade["side"] in {"buy", "sell", "neutral"}
    assert first_trade["amount"] > 0 and first_trade["price"] > 0
    assert tape["trade_date"] and tape["as_of"]

    limited = client.get("/api/market/tape/sh.600519", params={"limit": 10}).json()
    assert limited["trade_count"] == 10 and len(limited["trades"]) == 10

    index_tape = client.get("/api/market/tape/sh.000300").json()
    assert index_tape["book_supported"] is False
    assert index_tape["bids"] == [] and index_tape["asks"] == [] and index_tape["trades"] == []
    assert "指数" in index_tape["note"]

    hk_tape = client.get("/api/market/tape/hk.06682").json()
    assert hk_tape["book_supported"] is False and hk_tape["currency"] == "HKD"
    assert "港股" in hk_tape["note"]

    assert client.get("/api/market/tape/sh.999999").status_code == 404
    assert client.get("/api/market/tape/fund.110022").status_code == 400


def test_disclosures_endpoint_demo(client):
    response = client.get("/api/instruments/sh.600519/disclosures")
    assert response.status_code == 200
    body = response.json()
    assert body["symbol"] == "sh.600519" and body["name"] == "贵州茅台"
    assert body["is_demo"] is True and body["source"] == "eastmoney+sina"
    ann = body["announcements"]
    assert ann["is_demo"] is True and ann["count"] == len(ann["items"]) == 15
    first = ann["items"][0]
    assert {"id", "title", "published_at", "url", "category", "stocks"} <= set(first)
    assert {"importance", "importance_reason", "importance_rule"} <= set(first)
    assert ann["has_more"] is True and ann["next_offset"] == 15 and ann["page_size"] == 15
    assert 0 < ann["high_count"] < ann["count"]
    assert "关键词" in ann["importance_note"]
    news = body["news"]
    assert news["is_demo"] is True and news["scanned"] > 0
    assert "贵州茅台" in news["keywords"] and "600519" in news["keywords"]
    assert news["matched_count"] == len(news["items"]) <= 15
    assert news["has_more"] is False and news["next_offset"] is None
    assert all({"importance", "importance_reason", "importance_rule"} <= set(item) for item in news["items"])
    assert news["note"] and body["trade_date"]

    limited = client.get("/api/instruments/sh.600519/disclosures", params={"limit": 2}).json()
    assert limited["announcements"]["count"] <= 2
    assert limited["news"]["matched_count"] <= 2
    assert limited["announcements"]["page_size"] == 2 and limited["announcements"]["next_offset"] == 2
    assert limited["reports"]["page_size"] == 2 and limited["reports"]["has_more"] is True and limited["reports"]["next_offset"] == 2

    index_body = client.get("/api/instruments/sh.000300/disclosures").json()
    assert index_body["announcements"]["items"] == []
    assert "不查询" in index_body["announcements"]["note"] or "公告" in index_body["announcements"]["note"]
    hk_body = client.get("/api/instruments/hk.06682/disclosures").json()
    assert hk_body["announcements"]["items"] == [] and hk_body["currency"] == "HKD"
    assert "港股" in hk_body["news"]["note"]
    reports = body["reports"]
    assert reports["is_demo"] is True and reports["count"] == len(reports["items"]) > 0
    first_report = reports["items"][0]
    assert {"id", "title", "org", "published_at", "rating", "eps_this", "pe_this", "url"} <= set(first_report)
    assert {"importance", "importance_reason", "importance_rule"} <= set(first_report)
    assert first_report["importance"] == "high" and reports["high_count"] > 0
    assert "评级" in reports["importance_note"]
    assert index_body["reports"]["items"] == [] and "研报" in index_body["reports"]["note"]
    assert hk_body["reports"]["items"] == []
    assert client.get("/api/instruments/sh.999999/disclosures").status_code == 404
    assert client.get("/api/instruments/fund.110022/disclosures").status_code == 400


def test_disclosure_importance_rules():
    from tradegame_backend.situation import SituationService

    cases = [
        ("贵州茅台:贵州茅台2026年年度报告", "high", "定期报告"),
        ("关于2026年度业绩预告的公告", "high", "业绩预告/快报"),
        ("2026年中期利润分配方案公告", "high", "利润分配/回购"),
        ("关于控股股东增持公司股份计划的公告", "high", "股东与股本"),
        ("关于重大资产重组进展的公告", "high", "资本运作/重组"),
        ("关于收到中国证监会立案告知书的公告", "high", "风险与监管"),
        ("关于签订日常经营重大合同的公告", "high", "重大合同/经营"),
        ("关于向特定对象发行股票预案的公告", "high", "再融资"),
        ("关于变更公司办公地址的公告", "normal", None),
        ("关于召开2026年第一次临时股东大会的通知", "normal", None),
        ("关于使用部分闲置募集资金进行现金管理的进展公告", "normal", None),
    ]
    for title, level, reason in cases:
        item = SituationService.classify_announcement({"title": title})
        assert item["importance"] == level and item["importance_reason"] == reason, title
        assert item["importance_rule"] == "keyword"
    assert SituationService.classify_news_item({"title": "央行宣布降准0.5个百分点"})["importance_reason"] == "宏观政策"
    assert SituationService.classify_news_item({"title": "某公司发布日常经营公告"})["importance"] == "normal"
    assert SituationService.classify_report({"rating": "买入"})["importance"] == "high"
    assert SituationService.classify_report({"rating": "增持"})["importance_reason"] == "评级偏积极"
    assert SituationService.classify_report({"rating": "中性"})["importance"] == "normal"
    assert SituationService.classify_report({"rating": None})["importance"] == "normal"


def test_disclosures_more_pagination_demo(client):
    initial = client.get("/api/instruments/sh.600519/disclosures").json()
    first_ids = {item["id"] for item in initial["announcements"]["items"]}
    assert len(first_ids) == 15
    more = client.get(
        "/api/instruments/sh.600519/disclosures/more",
        params={"section": "announcements", "offset": 15, "limit": 15},
    )
    assert more.status_code == 200
    body = more.json()
    assert body["section"] == "announcements" and body["offset"] == 15 and body["page"] == 2
    assert body["is_demo"] is True and body["count"] == len(body["items"]) == 3
    assert body["has_more"] is False and body["next_offset"] is None
    second_ids = {item["id"] for item in body["items"]}
    assert first_ids.isdisjoint(second_ids)
    assert all("importance" in item and "importance_rule" in item for item in body["items"])

    paged = client.get(
        "/api/instruments/sh.600519/disclosures/more",
        params={"section": "announcements", "offset": 2, "limit": 2},
    ).json()
    assert paged["count"] == 2 and paged["has_more"] is True and paged["next_offset"] == 4
    paged_next = client.get(
        "/api/instruments/sh.600519/disclosures/more",
        params={"section": "announcements", "offset": 4, "limit": 2},
    ).json()
    assert {item["id"] for item in paged["items"]}.isdisjoint({item["id"] for item in paged_next["items"]})
    assert client.get(
        "/api/instruments/sh.600519/disclosures/more",
        params={"section": "announcements", "offset": 3, "limit": 2},
    ).status_code == 400

    # Reports: initial limit=4 -> page size 4, load page 2 (remaining 2 demo items)
    limited = client.get("/api/instruments/sh.600519/disclosures", params={"limit": 4}).json()
    reports = limited["reports"]
    assert reports["count"] == 4 and reports["has_more"] is True and reports["next_offset"] == 4
    report_ids = {item["id"] for item in reports["items"]}
    more_reports = client.get(
        "/api/instruments/sh.600519/disclosures/more",
        params={"section": "reports", "offset": 4, "limit": 4},
    )
    assert more_reports.status_code == 200
    rb = more_reports.json()
    assert rb["section"] == "reports" and rb["is_demo"] is True and rb["count"] == 2
    assert rb["has_more"] is False and rb["next_offset"] is None
    assert report_ids.isdisjoint({item["id"] for item in rb["items"]})
    assert all({"importance", "importance_reason"} <= set(item) for item in rb["items"])

    # Unsupported section / symbols
    assert client.get(
        "/api/instruments/sh.600519/disclosures/more", params={"section": "news", "offset": 0, "limit": 15}
    ).status_code == 400
    assert client.get(
        "/api/instruments/sh.600519/disclosures/more", params={"section": "reports", "offset": -1, "limit": 4}
    ).status_code == 400
    index_more = client.get(
        "/api/instruments/sh.000300/disclosures/more", params={"section": "reports", "offset": 0, "limit": 15}
    ).json()
    assert index_more["items"] == [] and "研报仅支持" in index_more["note"] and index_more["is_demo"] is False
    etf_ann = client.get(
        "/api/instruments/sh.510300/disclosures/more", params={"section": "announcements", "offset": 0, "limit": 15}
    ).json()
    assert etf_ann["items"] == [] and "公告" in etf_ann["note"]
    assert client.get(
        "/api/instruments/sh.999999/disclosures/more", params={"section": "announcements", "offset": 0, "limit": 15}
    ).status_code == 404
    assert client.get(
        "/api/instruments/fund.110022/disclosures/more", params={"section": "announcements", "offset": 0, "limit": 15}
    ).status_code == 400


def test_fund_flow_endpoint_demo_and_windows(client):
    response = client.get("/api/instruments/sh.600519/fundflow")
    assert response.status_code == 200
    body = response.json()
    assert body["is_demo"] is True and body["source"] == "demo"
    assert body["symbol"] == "sh.600519" and body["currency"] == "CNY"
    days = body["days"]
    assert len(days) == 30
    dates = [day["date"] for day in days]
    assert dates == sorted(dates)
    last = days[-1]
    assert {
        "date",
        "main_net",
        "small_net",
        "medium_net",
        "large_net",
        "super_large_net",
        "main_ratio",
        "small_ratio",
        "medium_ratio",
        "large_ratio",
        "super_large_ratio",
        "close",
        "pct_chg",
    } <= set(last)
    assert abs(last["main_net"] - (last["super_large_net"] + last["large_net"])) < 0.05
    assert abs(last["main_net"] + last["medium_net"] + last["small_net"]) < 0.05
    windows = body["windows"]
    assert set(windows) == {"1", "3", "5", "10"}
    for key, n in (("1", 1), ("3", 3), ("5", 5), ("10", 10)):
        window = windows[key]
        assert window["days"] == n
        assert window["main_net"] == round(sum(day["main_net"] for day in days[-n:]), 2)
        assert window["start_date"] == days[-n]["date"] and window["end_date"] == days[-1]["date"]
    limited = client.get("/api/instruments/sh.600519/fundflow", params={"days": 10}).json()
    assert len(limited["days"]) == 10 and limited["windows"]["10"]["days"] == 10

    for unsupported in ("sh.000300", "sh.510300", "hk.06682", "bj.920097"):
        result = client.get(f"/api/instruments/{unsupported}/fundflow")
        assert result.status_code == 400 and "个股资金流" in result.json()["detail"], unsupported
    assert client.get("/api/instruments/sh.999999/fundflow").status_code == 404
    assert client.get("/api/instruments/fund.110022/fundflow").status_code == 400


def test_em_fund_flow_and_reports_parsing():
    from tradegame_backend.realtime import EastmoneyRealtimeProvider
    from tradegame_backend.situation import SituationService

    provider = EastmoneyRealtimeProvider()
    payload = {
        "rc": 0,
        "data": {
            "code": "600519",
            "name": "贵州茅台",
            "klines": [
                "2026-12-17,-1000.0,-50.0,1050.0,-900.0,-100.0,-1.10,-0.05,1.15,-0.99,-0.11,1510.0,1.00",
                "2026-12-18,-137194160.0,-98481.0,137292640.0,-148344848.0,11150688.0,-2.72,-0.00,2.72,-2.94,0.22,1516.44,2.02",
            ],
        },
    }
    provider._get_json = lambda url: payload  # type: ignore[method-assign]
    rows = provider.get_fund_flow("sh.600519", 5)
    assert len(rows) == 2 and rows[0]["date"] == "2026-12-17"
    last = rows[-1]
    assert last["main_net"] == -137194160.0 and last["medium_net"] == 137292640.0
    assert last["super_large_net"] == 11150688.0 and last["close"] == 1516.44 and last["pct_chg"] == 2.02
    assert last["super_large_ratio"] == 0.22
    windows = SituationService.flow_windows(rows)
    assert windows["1"]["main_net"] == -137194160.0
    assert windows["3"]["main_net"] == -137195160.0 and windows["3"]["days"] == 2
    for bad in ("hk.00700", "bj.920097"):
        try:
            provider.get_fund_flow(bad, 5)
            raise AssertionError("unsupported symbol should be rejected")
        except Exception as exc:  # noqa: BLE001
            assert "仅支持" in str(exc)

    class FakeResponse:
        def __init__(self, data: list) -> None:
            self._data = data

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return {"hits": len(self._data), "data": self._data}

    class FakeSession:
        def __init__(self) -> None:
            self.data = [
                {
                    "title": "利润略超预期，盈利筑底企稳",
                    "orgSName": "中邮证券",
                    "publishDate": "2026-11-19 00:00:00.000",
                    "infoCode": "AP202611191831864270",
                    "emRatingName": "买入",
                    "sRatingName": "买入",
                    "predictThisYearEps": "66.8700000000",
                    "predictThisYearPe": "21.5700000000",
                    "predictNextYearEps": "70.6600000000",
                    "predictNextYearPe": "20.4200000000",
                    "indvInduName": "白酒Ⅱ",
                    "researcher": "蔡雪昱,张子健",
                }
            ]
            self.calls: list[dict] = []

        def get(self, url, params=None, headers=None, timeout=0):
            self.calls.append(dict(params or {}))
            return FakeResponse(self.data)

    session = FakeSession()
    provider._local.session = session
    reports = provider.get_research_reports("600519", 5)
    assert len(reports) == 1
    assert session.calls[-1]["pageNo"] == 1 and session.calls[-1]["pageSize"] == 5
    assert len(provider.get_research_reports("600519", 5, page=2)) == 1
    assert session.calls[-1]["pageNo"] == 2 and session.calls[-1]["p"] == 2
    rep = reports[0]
    assert rep["id"] == "AP202611191831864270"
    assert rep["org"] == "中邮证券" and rep["rating"] == "买入" and rep["published_at"] == "2026-11-19"
    assert rep["eps_this"] == 66.87 and rep["pe_next"] == 20.42
    assert rep["url"] == "https://data.eastmoney.com/report/info/AP202611191831864270.html"
    assert rep["industry"] == "白酒Ⅱ"
    session.data = []
    assert provider.get_research_reports("600519", 5) == []

    captured: dict[str, str] = {}

    def fake_ann(url: str) -> dict:
        captured["url"] = url
        return {
            "data": {
                "total_hits": 42,
                "list": [
                    {
                        "art_code": "AN202612011234",
                        "title": "贵州茅台:2026年第三季度报告",
                        "notice_date": "2026-10-31 00:00:00",
                        "display_time": "2026-10-30 18:00:00",
                        "codes": [{"stock_code": "600519", "market_code": 1, "short_name": "贵州茅台"}],
                        "columns": [{"column_name": "定期报告"}],
                    }
                ],
            }
        }

    provider._get_json = fake_ann  # type: ignore[method-assign]
    announced = provider.get_announcements(["600519"], page=2, page_size=15)
    assert "page_size=15" in captured["url"] and "page_index=2" in captured["url"]
    assert len(announced) == 1
    assert announced[0]["id"] == "AN202612011234" and announced[0]["category"] == "定期报告"
    assert announced[0]["stocks"][0]["symbol"] == "sh.600519"
    assert announced[0]["url"] == "https://data.eastmoney.com/notices/detail/600519/AN202612011234.html"


def test_filter_news_items_keywords():
    from tradegame_backend.situation import SituationService

    items = [
        {"id": "1", "title": "贵州茅台发布中期分红方案", "summary": "", "tags": ["分红"]},
        {"id": "2", "title": "白酒板块走强", "summary": "600519 领涨", "tags": []},
        {"id": "3", "title": "无关新闻", "summary": "其他内容", "tags": ["宏观"]},
    ]
    assert [m["id"] for m in SituationService.filter_news_items(items, ["贵州茅台", "600519"], 10)] == ["1", "2"]
    assert [m["id"] for m in SituationService.filter_news_items(items, ["600519"], 10)] == ["2"]
    assert SituationService.filter_news_items(items, [], 10) == []
    assert len(SituationService.filter_news_items(items, ["贵州茅台"], 1)) == 1
    assert SituationService.filter_news_items(items, ["不存在的词"], 10) == []


def test_watchlist_add_remove(client):
    initial = client.get("/api/watchlist")
    assert initial.status_code == 200
    assert len(initial.json()["items"]) == 5

    added = client.post("/api/watchlist", json={"symbol": "sh.600036"})
    assert added.status_code == 200
    symbols = [item["symbol"] for item in added.json()["items"]]
    assert "sh.600036" in symbols

    removed = client.delete("/api/watchlist/sh.600036")
    assert removed.status_code == 200
    assert "sh.600036" not in [item["symbol"] for item in removed.json()["items"]]

    bad = client.post("/api/watchlist", json={"symbol": "sh.999999"})
    assert bad.status_code == 404

    # symbols discovered via full-market search can be added and persist
    dynamic = client.post("/api/watchlist", json={"symbol": "sh.600000"})
    assert dynamic.status_code == 200
    assert "sh.600000" in [item["symbol"] for item in dynamic.json()["items"]]
    dynamic_removed = client.delete("/api/watchlist/sh.600000")
    assert "sh.600000" not in [item["symbol"] for item in dynamic_removed.json()["items"]]

    # HK stocks found via search can also be added; payload carries currency
    hk_added = client.post("/api/watchlist", json={"symbol": "hk.06682"})
    assert hk_added.status_code == 200
    hk_items = {item["symbol"]: item for item in hk_added.json()["items"]}
    assert "hk.06682" in hk_items
    assert hk_items["hk.06682"]["currency"] == "HKD"
    assert hk_items["hk.06682"]["asset_class"] == "港股"
    client.delete("/api/watchlist/hk.06682")


def test_fundamentals_endpoint_demo(client):
    response = client.get("/api/instruments/sh.600519/fundamentals")
    assert response.status_code == 200
    body = response.json()
    assert body["is_demo"] is True and body["source"] == "demo"
    assert body["symbol"] == "sh.600519" and body["currency"] == "CNY"
    profile = body["profile"]
    assert "演示" in profile["org_name"] and "演示" in profile["profile"]
    reports = body["reports"]
    assert len(reports) == 6
    first = reports[0]
    assert {
        "report_date", "report_name", "notice_date", "eps", "bps", "ocf_per_share",
        "revenue", "revenue_yoy", "net_profit", "net_profit_yoy",
        "deducted_profit", "deducted_yoy", "roe", "gross_margin", "net_margin",
        "debt_ratio", "current_ratio", "quick_ratio",
    } <= set(first)
    assert first["revenue"] > 0 and first["net_profit"] > 0
    assert body["valuation"] is None
    for unsupported in ("sh.000300", "sh.510300", "hk.06682", "bj.920097"):
        result = client.get(f"/api/instruments/{unsupported}/fundamentals")
        assert result.status_code == 400 and "基本面" in result.json()["detail"], unsupported
    assert client.get("/api/instruments/sh.999999/fundamentals").status_code == 404
    assert client.get("/api/instruments/fund.110022/fundamentals").status_code == 400


def test_em_fundamentals_parsing():
    from tradegame_backend.realtime import EastmoneyRealtimeProvider

    class FakeResponse:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def raise_for_status(self) -> None:
            return None

        def json(self) -> dict:
            return self._payload

    class FakeSession:
        def __init__(self) -> None:
            self.calls: list[str] = []

        def get(self, url, params=None, headers=None, timeout=0):
            self.calls.append(url)
            if "CompanySurvey" in url:
                return FakeResponse({
                    "jbzl": [{
                        "ORG_NAME": "贵州茅台酒股份有限公司", "ORG_NAME_EN": "Kweichow Moutai Co.,Ltd.",
                        "FORMERNAME": "贵州茅台→G茅台", "EM2016": "食品饮料-饮料-白酒",
                        "INDUSTRYCSRC1": "制造业-酒、饮料和精制茶制造业", "TRADE_MARKET": "上海证券交易所",
                        "SECURITY_TYPE": "上交所主板A股", "CHAIRMAN": "陈华", "PRESIDENT": "王莉(代)",
                        "LEGAL_PERSON": "陈华", "SECRETARY": "余思明", "REG_CAPITAL": 125619.78,
                        "EMP_NUM": 34000, "ORG_WEB": "www.moutaichina.com", "ORG_EMAIL": "mtdm@moutaichina.com",
                        "ORG_TEL": "0851-22386002", "ADDRESS": "贵州省仁怀市茅台镇", "REG_ADDRESS": "贵州省仁怀市茅台镇",
                        "ORG_PROFILE": "公司简介", "BUSINESS_SCOPE": "酒类生产",
                    }],
                    "fxxg": [{"FOUND_DATE": "1999-11-20 00:00:00", "LISTING_DATE": "2001-08-27 00:00:00", "ISSUE_PRICE": "31.39"}],
                })
            if "ZYZBAjaxNew" in url:
                return FakeResponse({"pages": 1, "data": [
                    {
                        "REPORT_DATE": "2026-09-30 00:00:00", "REPORT_DATE_NAME": "2026三季报", "NOTICE_DATE": "2026-10-31 00:00:00",
                        "EPSJB": 51.53, "BPS": 216.9496, "MGJYXJJE": 67.2428, "TOTALOPERATEREVE": 133283652508.95,
                        "TOTALOPERATEREVETZ": 1.8179, "PARENTNETPROFIT": 64467425981.95, "PARENTNETPROFITTZ": -0.2465,
                        "KCFJCXSYJLR": 64324824599.18, "KCFJCXSYJLRTZ": -0.55, "ROEJQ": 24.47, "XSMLL": 89.581,
                        "XSJLL": 50.9405, "ZCFZL": 11.9016, "LD": 7.1867, "SD": 5.5505,
                    },
                    {
                        "REPORT_DATE": "2026-06-30 00:00:00", "REPORT_DATE_NAME": "2026中报", "NOTICE_DATE": "2026-08-31 00:00:00",
                        "EPSJB": 35.57, "BPS": 200.9898, "MGJYXJJE": 56.5489, "TOTALOPERATEREVE": 92278072083.21,
                        "TOTALOPERATEREVETZ": 1.3001, "PARENTNETPROFIT": 44516880421.86, "PARENTNETPROFITTZ": -1.95,
                        "KCFJCXSYJLR": None, "KCFJCXSYJLRTZ": None, "ROEJQ": 16.75, "XSMLL": 89.5552,
                        "XSJLL": 48.24, "ZCFZL": 12.5, "LD": 6.9, "SD": 5.2,
                    },
                ]})
            raise AssertionError(url)

    provider = EastmoneyRealtimeProvider()
    provider._local.session = FakeSession()
    profile = provider.get_company_profile("sh.600519")
    assert profile["org_name"] == "贵州茅台酒股份有限公司"
    assert profile["industry"] == "食品饮料-饮料-白酒"
    assert profile["listing_date"] == "2001-08-27" and profile["found_date"] == "1999-11-20"
    assert profile["issue_price"] == 31.39 and profile["reg_capital"] == 125619.78
    assert profile["employees"] == 34000 and profile["chairman"] == "陈华"
    reports = provider.get_financial_indicators("sh.600519", 8)
    assert [r["report_date"] for r in reports] == ["2026-09-30", "2026-06-30"]
    latest = reports[0]
    assert latest["report_name"] == "2026三季报" and latest["notice_date"] == "2026-10-31"
    assert latest["revenue"] == 133283652508.95 and latest["revenue_yoy"] == 1.8179
    assert latest["net_profit"] == 64467425981.95 and latest["roe"] == 24.47
    assert latest["gross_margin"] == 89.581 and latest["debt_ratio"] == 11.9016
    assert latest["eps"] == 51.53 and latest["ocf_per_share"] == 67.2428
    assert reports[1]["deducted_profit"] is None
    for bad in ("hk.00700", "bj.920097"):
        try:
            provider.get_company_profile(bad)
            raise AssertionError("should reject unsupported symbol")
        except Exception as exc:  # noqa: BLE001
            assert "仅支持沪深 A 股" in str(exc)


def test_watchlist_meta_import_export(client):
    watchlist_path = client.app.state.services.watchlist.path

    export = client.get("/api/watchlist/export")
    assert export.status_code == 200
    exp = export.json()
    assert exp["version"] == 1 and len(exp["symbols"]) == 5 and isinstance(exp["meta"], dict)
    assert exp["exported_at"]

    initial = client.get("/api/watchlist").json()
    item0 = initial["items"][0]
    assert item0["group"] == "默认分组" and item0["note"] == "" and item0["tags"] == []
    assert "默认分组" in initial["groups"]

    updated = client.patch(
        "/api/watchlist/sh.600519",
        json={
            "group": "核心持仓",
            "note": "  跟踪批价与分红  ",
            "tags": ["消费", "白酒", " 消费 ", "高端白酒龙头公司名称超过十六个字会被截断"],
        },
    )
    assert updated.status_code == 200
    item = next(i for i in updated.json()["items"] if i["symbol"] == "sh.600519")
    assert item["group"] == "核心持仓"
    assert item["note"] == "跟踪批价与分红"
    assert item["tags"] == ["消费", "白酒", "高端白酒龙头公司名称超过十六个字"]
    assert "核心持仓" in updated.json()["groups"]
    stored = json.loads(watchlist_path.read_text(encoding="utf-8"))
    assert "sh.600519" in stored["symbols"]
    assert stored["meta"]["sh.600519"]["group"] == "核心持仓"

    # Reset to defaults removes the meta entry from disk.
    reset = client.patch("/api/watchlist/sh.600519", json={"group": "", "note": "", "tags": []})
    item = next(i for i in reset.json()["items"] if i["symbol"] == "sh.600519")
    assert item["group"] == "默认分组" and item["note"] == "" and item["tags"] == []
    assert "sh.600519" not in json.loads(watchlist_path.read_text(encoding="utf-8"))["meta"]

    assert client.patch("/api/watchlist/sh.999999", json={"note": "x"}).status_code == 404

    added = client.post("/api/watchlist", json={"symbol": "sh.600036", "group": "银行"})
    item = next(i for i in added.json()["items"] if i["symbol"] == "sh.600036")
    assert item["group"] == "银行"

    merged = client.post(
        "/api/watchlist/import",
        json={
            "symbols": ["sh.600036", "sz.002594", "not-a-symbol"],
            "meta": {"sh.600036": {"group": "导入组合", "note": "零售银行", "tags": ["金融"]}},
            "mode": "merge",
        },
    )
    assert merged.status_code == 200
    body = merged.json()
    assert body["imported"] == 2 and body["skipped"] == ["not-a-symbol"] and body["mode"] == "merge"
    by_symbol = {i["symbol"]: i for i in body["items"]}
    assert by_symbol["sh.600036"]["group"] == "导入组合" and by_symbol["sh.600036"]["note"] == "零售银行"
    assert by_symbol["sz.002594"]["group"] == "默认分组"
    assert "sh.600519" in by_symbol

    replaced = client.post(
        "/api/watchlist/import",
        json={
            "symbols": ["sh.510300", "hk.06682"],
            "meta": {"sh.510300": {"group": "宽基", "note": "核心底仓", "tags": ["ETF"]}},
            "mode": "replace",
        },
    )
    assert replaced.status_code == 200
    rb = replaced.json()
    assert [i["symbol"] for i in rb["items"]] == ["sh.510300", "hk.06682"]
    assert rb["items"][0]["group"] == "宽基" and rb["items"][1]["group"] == "默认分组"
    exp2 = client.get("/api/watchlist/export").json()
    assert exp2["symbols"] == ["sh.510300", "hk.06682"]
    assert exp2["meta"]["sh.510300"]["group"] == "宽基"
    assert client.post("/api/watchlist/import", json={"symbols": ["sh.510300"], "mode": "bad"}).status_code == 422

    # Old format {"symbols": [...]} without meta still loads; invalid symbols filtered.
    watchlist_path.write_text(json.dumps({"symbols": ["sh.600519", "sh.999999"]}), encoding="utf-8")
    old = client.get("/api/watchlist").json()
    assert [i["symbol"] for i in old["items"]] == ["sh.600519"]
    assert old["items"][0]["group"] == "默认分组"


def test_watchlist_reorder_groups_batch(client):
    watchlist_path = client.app.state.services.watchlist.path
    initial = [i["symbol"] for i in client.get("/api/watchlist").json()["items"]]
    assert initial == ["sh.510300", "sh.518880", "sh.511010", "sh.600519", "sz.300750"]

    reversed_order = list(reversed(initial))
    reordered = client.post("/api/watchlist/reorder", json={"symbols": reversed_order})
    assert reordered.status_code == 200
    assert [i["symbol"] for i in reordered.json()["items"]] == reversed_order
    assert reordered.json()["affected"] == 5
    assert client.get("/api/watchlist/export").json()["symbols"] == reversed_order
    assert json.loads(watchlist_path.read_text(encoding="utf-8"))["symbols"] == reversed_order

    # Omitted symbols keep their relative order at the end; duplicates ignored.
    partial = client.post(
        "/api/watchlist/reorder",
        json={"symbols": ["sz.300750", "sh.600519", "sz.300750"]},
    )
    assert partial.status_code == 200
    assert [i["symbol"] for i in partial.json()["items"]] == [
        "sz.300750", "sh.600519", "sh.511010", "sh.518880", "sh.510300",
    ]
    assert client.post("/api/watchlist/reorder", json={"symbols": ["sh.999999"]}).status_code == 400
    assert client.post("/api/watchlist/reorder", json={"symbols": []}).status_code == 422

    back = client.post("/api/watchlist/reorder", json={"symbols": initial})
    assert [i["symbol"] for i in back.json()["items"]] == initial

    # Group rename / delete
    client.patch("/api/watchlist/sh.600519", json={"group": "核心", "note": "茅台", "tags": ["白酒"]})
    client.patch("/api/watchlist/sh.510300", json={"group": "指数", "note": "宽基底仓", "tags": ["ETF"]})
    client.patch("/api/watchlist/sh.518880", json={"group": "指数"})
    renamed = client.post(
        "/api/watchlist/groups/rename", json={"from_name": "核心", "to_name": "核心持仓"}
    )
    assert renamed.status_code == 200
    rb = renamed.json()
    assert rb["affected"] == 1 and rb["renamed"] == {"from": "核心", "to": "核心持仓"}
    by_symbol = {i["symbol"]: i for i in rb["items"]}
    assert by_symbol["sh.600519"]["group"] == "核心持仓"
    assert by_symbol["sh.600519"]["note"] == "茅台" and by_symbol["sh.600519"]["tags"] == ["白酒"]
    assert "核心" not in rb["groups"] and "核心持仓" in rb["groups"]
    assert client.post("/api/watchlist/groups/rename", json={"from_name": "不存在", "to_name": "X"}).status_code == 400
    assert client.post("/api/watchlist/groups/rename", json={"from_name": "默认分组", "to_name": "X"}).status_code == 400
    assert client.post("/api/watchlist/groups/rename", json={"from_name": "核心持仓", "to_name": "默认分组"}).status_code == 400

    deleted = client.post("/api/watchlist/groups/delete", json={"name": "指数"})
    assert deleted.status_code == 200
    db = deleted.json()
    assert db["affected"] == 2 and db["deleted_group"] == "指数"
    by_symbol = {i["symbol"]: i for i in db["items"]}
    assert by_symbol["sh.510300"]["group"] == "默认分组"
    assert by_symbol["sh.510300"]["note"] == "宽基底仓" and by_symbol["sh.510300"]["tags"] == ["ETF"]
    assert by_symbol["sh.518880"]["group"] == "默认分组" and by_symbol["sh.518880"]["note"] == ""
    assert "指数" not in db["groups"]
    assert client.post("/api/watchlist/groups/delete", json={"name": "指数"}).status_code == 400
    assert client.post("/api/watchlist/groups/delete", json={"name": "默认分组"}).status_code == 400

    # Batch set_group and batch remove
    batch_group = client.post(
        "/api/watchlist/batch",
        json={"symbols": ["sh.600519", "sh.510300", "sh.999999"], "action": "set_group", "group": "观察"},
    )
    assert batch_group.status_code == 200
    bg = batch_group.json()
    assert bg["affected"] == 2 and bg["missing"] == ["sh.999999"] and bg["group"] == "观察"
    by_symbol = {i["symbol"]: i for i in bg["items"]}
    assert by_symbol["sh.600519"]["group"] == "观察" and by_symbol["sh.600519"]["tags"] == ["白酒"]
    assert by_symbol["sh.510300"]["group"] == "观察" and by_symbol["sh.510300"]["note"] == "宽基底仓"
    assert by_symbol["sh.518880"]["group"] == "默认分组"

    batch_remove = client.post(
        "/api/watchlist/batch",
        json={"symbols": ["sh.518880", "sh.511010"], "action": "remove"},
    )
    assert batch_remove.status_code == 200
    br = batch_remove.json()
    assert br["affected"] == 2
    assert [i["symbol"] for i in br["items"]] == ["sh.510300", "sh.600519", "sz.300750"]
    stored = json.loads(watchlist_path.read_text(encoding="utf-8"))
    assert "sh.518880" not in stored["symbols"] and "sh.518880" not in stored["meta"]
    assert client.post("/api/watchlist/batch", json={"symbols": ["sh.999999"], "action": "remove"}).status_code == 400
    assert client.post("/api/watchlist/batch", json={"symbols": ["sh.600519"], "action": "bad"}).status_code == 422


def test_docs_and_system_status(client):
    listing = client.get("/api/docs")
    assert listing.status_code == 200
    items = listing.json()["items"]
    assert len(items) == 1
    assert items[0]["slug"] == "00-demo"
    assert "content" not in items[0]

    doc = client.get("/api/docs/00-demo")
    assert doc.status_code == 200
    assert doc.json()["title"] == "示例章节"
    assert "正文内容" in doc.json()["content"]

    assert client.get("/api/docs/missing").status_code == 404

    status = client.get("/api/system/status")
    assert status.status_code == 200
    body = status.json()
    assert body["runtime"]["mode"] == "demo"
    assert body["read_only"] is True
    providers = {item["name"]: item for item in body["providers"]}
    assert providers["demo"]["state"] == "ok"
    assert body["docs_count"] == 1
