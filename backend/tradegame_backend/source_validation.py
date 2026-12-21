"""Manual multi-source market data cross-validation (S1-020).

Network fetchers are only invoked from ``scripts/validate_market_sources.py``
(manual research script); nothing here runs in the app runtime or pytest.
Pure parsing/comparison/report helpers are unit-tested offline.

Compared sample:
- Indices: Tencent vs Sina (simplified index quotes) vs Eastmoney ulist (if
  reachable; often rate-limited for the current IP)
- Stocks / ETFs: Tencent vs Sina full quote vs Eastmoney ulist
- Breadth/limit pools: Eastmoney only (no same-definition second source), so
  we only run internal consistency checks and say so explicitly.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Callable

import requests

from .providers import iso_now
from .realtime import (
    EastmoneyRealtimeProvider,
    TencentProvider,
    em_symbol,
    get_market_status,
)

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

SAMPLE_INDICES = [
    "sh.000001",
    "sz.399001",
    "sz.399006",
    "sh.000300",
    "sh.000905",
    "sh.000688",
    "sh.000016",
]
SAMPLE_SECURITIES = ["sh.600519", "sz.300750", "sh.510300", "sh.518880", "sh.511010"]

# Tolerance rules are deliberately explicit and per-field. pct_chg is in
# percentage points (absolute tolerance); price uses abs + relative; amount is
# large and rounded slightly differently by sources so uses relative %.
FIELD_TOLERANCES: dict[str, dict[str, float | None]] = {
    "price": {"abs": 0.02, "rel_pct": 0.05},
    "pct_chg": {"abs": 0.03, "rel_pct": None},
    "amount": {"abs": 10000.0, "rel_pct": 0.5},
}
FIELDS = ("price", "pct_chg", "amount")


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        text = str(value).strip()
        if text in ("", "-", "--", "null", "None"):
            return None
        number = float(text)
        return number if number == number else None
    except (TypeError, ValueError):
        return None


def _round(value: float | None, digits: int = 4) -> float | None:
    return round(float(value), digits) if value is not None else None


def symbol_kind(symbol: str) -> str:
    return "index" if symbol in SAMPLE_INDICES else "security"


def parse_sina_quotes(
    text: str,
    symbols: list[str],
    index_symbols: list[str] | None = None,
) -> dict[str, dict[str, Any]]:
    """Parse hq.sinajs.cn response into a normalized quote map.

    Simplified index quotes (``s_sh000001``): name, price, change, pct,
    volume(hand), amount(万元) -> amount converted to CNY.
    Full stock/ETF quotes: name, open, prev_close, price, high, low, bid, ask,
    volume(shares), amount(CNY), ... -> pct computed from price/prev_close.
    """
    index_set = set(index_symbols if index_symbols is not None else SAMPLE_INDICES)
    lookup: dict[str, str] = {}
    for symbol in symbols:
        raw = symbol.replace(".", "")
        lookup[f"s_{raw}" if symbol in index_set else raw] = symbol

    parsed: dict[str, dict[str, Any]] = {}
    pattern = re.compile(r'var\s+hq_str_([A-Za-z0-9_]+)="([^"]*)"')
    for match in pattern.finditer(text or ""):
        key, payload = match.group(1), match.group(2)
        symbol = lookup.get(key)
        if not symbol or not payload:
            continue
        parts = payload.split(",")
        if key.startswith("s_"):
            if len(parts) < 6:
                continue
            price = _num(parts[1])
            pct = _num(parts[3])
            amount_wan = _num(parts[5])
            if price is None:
                continue
            parsed[symbol] = {
                "symbol": symbol,
                "name": parts[0].strip(),
                "price": price,
                "pct_chg": pct,
                "amount": amount_wan * 10000.0 if amount_wan is not None else None,
                "source": "sina",
                "quote_style": "sina_simple_index",
            }
        else:
            if len(parts) < 10:
                continue
            price = _num(parts[3])
            prev_close = _num(parts[2])
            if price is None:
                continue
            pct = None
            if prev_close is not None and prev_close > 0:
                pct = (price / prev_close - 1.0) * 100.0
            parsed[symbol] = {
                "symbol": symbol,
                "name": parts[0].strip(),
                "price": price,
                "pct_chg": pct,
                "amount": _num(parts[9]),
                "source": "sina",
                "quote_style": "sina_full",
            }
    return parsed


def fetch_sina_quotes(
    symbols: list[str],
    *,
    index_symbols: list[str] | None = None,
    session: requests.Session | None = None,
    timeout: float = 8.0,
) -> dict[str, dict[str, Any]]:
    index_set = set(index_symbols if index_symbols is not None else SAMPLE_INDICES)
    codes = [
        ("s_" if symbol in index_set else "") + symbol.replace(".", "")
        for symbol in symbols
    ]
    sess = session or requests.Session()
    sess.headers.update({"User-Agent": USER_AGENT, "Referer": "https://finance.sina.com.cn/"})
    response = sess.get(f"https://hq.sinajs.cn/list={','.join(codes)}", timeout=timeout)
    response.raise_for_status()
    response.encoding = "gbk"
    parsed = parse_sina_quotes(response.text or "", symbols, sorted(index_set))
    if not parsed:
        raise RuntimeError("新浪行情未返回有效样本")
    return parsed


def fetch_tencent_quotes(symbols: list[str]) -> dict[str, dict[str, Any]]:
    quotes = TencentProvider().get_quotes(symbols)
    if not quotes:
        raise RuntimeError("腾讯行情未返回有效样本")
    return {
        symbol: {
            "symbol": symbol,
            "name": quote.get("name") or symbol,
            "price": quote.get("price"),
            "pct_chg": quote.get("pct_chg"),
            "amount": quote.get("amount"),
            "source": "tencent",
            "quote_style": "tencent_qt",
        }
        for symbol, quote in quotes.items()
    }


def fetch_eastmoney_quotes(
    symbols: list[str],
    *,
    session: requests.Session | None = None,
    timeout: float = 8.0,
) -> dict[str, dict[str, Any]]:
    secids: dict[str, str] = {}
    for symbol in symbols:
        prefix, _, code = symbol.partition(".")
        market = {"sh": "1", "sz": "0", "bj": "0"}.get(prefix)
        if market and code:
            secids[f"{market}.{code}"] = symbol
    if not secids:
        return {}
    sess = session or requests.Session()
    sess.headers.update({"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"})
    url = (
        "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
        f"&secids={','.join(secids.keys())}&fields=f2,f3,f6,f12,f13,f14"
    )
    response = sess.get(url, timeout=timeout)
    response.raise_for_status()
    payload = response.json()
    if str(payload.get("rc", 0)) not in ("0", "None"):
        raise RuntimeError(f"东方财富 ulist 返回 rc={payload.get('rc')}")
    diff = (payload.get("data") or {}).get("diff") or []
    parsed: dict[str, dict[str, Any]] = {}
    for item in diff:
        code = str(item.get("f12") or "")
        market = item.get("f13")
        symbol = em_symbol(code, market)
        if symbol not in symbols:
            continue
        price = _num(item.get("f2"))
        if price is None:
            continue
        parsed[symbol] = {
            "symbol": symbol,
            "name": str(item.get("f14") or symbol),
            "price": price,
            "pct_chg": _num(item.get("f3")),
            "amount": _num(item.get("f6")),
            "source": "eastmoney",
            "quote_style": "eastmoney_ulist",
        }
    if not parsed:
        raise RuntimeError("东方财富 ulist 未返回有效样本")
    return parsed


def compare_value(
    primary: float | None,
    secondary: float | None,
    tolerance: dict[str, float | None],
) -> dict[str, Any]:
    if primary is None or secondary is None:
        return {
            "primary": primary,
            "secondary": secondary,
            "diff": None,
            "diff_pct": None,
            "tolerance": tolerance,
            "status": "missing",
        }
    diff = abs(float(primary) - float(secondary))
    base = max(abs(float(primary)), abs(float(secondary)), 1e-12)
    diff_pct = diff / base * 100.0
    abs_tol = tolerance.get("abs")
    rel_tol = tolerance.get("rel_pct")
    matched = False
    if abs_tol is not None and diff <= float(abs_tol):
        matched = True
    if rel_tol is not None and diff_pct <= float(rel_tol):
        matched = True
    return {
        "primary": _round(float(primary), 4),
        "secondary": _round(float(secondary), 4),
        "diff": _round(diff, 4),
        "diff_pct": _round(diff_pct, 4),
        "tolerance": tolerance,
        "status": "match" if matched else "diff",
    }


def compare_quotes(
    symbols: list[str],
    primary: dict[str, dict[str, Any]],
    secondary: dict[str, dict[str, Any]],
    *,
    primary_label: str,
    secondary_label: str,
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for symbol in symbols:
        left = primary.get(symbol) or {}
        right = secondary.get(symbol) or {}
        fields: dict[str, Any] = {}
        for field in FIELDS:
            fields[field] = compare_value(left.get(field), right.get(field), FIELD_TOLERANCES[field])
        statuses = {item["status"] for item in fields.values()}
        if "diff" in statuses:
            status = "diff"
        elif "missing" in statuses:
            status = "missing"
        else:
            status = "match"
        rows.append(
            {
                "symbol": symbol,
                "name": left.get("name") or right.get("name") or symbol,
                "kind": symbol_kind(symbol),
                "primary_source": primary_label,
                "secondary_source": secondary_label,
                "fields": fields,
                "status": status,
            }
        )
    return rows


def summarize_rows(rows: list[dict[str, Any]]) -> dict[str, Any]:
    totals = {"symbols": len(rows), "match": 0, "diff": 0, "missing": 0}
    by_field: dict[str, dict[str, int]] = {
        field: {"match": 0, "diff": 0, "missing": 0} for field in FIELDS
    }
    for row in rows:
        status = row.get("status")
        if status in totals:
            totals[status] += 1
        for field, result in (row.get("fields") or {}).items():
            f_status = result.get("status")
            if field in by_field and f_status in by_field[field]:
                by_field[field][f_status] += 1
    return {**totals, "by_field": by_field}


def check_breadth_consistency(raw: dict[str, Any]) -> dict[str, Any]:
    up = int(raw.get("up") or 0)
    down = int(raw.get("down") or 0)
    flat = int(raw.get("flat") or 0)
    limit_up = int(raw.get("limit_up") or 0)
    limit_down = int(raw.get("limit_down") or 0)
    multi_board = int(raw.get("multi_board") or 0)
    max_board = int(raw.get("max_board") or 0)
    amount_total = float(raw.get("amount_total") or 0.0)
    index_pct_avg = float(raw.get("index_pct_avg") or 0.0)
    checks = [
        {"name": "涨跌平家数合计 > 0", "ok": up + down + flat > 0, "detail": f"up={up}, down={down}, flat={flat}"},
        {"name": "涨停家数 ≤ 上涨家数", "ok": limit_up <= up, "detail": f"limit_up={limit_up}, up={up}"},
        {"name": "跌停家数 ≤ 下跌家数", "ok": limit_down <= down, "detail": f"limit_down={limit_down}, down={down}"},
        {"name": "连板家数 ≤ 涨停家数", "ok": multi_board <= limit_up, "detail": f"multi_board={multi_board}, limit_up={limit_up}"},
        {"name": "最高连板数 ≤ 涨停家数", "ok": max_board <= limit_up, "detail": f"max_board={max_board}, limit_up={limit_up}"},
        {"name": "两市成交额 > 0", "ok": amount_total > 0, "detail": f"amount_total={amount_total:.2f}"},
        {"name": "三大指数平均涨跌幅在 [-20, 20] 内", "ok": -20.0 <= index_pct_avg <= 20.0, "detail": f"index_pct_avg={index_pct_avg}"},
    ]
    return {
        "available": True,
        "sample": {
            "up": up,
            "down": down,
            "flat": flat,
            "limit_up": limit_up,
            "limit_down": limit_down,
            "broken_limit_up": int(raw.get("broken_limit_up") or 0),
            "multi_board": multi_board,
            "max_board": max_board,
            "amount_total": amount_total,
            "index_pct_avg": index_pct_avg,
            "by_market": raw.get("by_market") or [],
        },
        "checks": checks,
        "all_ok": all(item["ok"] for item in checks),
    }


def build_validation_report(
    *,
    generated_at: str,
    trade_date: str,
    market_status: dict[str, Any],
    source_data: dict[str, dict[str, dict[str, Any]]],
    source_errors: dict[str, str | None],
    breadth_raw: dict[str, Any] | None,
    breadth_error: str | None,
) -> dict[str, Any]:
    all_symbols = SAMPLE_INDICES + SAMPLE_SECURITIES
    sources: dict[str, Any] = {}
    for name in ("tencent", "sina", "eastmoney"):
        data = source_data.get(name) or {}
        error = source_errors.get(name)
        sources[name] = {
            "available": bool(data),
            "count": len(data),
            "error": error,
        }

    pair_defs = [
        ("tencent_vs_sina", "tencent", "sina"),
        ("tencent_vs_eastmoney", "tencent", "eastmoney"),
        ("sina_vs_eastmoney", "sina", "eastmoney"),
    ]
    comparisons: dict[str, Any] = {}
    for key, left, right in pair_defs:
        left_data = source_data.get(left) or {}
        right_data = source_data.get(right) or {}
        available = bool(left_data) and bool(right_data)
        rows = (
            compare_quotes(
                all_symbols,
                left_data,
                right_data,
                primary_label=left,
                secondary_label=right,
            )
            if available
            else []
        )
        summary = summarize_rows(rows)
        summary["available"] = available
        comparisons[key] = {
            "primary": left,
            "secondary": right,
            "rows": rows,
            "summary": summary,
        }

    if breadth_raw is not None:
        breadth = {**check_breadth_consistency(breadth_raw), "error": None}
    else:
        breadth = {
            "available": False,
            "sample": None,
            "checks": [],
            "all_ok": False,
            "error": breadth_error or "breadth unavailable",
        }

    notes = [
        "本报告为手动脚本抽样快照（非实时 SLA / 非全量逐笔核对）；盘中刷新、集合竞价、停牌与四舍五入都可能造成小幅差异。",
        "成交额统一换算为人民币元：腾讯 A 股 quote 字段 parts[37] 原始为万元（×10000）；新浪简版指数第 6 字段为万元（×10000），新浪个股/ETF 第 10 字段直接为元；新浪个股/ETF 涨跌幅由现价/昨收计算，可能与主源四舍五入差 ≤0.01pp。",
        "东财 ulist/clist 对当前 IP 可能限流：不可用时仅记录错误，不拿演示数据填充对比。",
        "涨跌家数/涨停跌停/连板来自东财同一套字段，腾讯/新浪没有完全同口径的免费即时对照，因此只做内部一致性校验（涨停≤上涨家数等）并明确标注口径；不可用时如实记录。",
        "本脚本只读公开行情，不保存请求体/账户信息，也不构成投资建议。",
    ]
    return {
        "format": "tradegame-source-validation",
        "version": 1,
        "generated_at": generated_at,
        "trade_date": trade_date,
        "market_status": market_status,
        "sources": sources,
        "samples": {"indices": SAMPLE_INDICES, "securities": SAMPLE_SECURITIES},
        "tolerances": FIELD_TOLERANCES,
        "comparisons": comparisons,
        "breadth_consistency": breadth,
        "notes": notes,
    }


def run_validation(
    *,
    fetchers: dict[str, Callable[..., dict[str, dict[str, Any]]]] | None = None,
    breadth_fetcher: Callable[[str], dict[str, Any]] | None = None,
) -> dict[str, Any]:
    """Fetch live samples from each source and build a JSON-serializable report.

    ``fetchers`` / ``breadth_fetcher`` can be injected in tests/stubs; default
    uses network fetchers.
    """
    all_symbols = SAMPLE_INDICES + SAMPLE_SECURITIES
    status = get_market_status()
    trade_date = str(status.get("trade_date") or "")
    active = fetchers or {}
    source_fetchers: dict[str, Callable[[], dict[str, dict[str, Any]]]] = {
        "tencent": active.get("tencent") or (lambda: fetch_tencent_quotes(all_symbols)),
        "sina": active.get("sina")
        or (lambda: fetch_sina_quotes(all_symbols, index_symbols=SAMPLE_INDICES)),
        "eastmoney": active.get("eastmoney") or (lambda: fetch_eastmoney_quotes(all_symbols)),
    }
    source_data: dict[str, dict[str, dict[str, Any]]] = {}
    source_errors: dict[str, str | None] = {}
    for name, fetcher in source_fetchers.items():
        try:
            source_data[name] = fetcher()
            source_errors[name] = None
        except Exception as exc:  # noqa: BLE001 - report source unavailability honestly
            source_data[name] = {}
            source_errors[name] = f"{type(exc).__name__}: {str(exc)[:220]}"

    breadth_raw: dict[str, Any] | None = None
    breadth_error: str | None = None
    try:
        if breadth_fetcher is not None:
            breadth_raw = breadth_fetcher(trade_date)
        else:
            breadth_raw = EastmoneyRealtimeProvider().get_breadth_raw(trade_date)
    except Exception as exc:  # noqa: BLE001
        breadth_error = f"{type(exc).__name__}: {str(exc)[:220]}"

    return build_validation_report(
        generated_at=iso_now(),
        trade_date=trade_date,
        market_status=status,
        source_data=source_data,
        source_errors=source_errors,
        breadth_raw=breadth_raw,
        breadth_error=breadth_error,
    )


def _fmt_value(field: str, value: Any) -> str:
    if value is None:
        return "—"
    if field == "price":
        return f"{value:.4f}"
    if field == "pct_chg":
        return f"{value:+.2f}%"
    if field == "amount":
        return f"{value:,.0f}"
    return str(value)


def render_markdown_report(report: dict[str, Any]) -> str:
    lines: list[str] = []
    trade_date = report.get("trade_date") or "—"
    lines.append(f"# 多源行情抽样交叉校验报告（{trade_date}）")
    lines.append("")
    lines.append(f"- 生成时间：{report.get('generated_at') or '—'}")
    lines.append(f"- 交易日：{trade_date}")
    market = report.get("market_status") or {}
    lines.append(f"- 市场状态：{market.get('label') or '—'}（is_trading={market.get('is_trading')}）")
    lines.append("")
    lines.append("## 数据源可用性")
    lines.append("")
    lines.append("| 数据源 | 可用 | 样本数 | 错误 |")
    lines.append("|---|---|---|---|")
    for name, info in (report.get("sources") or {}).items():
        error = str(info.get("error") or "—").replace("|", "\\|").replace("\n", " ")
        lines.append(f"| {name} | {'是' if info.get('available') else '否'} | {info.get('count', 0)} | {error[:180]} |")
    lines.append("")
    lines.append("## 行情抽样对比")
    lines.append("")
    for key, block in (report.get("comparisons") or {}).items():
        summary = block.get("summary") or {}
        lines.append(f"### {block.get('primary')} vs {block.get('secondary')}（`{key}`）")
        lines.append("")
        if not summary.get("available"):
            lines.append("> 该对比源不可用或样本为空，未生成行级对比。")
            lines.append("")
            continue
        lines.append(
            f"样本 {summary.get('symbols', 0)} 个：一致 {summary.get('match', 0)} / 差异 {summary.get('diff', 0)} / 缺失 {summary.get('missing', 0)}。"
        )
        lines.append("")
        lines.append("| 标的 | 类型 | 字段 | 主源 | 对照源 | 绝对差 | 相对差% | 状态 |")
        lines.append("|---|---|---|---:|---:|---:|---:|---|")
        for row in block.get("rows") or []:
            for field, result in (row.get("fields") or {}).items():
                lines.append(
                    f"| {row.get('name')}（{row.get('symbol')}） | {row.get('kind')} | {field} "
                    f"| {_fmt_value(field, result.get('primary'))} | {_fmt_value(field, result.get('secondary'))} "
                    f"| {result.get('diff') if result.get('diff') is not None else '—'} "
                    f"| {result.get('diff_pct') if result.get('diff_pct') is not None else '—'} "
                    f"| {result.get('status')} |"
                )
        lines.append("")
    breadth = report.get("breadth_consistency") or {}
    lines.append("## 市场广度 / 涨跌停内部一致性")
    lines.append("")
    if not breadth.get("available"):
        lines.append(f"> 东财广度不可用：{breadth.get('error') or '—'}")
        lines.append("")
    else:
        lines.append("| 检查项 | 通过 | 详情 |")
        lines.append("|---|---|---|")
        for item in breadth.get("checks") or []:
            lines.append(f"| {item.get('name')} | {'✅' if item.get('ok') else '❌'} | {item.get('detail')} |")
        lines.append("")
    lines.append("## 口径与限制")
    lines.append("")
    for note in report.get("notes") or []:
        lines.append(f"- {note}")
    lines.append("")
    return "\n".join(lines)
