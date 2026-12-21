from __future__ import annotations

from tradegame_backend.source_validation import (
    SAMPLE_INDICES,
    SAMPLE_SECURITIES,
    build_validation_report,
    check_breadth_consistency,
    compare_quotes,
    compare_value,
    parse_sina_quotes,
    render_markdown_report,
    run_validation,
    summarize_rows,
)


def test_parse_sina_quotes_units_and_pct():
    text = (
        'var hq_str_s_sh000001="上证指数,3624.2613,4.5213,0.12,4147572,61642118";\n'
        'var hq_str_sh600519="贵州茅台,1517.170,1516.440,1500.930,1526.500,1492.100,1500.920,1501.000,2917421,4398782221.000,100";\n'
        'var hq_str_unrelated="ignored,0,0,0";\n'
    )
    parsed = parse_sina_quotes(text, ["sh.000001", "sh.600519", "sz.300750"])
    assert set(parsed) == {"sh.000001", "sh.600519"}
    index = parsed["sh.000001"]
    assert index["name"] == "上证指数" and index["price"] == 3624.2613
    assert index["pct_chg"] == 0.12
    assert index["amount"] == 61642118 * 10000.0  # simple index amount is 万元
    stock = parsed["sh.600519"]
    assert stock["price"] == 1500.93 and stock["amount"] == 4398782221.0
    expected_pct = (1500.93 / 1516.44 - 1.0) * 100.0
    assert abs(stock["pct_chg"] - expected_pct) < 1e-9
    assert parse_sina_quotes("", ["sh.000001"]) == {}


def test_compare_value_tolerances_and_summary():
    price_tol = {"abs": 0.02, "rel_pct": 0.05}
    pct_tol = {"abs": 0.03, "rel_pct": None}
    amount_tol = {"abs": 10000.0, "rel_pct": 0.5}
    assert compare_value(10.0, 10.01, price_tol)["status"] == "match"
    assert compare_value(10.0, 10.5, price_tol)["status"] == "diff"
    assert compare_value(None, 10.0, price_tol)["status"] == "missing"
    assert compare_value(0.12, 0.15, pct_tol)["status"] == "match"
    assert compare_value(0.12, 0.20, pct_tol)["status"] == "diff"
    assert compare_value(1_000_000.0, 1_004_000.0, amount_tol)["status"] == "match"
    assert compare_value(1_000_000.0, 1_100_000.0, amount_tol)["status"] == "diff"

    symbols = ["sh.000001", "sh.600519", "sz.300750"]
    primary = {
        "sh.000001": {"name": "上证指数", "price": 3624.26, "pct_chg": 0.12, "amount": 616421180000.0},
        "sh.600519": {"name": "贵州茅台", "price": 1500.93, "pct_chg": -1.02, "amount": 4398782221.0},
    }
    secondary = {
        "sh.000001": {"name": "上证指数", "price": 3624.2613, "pct_chg": 0.12, "amount": 616421180000.0},
        "sh.600519": {"name": "贵州茅台", "price": 1501.00, "pct_chg": -1.02, "amount": 4398782221.0},
    }
    rows = compare_quotes(symbols, primary, secondary, primary_label="tencent", secondary_label="sina")
    assert [row["status"] for row in rows] == ["match", "match", "missing"]
    assert rows[0]["kind"] == "index" and rows[1]["kind"] == "security"
    assert rows[0]["fields"]["price"]["diff"] == 0.0013
    summary = summarize_rows(rows)
    assert summary["symbols"] == 3 and summary["match"] == 2 and summary["missing"] == 1
    assert summary["by_field"]["price"]["missing"] == 1
    assert summary["by_field"]["amount"]["match"] == 2


def test_breadth_consistency_checks():
    good = {
        "up": 3000,
        "down": 1800,
        "flat": 120,
        "limit_up": 60,
        "limit_down": 8,
        "multi_board": 12,
        "max_board": 3,
        "amount_total": 1.2e12,
        "index_pct_avg": 0.6,
        "by_market": [{"name": "沪市", "up": 1400, "down": 900, "flat": 40}],
    }
    result = check_breadth_consistency(good)
    assert result["all_ok"] is True and len(result["checks"]) == 7
    bad = {**good, "up": 10, "limit_up": 60}
    result_bad = check_breadth_consistency(bad)
    assert result_bad["all_ok"] is False
    failed = [item["name"] for item in result_bad["checks"] if not item["ok"]]
    assert "涨停家数 ≤ 上涨家数" in failed


def test_build_report_markdown_and_run_validation_with_injected_fetchers():
    index_quote = {
        "name": "上证指数",
        "price": 3624.26,
        "pct_chg": 0.12,
        "amount": 616421180000.0,
    }
    stock_quote = {
        "name": "贵州茅台",
        "price": 1500.93,
        "pct_chg": -1.02,
        "amount": 4398782221.0,
    }
    tencent = {"sh.000001": {**index_quote}, "sh.600519": {**stock_quote}}
    sina = {"sh.000001": {**index_quote}, "sh.600519": {**stock_quote}}

    report = run_validation(
        fetchers={
            "tencent": lambda: tencent,
            "sina": lambda: sina,
            "eastmoney": lambda: (_ for _ in ()).throw(RuntimeError("模拟东财限流 RemoteDisconnected")),
        },
        breadth_fetcher=lambda td: {
            "trade_date": td,
            "up": 3000,
            "down": 1800,
            "flat": 120,
            "limit_up": 60,
            "limit_down": 8,
            "broken_limit_up": 10,
            "multi_board": 12,
            "max_board": 3,
            "amount_total": 1.2e12,
            "index_pct_avg": 0.6,
            "by_market": [],
        },
    )
    assert report["format"] == "tradegame-source-validation" and report["version"] == 1
    assert report["sources"]["tencent"]["available"] is True
    assert report["sources"]["sina"]["available"] is True
    assert report["sources"]["eastmoney"]["available"] is False
    assert "模拟东财限流" in report["sources"]["eastmoney"]["error"]
    tvs = report["comparisons"]["tencent_vs_sina"]
    assert tvs["summary"]["available"] is True and tvs["summary"]["symbols"] == len(SAMPLE_INDICES) + len(SAMPLE_SECURITIES)
    matched = {row["symbol"]: row for row in tvs["rows"]}
    assert matched["sh.000001"]["status"] == "match"
    assert matched["sh.600519"]["status"] == "match"
    assert matched["sz.300750"]["status"] == "missing"
    assert report["comparisons"]["tencent_vs_eastmoney"]["summary"]["available"] is False
    assert report["breadth_consistency"]["available"] is True
    assert report["breadth_consistency"]["all_ok"] is True
    assert len(report["notes"]) == 5

    markdown = render_markdown_report(report)
    assert markdown.startswith(f"# 多源行情抽样交叉校验报告（{report['trade_date']}）")
    assert "tencent vs sina" in markdown and "数据源可用性" in markdown
    assert "不可用或样本为空" in markdown and "市场广度" in markdown
    assert "东财 ulist/clist 对当前 IP 可能限流" in markdown

    # Direct build path when breadth is unavailable; report says so honestly.
    fallback = build_validation_report(
        generated_at="2026-12-21T10:00:00+00:00",
        trade_date="2026-12-21",
        market_status={"label": "已收盘", "is_trading": False},
        source_data={"tencent": tencent, "sina": sina, "eastmoney": {}},
        source_errors={"tencent": None, "sina": None, "eastmoney": "RemoteDisconnected"},
        breadth_raw=None,
        breadth_error="RemoteDisconnected",
    )
    assert fallback["breadth_consistency"]["available"] is False
    assert "东财广度不可用" in render_markdown_report(fallback)
