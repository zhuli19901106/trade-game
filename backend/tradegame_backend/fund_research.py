"""Fund deep research (S5-003): style-box proxy, rating explanation, peer comparison.

All outputs are explicitly labeled as methodology demonstrations, not official
Morningstar ratings or style boxes. Data sources:
- overview/NAV history: ``FundService`` (Eastmoney public fund endpoints)
- fund type + top-10 holdings: ``EastmoneyEtfProvider.fetch_etf_profile``
- holdings quotes (market cap / PE / PB): ``TencentProvider.get_quotes``

Force-demo mode never touches the network and returns deterministic synthetic
research fields marked ``is_demo=true``.
"""

from __future__ import annotations

import math
import random
import re
import threading
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from typing import Any

import pandas as pd

from .errors import NotFoundError, ServiceError
from .etf_data import EastmoneyEtfProvider
from .providers import ProviderError, ProviderRegistry, iso_now
from .realtime import TencentProvider, get_market_status

NEUTRAL_GROUP_NOTE = (
    "同类组为本地目录的 5 个粗分类（主动权益 / 指数基金 / 债券 / 商品 / QDII），"
    "不是晨星（Morningstar）类别；每类样本仅 1–4 只，排名/分位只用于教学演示，不具统计代表性。"
)

RATING_METHOD = (
    "本页教学星级 = 本页真实基金样本内近 3 年夏普比率分位排名"
    "（前 20% 5 星、20–40% 4 星、40–60% 3 星、60–80% 2 星、80–100% 1 星）；"
    "不是晨星（Morningstar）官方评级，未使用晨星 3/5/10 年风险调整收益、同类分类与星级分布统计修正。"
)

STYLE_CODES = {"110022", "005827", "003096", "519736", "161725"}
STYLE_THRESHOLDS = {
    "large_mcap_yi": 1500.0,
    "mid_mcap_yi": 500.0,
    "growth_pe": 30.0,
    "value_pe": 15.0,
    "growth_secondary_pe": 20.0,
    "growth_secondary_pb": 4.0,
    "value_secondary_pe": 20.0,
    "value_secondary_pb": 1.5,
}
STYLE_METHOD = (
    "简化风格箱（方法演示，非晨星官方风格箱）：基于基金季报前十大股票持仓与腾讯行情快照，"
    "按持仓权重取加权中位数——总市值 ≥1500 亿为大盘、≥500 亿为中盘、<500 亿为小盘；"
    "PE ≥30 或（PE ≥20 且 PB ≥4）为成长，PE ≤15 或（PE ≤20 且 PB ≤1.5）为价值，其余为平衡。"
    "阈值与分类为本项目教学设定，并非晨星方法。"
)
STYLE_CAVEATS = [
    "仅使用季报前十大股票持仓（披露滞后、非完整组合），未覆盖债券/现金/衍生品与全部持仓，存在前十大集中度偏差。",
    "市值/PE/PB 来自腾讯行情快照（加权中位数，PE/PB≤0 或缺失不计入），不是基金公司披露的组合风格数据；港股 PB 常缺失，非 A/H 股持仓不参与计算。",
    "阈值（大盘 1500 亿/中盘 500 亿、成长/价值 PE·PB 分界）为本项目教学设定，不是晨星风格箱；更换阈值或报告期可能改变格子，结果不代表未来风格。",
]

PEER_METRICS: tuple[tuple[str, str, bool], ...] = (
    ("return_1y", "近 1 年收益", True),
    ("return_3y_annualized", "近 3 年年化", True),
    ("sharpe", "夏普比率", True),
    ("max_drawdown", "最大回撤", True),
    ("fee_rate", "管理费率", False),
)

RISK_FREE_RATE = 0.02


def weighted_median(pairs: list[tuple[float | None, float | None]]) -> float | None:
    cleaned = [
        (float(value), float(weight))
        for value, weight in pairs
        if value is not None and weight is not None and weight > 0 and value == value
    ]
    if not cleaned:
        return None
    cleaned.sort(key=lambda item: item[0])
    total = sum(weight for _, weight in cleaned)
    cumulative = 0.0
    for value, weight in cleaned:
        cumulative += weight
        if cumulative >= total / 2.0:
            return value
    return cleaned[-1][0]


def _holding_symbol(code: str | None) -> str | None:
    text = str(code or "").strip()
    if re.fullmatch(r"\d{6}", text):
        prefix = "sh." if text[0] in ("6", "5", "9") else "sz."
        return prefix + text
    if re.fullmatch(r"\d{5}", text):
        return "hk." + text
    return None


def build_risk_stats(cumulative_nav: dict[str, float] | None) -> dict[str, Any]:
    empty = {
        "return_3y_annualized": None,
        "annualized_vol": None,
        "sharpe": None,
        "sortino": None,
        "max_drawdown": None,
        "calmar": None,
        "positive_day_ratio": None,
        "best_day": None,
        "worst_day": None,
        "trading_days": 0,
        "start": None,
        "end": None,
        "risk_free_rate": RISK_FREE_RATE,
        "basis": "累计净值日频，近 3 年自然日窗口（约 3×365+7 天），252 交易日年化；无风险利率 2%",
    }
    if not cumulative_nav:
        return empty
    series = pd.Series(
        {pd.Timestamp(day): float(value) for day, value in cumulative_nav.items() if value and value > 0},
        dtype=float,
    ).sort_index()
    if len(series) < 2:
        return empty
    end = series.index[-1]
    cutoff = end - pd.Timedelta(days=3 * 365 + 7)
    series = series[series.index >= cutoff]
    if len(series) < 2:
        return empty
    trading_days = int(len(series) - 1)
    total_return = float(series.iloc[-1] / series.iloc[0] - 1.0)
    annualized = (1.0 + total_return) ** (252.0 / trading_days) - 1.0
    daily = series.pct_change().dropna()
    vol = float(daily.std(ddof=1) * math.sqrt(252.0)) if len(daily) > 1 else None
    sharpe = (
        (annualized - RISK_FREE_RATE) / vol if vol is not None and vol > 0 else None
    )
    running_max = series.cummax()
    drawdown = series / running_max - 1.0
    max_drawdown = float(drawdown.min())
    calmar = annualized / abs(max_drawdown) if max_drawdown < 0 else None
    downside = None
    if len(daily) > 0:
        excess = daily - RISK_FREE_RATE / 252.0
        downside = float(
            math.sqrt(float(((excess.clip(upper=0.0)) ** 2).mean())) * math.sqrt(252.0)
        )
    sortino = (
        (annualized - RISK_FREE_RATE) / downside
        if downside is not None and downside > 0
        else None
    )
    return {
        "return_3y_annualized": round(annualized, 4),
        "annualized_vol": round(vol, 4) if vol is not None else None,
        "sharpe": round(sharpe, 4) if sharpe is not None else None,
        "sortino": round(sortino, 4) if sortino is not None else None,
        "max_drawdown": round(max_drawdown, 4),
        "calmar": round(calmar, 4) if calmar is not None else None,
        "positive_day_ratio": round(float((daily > 0).mean()), 4) if len(daily) > 0 else None,
        "best_day": round(float(daily.max()), 4) if len(daily) > 0 else None,
        "worst_day": round(float(daily.min()), 4) if len(daily) > 0 else None,
        "trading_days": trading_days,
        "start": series.index[0].strftime("%Y-%m-%d"),
        "end": series.index[-1].strftime("%Y-%m-%d"),
        "risk_free_rate": RISK_FREE_RATE,
        "basis": empty["basis"],
    }


def _metric_value(row: dict[str, Any], key: str) -> float | None:
    value = row.get(key)
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if number == number else None


def build_peer_comparison(
    overview: dict[str, Any], selected: dict[str, Any]
) -> dict[str, Any]:
    category = selected["category"]
    same_group = [
        fund
        for fund in overview.get("funds", [])
        if fund.get("category") == category
        and bool(fund.get("is_demo")) == bool(selected.get("is_demo"))
    ]
    if not same_group:
        same_group = [selected]
    rows: list[dict[str, Any]] = []
    for fund in same_group:
        metrics = fund.get("metrics") or {}
        rows.append(
            {
                "symbol": fund["symbol"],
                "code": fund["code"],
                "name": fund["name"],
                "is_demo": bool(fund.get("is_demo")),
                "stale": bool(fund.get("stale")),
                "managers": fund.get("managers") or [],
                "aum": fund.get("aum"),
                "aum_date": fund.get("aum_date"),
                "fee_rate": fund.get("fee_rate"),
                "custody_fee": fund.get("custody_fee"),
                "sales_service_fee": fund.get("sales_service_fee"),
                "rating": fund.get("rating"),
                "rating_note": fund.get("rating_note"),
                "return_1m": metrics.get("return_1m"),
                "return_3m": metrics.get("return_3m"),
                "return_6m": metrics.get("return_6m"),
                "return_1y": metrics.get("return_1y"),
                "return_3y_annualized": metrics.get("return_3y_annualized"),
                "annualized_vol": metrics.get("annualized_vol"),
                "max_drawdown": metrics.get("max_drawdown"),
                "sharpe": metrics.get("sharpe"),
                "calmar": metrics.get("calmar"),
                "selected": fund["code"] == selected["code"],
                "ranks": {},
            }
        )
    for key, _label, higher_better in PEER_METRICS:
        valid = [
            (row["code"], _metric_value(row, key))
            for row in rows
            if _metric_value(row, key) is not None
        ]
        valid_sorted = sorted(
            valid, key=lambda item: item[1], reverse=higher_better
        )
        previous: float | None = None
        current_rank = 0
        for position, (code, value) in enumerate(valid_sorted, start=1):
            # Standard competition ranking: equal values share the better rank
            # (e.g. four identical fees all rank 1/4 instead of arbitrary 1–4).
            if previous is None or abs(value - previous) > 1e-9:
                current_rank = position
                previous = value
            row = next(item for item in rows if item["code"] == code)
            row["ranks"][key] = {"rank": current_rank, "total": len(valid_sorted)}
    rows.sort(
        key=lambda row: (
            _metric_value(row, "return_3y_annualized") is None,
            -(_metric_value(row, "return_3y_annualized") or 0.0),
        )
    )
    return {
        "group": category,
        "label": f"{category} · 本页同类组（{len(rows)} 只）",
        "size": len(rows),
        "rows": rows,
        "note": NEUTRAL_GROUP_NOTE if len(rows) < 3 else (
            "同类组为本地目录粗分类（非晨星类别），样本较少，排名/分位仅用于教学演示。"
        ),
    }


class FundResearchService:
    PROFILE_TTL_TRADING = 6 * 3600.0
    PROFILE_TTL_CLOSED = 24 * 3600.0
    QUOTE_TTL_TRADING = 300.0
    QUOTE_TTL_CLOSED = 3600.0

    def __init__(
        self,
        settings,
        registry: ProviderRegistry | None,
        funds,
        provider: EastmoneyEtfProvider | None = None,
        tencent: TencentProvider | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.funds = funds
        self.provider = provider or EastmoneyEtfProvider()
        self.tencent = tencent or TencentProvider()
        self._profile_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._quote_cache: dict[tuple[str, ...], tuple[float, dict[str, Any]]] = {}
        self._manager_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _ttl(trading: float, closed: float) -> float:
        try:
            trading_now = bool(get_market_status().get("is_trading"))
        except Exception:  # noqa: BLE001
            trading_now = False
        return trading if trading_now else closed

    def _profile_for(self, code: str) -> tuple[dict[str, Any], bool]:
        now = time.time()
        with self._lock:
            cached = self._profile_cache.get(code)
        ttl = self._ttl(self.PROFILE_TTL_TRADING, self.PROFILE_TTL_CLOSED)
        if cached is not None and now - cached[0] <= ttl:
            return cached[1], False
        if self.registry is not None and not self.registry.available("eastmoney_fund"):
            if cached is not None:
                return cached[1], True
            raise ProviderError("基金数据源处于冷却期")
        started = time.perf_counter()
        try:
            dataset = self.provider.fetch_etf_profile(code)
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_ok("eastmoney_fund", elapsed, note=f"基金 {code} 深度档案")
            with self._lock:
                self._profile_cache[code] = (time.time(), dataset)
            return dataset, False
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_error(
                    "eastmoney_fund", str(exc), elapsed, cooldown_seconds=120.0
                )
            if cached is not None:
                return cached[1], True
            raise

    def _quotes_for(self, symbols: list[str]) -> tuple[dict[str, Any] | None, bool, str | None]:
        if not symbols:
            return {}, False, None
        key = tuple(sorted(set(symbols)))
        now = time.time()
        with self._lock:
            cached = self._quote_cache.get(key)
        ttl = self._ttl(self.QUOTE_TTL_TRADING, self.QUOTE_TTL_CLOSED)
        if cached is not None and now - cached[0] <= ttl:
            return cached[1], False, None
        if self.registry is not None and not self.registry.available("tencent"):
            if cached is not None:
                return cached[1], True, None
            return None, False, "腾讯行情处于冷却期"
        started = time.perf_counter()
        try:
            quotes = self.tencent.get_quotes(list(key))
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_ok("tencent", elapsed, note="基金持仓风格代理行情")
            with self._lock:
                self._quote_cache[key] = (time.time(), quotes)
            return quotes, False, None
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_error("tencent", str(exc), elapsed)
            if cached is not None:
                return cached[1], True, None
            return None, False, str(exc)[:120]

    def _real_style_box(
        self,
        selected: dict[str, Any],
        profile_data: dict[str, Any] | None,
        profile_error: str | None,
        profile_stale: bool,
    ) -> dict[str, Any]:
        base: dict[str, Any] = {
            "available": False,
            "size": None,
            "style": None,
            "size_key": None,
            "style_key": None,
            "metrics": {},
            "holdings_preview": [],
            "report_date": None,
            "fund_type": None,
            "method": STYLE_METHOD,
            "thresholds": STYLE_THRESHOLDS,
            "caveats": STYLE_CAVEATS,
            "not_official": True,
            "is_demo": False,
            "stale": bool(profile_stale),
            "reason": None,
        }
        if profile_data is None:
            base["reason"] = (
                f"基金档案/持仓数据暂不可用（{(profile_error or '未知原因')[:100]}），未计算简化风格箱。"
            )
            return base
        basic = profile_data.get("basic") or {}
        fund_type = basic.get("fund_type") or ""
        base["fund_type"] = fund_type or None
        equity_like = any(
            token in fund_type for token in ("股票型", "混合型-偏股", "指数型-股票")
        )
        if not equity_like:
            base["reason"] = (
                f"基金类型为「{fund_type or '未知'}」，不适用股票风格箱（方法演示仅覆盖权益类基金）。"
            )
            return base
        holdings = profile_data.get("holdings")
        items = (holdings or {}).get("items") or []
        if not items:
            base["reason"] = "基金档案未披露股票前十大持仓，无法计算简化风格箱。"
            return base
        base["report_date"] = holdings.get("report_date")
        top10_weight = sum(
            float(item.get("weight_pct") or 0.0)
            for item in items
            if item.get("weight_pct") is not None
        )
        base["metrics"]["top10_weight_pct"] = round(top10_weight, 2)
        if top10_weight < 15.0:
            base["reason"] = (
                f"季报股票前十大合计权重仅 {top10_weight:.2f}%，可能主要持有目标 ETF 或高度分散，"
                "不足以用前十大股票推断风格（非晨星风格箱）。"
            )
            return base
        symbol_map: list[tuple[dict[str, Any], str | None]] = [
            (item, _holding_symbol(item.get("code"))) for item in items
        ]
        symbols = [symbol for _, symbol in symbol_map if symbol]
        quotes, quote_stale, quote_error = self._quotes_for(symbols)
        if quotes is None:
            base["stale"] = bool(profile_stale or quote_stale)
            base["reason"] = f"持仓行情暂不可用（{quote_error or '未知原因'}），无法计算风格代理。"
            return base
        preview: list[dict[str, Any]] = []
        mcap_pairs: list[tuple[float | None, float | None]] = []
        pe_pairs: list[tuple[float | None, float | None]] = []
        pb_pairs: list[tuple[float | None, float | None]] = []
        matched_weight = 0.0
        matched_count = 0
        for item, symbol in symbol_map:
            weight = item.get("weight_pct")
            quote = quotes.get(symbol) if symbol else None
            mcap_yi = None
            pe = None
            pb = None
            if quote:
                cap = quote.get("total_market_cap")
                mcap_yi = float(cap) / 1e8 if cap is not None and float(cap) > 0 else None
                raw_pe = quote.get("pe")
                pe = float(raw_pe) if raw_pe is not None and float(raw_pe) > 0 else None
                raw_pb = quote.get("pb")
                pb = float(raw_pb) if raw_pb is not None and float(raw_pb) > 0 else None
                if mcap_yi is not None:
                    matched_count += 1
                    matched_weight += float(weight or 0.0)
                    mcap_pairs.append((mcap_yi, weight))
                    pe_pairs.append((pe, weight))
                    pb_pairs.append((pb, weight))
            preview.append(
                {
                    "code": item.get("code"),
                    "name": item.get("name"),
                    "weight_pct": weight,
                    "symbol": symbol,
                    "market_cap_yi": round(mcap_yi, 2) if mcap_yi is not None else None,
                    "pe": round(pe, 2) if pe is not None else None,
                    "pb": round(pb, 2) if pb is not None else None,
                    "matched": bool(quote and mcap_yi is not None),
                }
            )
        base["holdings_preview"] = preview
        base["metrics"].update(
            {
                "matched_holdings": matched_count,
                "matched_weight_pct": round(matched_weight, 2),
            }
        )
        if matched_count < 3 or not mcap_pairs:
            base["stale"] = bool(profile_stale or quote_stale)
            base["reason"] = (
                f"可匹配行情的前十大持仓仅 {matched_count} 只（需至少 3 只），无法计算可靠风格代理。"
            )
            return base
        mcap_median = weighted_median(mcap_pairs)
        pe_median = weighted_median(pe_pairs)
        pb_median = weighted_median(pb_pairs)
        if mcap_median is None:
            base["stale"] = bool(profile_stale or quote_stale)
            base["reason"] = "持仓市值数据不足，无法计算风格代理。"
            return base
        if mcap_median >= STYLE_THRESHOLDS["large_mcap_yi"]:
            size_key, size_label = "large", "大盘"
        elif mcap_median >= STYLE_THRESHOLDS["mid_mcap_yi"]:
            size_key, size_label = "mid", "中盘"
        else:
            size_key, size_label = "small", "小盘"
        if pe_median is None:
            style_key, style_label = "blend", "平衡"
        elif pe_median >= STYLE_THRESHOLDS["growth_pe"] or (
            pe_median >= STYLE_THRESHOLDS["growth_secondary_pe"]
            and pb_median is not None
            and pb_median >= STYLE_THRESHOLDS["growth_secondary_pb"]
        ):
            style_key, style_label = "growth", "成长"
        elif pe_median <= STYLE_THRESHOLDS["value_pe"] or (
            pe_median <= STYLE_THRESHOLDS["value_secondary_pe"]
            and pb_median is not None
            and pb_median <= STYLE_THRESHOLDS["value_secondary_pb"]
        ):
            style_key, style_label = "value", "价值"
        else:
            style_key, style_label = "blend", "平衡"
        base.update(
            {
                "available": True,
                "size": size_label,
                "style": style_label,
                "size_key": size_key,
                "style_key": style_key,
                "metrics": {
                    **base["metrics"],
                    "weighted_median_market_cap_yi": round(mcap_median, 2),
                    "weighted_median_pe": round(pe_median, 2) if pe_median is not None else None,
                    "weighted_median_pb": round(pb_median, 2) if pb_median is not None else None,
                },
                "reason": None,
                "stale": bool(profile_stale or quote_stale),
            }
        )
        return base

    def _demo_style_box(self, selected: dict[str, Any]) -> dict[str, Any]:
        code = selected["code"]
        base: dict[str, Any] = {
            "available": False,
            "size": None,
            "style": None,
            "size_key": None,
            "style_key": None,
            "metrics": {},
            "holdings_preview": [],
            "report_date": None,
            "fund_type": "演示基金类型",
            "method": STYLE_METHOD,
            "thresholds": STYLE_THRESHOLDS,
            "caveats": STYLE_CAVEATS + ["当前为演示数据：风格箱为程序模拟，仅用于界面演示。"],
            "not_official": True,
            "is_demo": True,
            "stale": False,
            "reason": None,
        }
        if code not in STYLE_CODES:
            base["reason"] = (
                "演示数据：该基金类型（债券/商品/QDII/ETF 联接）不适用股票风格箱，"
                "或缺少可用于代理的前十大持仓。"
            )
            return base
        seed = zlib.crc32(selected["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = random.Random(seed)
        size_key = rng.choice(["large", "mid"])
        style_key = rng.choice(["growth", "blend", "value"])
        size_label = {"large": "大盘", "mid": "中盘", "small": "小盘"}[size_key]
        style_label = {"growth": "成长", "blend": "平衡", "value": "价值"}[style_key]
        mcap = {"large": round(rng.uniform(2200, 6000), 2), "mid": round(rng.uniform(550, 1500), 2)}[size_key]
        pe = {"growth": round(rng.uniform(32, 55), 2), "blend": round(rng.uniform(16, 28), 2), "value": round(rng.uniform(8, 14), 2)}[style_key]
        pb = {"growth": round(rng.uniform(4.5, 8.0), 2), "blend": round(rng.uniform(1.8, 3.5), 2), "value": round(rng.uniform(0.8, 1.4), 2)}[style_key]
        preview = []
        weights = [round(max(2.0, 9.0 - 0.65 * index) + rng.uniform(-0.3, 0.3), 2) for index in range(10)]
        for index, weight in enumerate(weights, start=1):
            preview.append(
                {
                    "code": f"D{rng.randint(100000, 999999)}",
                    "name": f"演示成分股 {index:02d}",
                    "weight_pct": weight,
                    "symbol": "demo",
                    "market_cap_yi": round(mcap * rng.uniform(0.5, 1.8), 2),
                    "pe": round(max(3.0, pe * rng.uniform(0.6, 1.5)), 2),
                    "pb": round(max(0.4, pb * rng.uniform(0.6, 1.5)), 2),
                    "matched": True,
                }
            )
        base.update(
            {
                "available": True,
                "size": size_label,
                "style": style_label,
                "size_key": size_key,
                "style_key": style_key,
                "metrics": {
                    "weighted_median_market_cap_yi": mcap,
                    "weighted_median_pe": pe,
                    "weighted_median_pb": pb,
                    "matched_holdings": 10,
                    "matched_weight_pct": round(sum(weights), 2),
                    "top10_weight_pct": round(sum(weights), 2),
                },
                "holdings_preview": preview,
                "report_date": f"{date.today().year}-09-30",
            }
        )
        return base

    def _rating_explanation(
        self, overview: dict[str, Any], selected: dict[str, Any], peers: dict[str, Any]
    ) -> dict[str, Any]:
        peer_row = next(
            (row for row in peers.get("rows", []) if row["code"] == selected["code"]), None
        )
        peer_sharpe = (peer_row or {}).get("ranks", {}).get("sharpe")
        data: dict[str, Any] = {
            "rating": selected.get("rating"),
            "rating_note": selected.get("rating_note"),
            "not_official": True,
            "method": RATING_METHOD,
            "sample_rank": None,
            "sample_size": 0,
            "sample_percentile": None,
            "peer_group": selected.get("category"),
            "peer_rank": peer_sharpe.get("rank") if peer_sharpe else None,
            "peer_total": peer_sharpe.get("total") if peer_sharpe else None,
            "explanation": "",
            "missing_for_official": [
                "晨星同类分类（Morningstar Category）与标准化收益分布",
                "3 年 / 5 年 / 10 年多周期风险调整收益与统计修正",
                "风格调整、费用调整与星级分布校正",
                "基金经理任职年限/变更历史与规模变动历史",
            ],
        }
        if selected.get("is_demo"):
            data["explanation"] = (
                "当前为演示基金：星级是程序模拟的演示星级（3–5 星），不代表真实评级；"
                "真实数据可用时将按本页真实基金样本内近 3 年夏普分位计算教学星级。"
            )
            return data
        rankable = [
            fund
            for fund in overview.get("funds", [])
            if not fund.get("is_demo")
            and (fund.get("metrics") or {}).get("sharpe") is not None
        ]
        ranked = sorted(
            rankable, key=lambda fund: float(fund["metrics"]["sharpe"]), reverse=True
        )
        codes = [fund["code"] for fund in ranked]
        data["sample_size"] = len(ranked)
        if selected["code"] in codes and len(ranked) >= 3:
            rank = codes.index(selected["code"]) + 1
            percentile = rank / len(ranked)
            data["sample_rank"] = rank
            data["sample_percentile"] = round(percentile, 4)
            rating = selected.get("rating")
            peer_text = (
                f"在同类组（{peers['size']} 只）中夏普排名 {peer_sharpe['rank']}/{peer_sharpe['total']}，"
                if peer_sharpe
                else "同类组夏普样本不足，"
            )
            data["explanation"] = (
                f"本页 {len(ranked)} 只真实基金中近 3 年夏普排名 {rank}/{len(ranked)}"
                f"（分位 {percentile:.0%}），按分位对应教学星级 {rating if rating is not None else '—'} 星；"
                f"{peer_text}但该同类排名不改变星级计算（样本过小）。"
                "教学星级不是晨星官方评级，也不是买入信号；晨星评级还涉及 3/5/10 年风险调整收益分布与统计修正，本页未复现。"
            )
        else:
            data["explanation"] = (
                f"本页真实基金样本不足 3 只或缺少夏普比率，未计算教学星级。{RATING_METHOD}"
            )
        return data

    MANAGER_CAVEATS = [
        "基金经理变动与任职回报来自东方财富公开页面（jjjl），展示的是本基金层面的任职区间；历史任职回报不代表未来，经理变更可能影响基金风格与持仓。",
        "多经理共管时区间可能重叠；经理姓名、任职期间以基金公司公告与最新披露为准。",
    ]
    MANAGER_PROFILE_NOTE = (
        "从业年限为基金经理全职业生涯（源站展示文本），在管规模为源站展示值（可能包含共管基金，并非本基金规模）；"
        "任期收益 / 同类平均 / 沪深300 为源站展示的百分比，非官方认证或未来收益承诺，以基金公司公告为准。"
    )
    SCALE_NOTE = (
        "近 5 个季度净资产规模与环比（东财 pingzhongdata Data_fluctuationScale）；季度披露、可能滞后，与净值日期不同步。"
    )

    def _manager_history_for(self, code: str) -> tuple[list[dict[str, Any]], bool]:
        now = time.time()
        with self._lock:
            cached = self._manager_cache.get(code)
        ttl = self._ttl(self.PROFILE_TTL_TRADING, self.PROFILE_TTL_CLOSED)
        if cached is not None and now - cached[0] <= ttl:
            return cached[1], False
        fetch = getattr(self.provider, "fetch_manager_history", None)
        if fetch is None:
            raise ProviderError("数据源不支持基金经理变动历史")
        try:
            items = fetch(code)
            with self._lock:
                self._manager_cache[code] = (time.time(), items)
            return items, False
        except Exception:
            if cached is not None:
                return cached[1], True
            raise

    def _manager_profiles_block(
        self, series_info: dict[str, Any], selected: dict[str, Any]
    ) -> dict[str, Any]:
        block: dict[str, Any] = {
            "available": False,
            "items": [],
            "source": None,
            "source_label": None,
            "is_demo": False,
            "stale": bool(series_info.get("stale")),
            "reason": None,
            "note": self.MANAGER_PROFILE_NOTE,
        }
        if bool(series_info.get("is_demo")) and not selected.get("is_demo"):
            block["reason"] = "净值序列回退演示，未取得真实经理详情。"
            return block
        items: list[dict[str, Any]] = []
        for detail in series_info.get("manager_details") or []:
            if not isinstance(detail, dict):
                continue
            name = str(detail.get("name") or "").strip()
            if not name:
                continue
            values: list[float | None] = []
            for value in detail.get("profit_values") or []:
                try:
                    number = float(value)
                    values.append(round(number, 2) if number == number else None)
                except (TypeError, ValueError):
                    values.append(None)
            items.append(
                {
                    "name": name,
                    "work_time": detail.get("work_time"),
                    "fund_size": detail.get("fund_size"),
                    "profit_categories": list(detail.get("profit_categories") or []),
                    "profit_values": values,
                    "profit_date": detail.get("profit_date"),
                }
            )
        if not items:
            names = [str(name) for name in (selected.get("managers") or []) if str(name).strip()]
            if names:
                items = [
                    {
                        "name": name,
                        "work_time": None,
                        "fund_size": None,
                        "profit_categories": [],
                        "profit_values": [],
                        "profit_date": None,
                    }
                    for name in names
                ]
                block["available"] = True
                block["source"] = "eastmoney_fund"
                block["source_label"] = "东方财富（基金总览）"
                block["note"] = (
                    "仅有现任经理姓名；从业年限/在管规模/任期收益暂未取得"
                    "（pingzhongdata 无 Data_currentFundManager 详情），不以其他字段填充。"
                )
                return block
            block["reason"] = "未取得现任基金经理详情。"
            return block
        block.update(
            {
                "available": True,
                "items": items,
                "source": "eastmoney_fund",
                "source_label": "东方财富（pingzhongdata 现任基金经理）",
            }
        )
        return block

    def _manager_history_block(self, code: str) -> dict[str, Any]:
        block: dict[str, Any] = {
            "available": False,
            "items": [],
            "source": None,
            "source_label": None,
            "is_demo": False,
            "stale": False,
            "reason": None,
            "caveats": list(self.MANAGER_CAVEATS),
        }
        try:
            items, stale = self._manager_history_for(code)
        except Exception as exc:  # noqa: BLE001 - optional history block
            block["reason"] = f"基金经理变动历史暂不可用（{str(exc)[:100]}）。"
            return block
        if not items:
            block["reason"] = "页面未返回基金经理变动记录。"
            return block
        block.update(
            {
                "available": True,
                "items": items,
                "source": "eastmoney_fund",
                "source_label": "东方财富（基金经理变动）",
                "stale": stale,
            }
        )
        return block

    def _scale_history_block(
        self, series_info: dict[str, Any], selected: dict[str, Any]
    ) -> dict[str, Any]:
        block: dict[str, Any] = {
            "available": False,
            "items": [],
            "source": None,
            "source_label": None,
            "is_demo": False,
            "stale": bool(series_info.get("stale")),
            "reason": None,
            "note": self.SCALE_NOTE,
        }
        if bool(series_info.get("is_demo")) and not selected.get("is_demo"):
            block["reason"] = "净值序列回退演示，未取得真实规模历史。"
            return block
        items: list[dict[str, Any]] = []
        for item in series_info.get("scale_history") or []:
            if not isinstance(item, dict):
                continue
            day = str(item.get("date") or "").strip()
            if not day:
                continue
            try:
                aum = float(item.get("aum_yi")) if item.get("aum_yi") is not None else None
            except (TypeError, ValueError):
                aum = None
            items.append(
                {
                    "date": day,
                    "aum_yi": round(aum, 2) if aum is not None else None,
                    "mom": item.get("mom"),
                }
            )
        if not items:
            block["reason"] = "未取得规模变动历史（pingzhongdata 无 Data_fluctuationScale）。"
            return block
        block.update(
            {
                "available": True,
                "items": items,
                "source": "eastmoney_fund",
                "source_label": "东方财富（pingzhongdata 规模变动）",
            }
        )
        return block

    @staticmethod
    def _demo_manager_profiles(selected: dict[str, Any]) -> dict[str, Any]:
        seed = zlib.crc32(selected["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = random.Random(seed + 17)
        names = [str(name) for name in (selected.get("managers") or []) if str(name).strip()] or ["演示经理"]
        items = []
        for name in names:
            items.append(
                {
                    "name": name,
                    "work_time": f"{5 + seed % 10}年又{20 + seed % 300}天",
                    "fund_size": f"{rng.uniform(20, 300):.2f}亿({1 + seed % 6}只基金)",
                    "profit_categories": ["任期收益", "同类平均", "沪深300"],
                    "profit_values": [
                        round(rng.uniform(-20, 80), 2),
                        round(rng.uniform(-10, 30), 2),
                        round(rng.uniform(-10, 25), 2),
                    ],
                    "profit_date": date.today().isoformat(),
                }
            )
        return {
            "available": True,
            "items": items,
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "reason": None,
            "note": "演示经理资料（程序模拟，不代表真实经理履历或业绩）；" + FundResearchService.MANAGER_PROFILE_NOTE,
        }

    @staticmethod
    def _demo_manager_history(selected: dict[str, Any]) -> dict[str, Any]:
        seed = zlib.crc32(selected["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = random.Random(seed + 31)
        names = [str(name) for name in (selected.get("managers") or []) if str(name).strip()] or ["演示经理"]
        items = [
            {
                "start_date": "2024-03-01",
                "end_date": None,
                "is_current": True,
                "managers": names,
                "tenure_text": "2年又295天",
                "return_pct": round(rng.uniform(-8, 25), 2),
            },
            {
                "start_date": "2019-06-01",
                "end_date": "2024-02-29",
                "is_current": False,
                "managers": [names[0]],
                "tenure_text": "4年又273天",
                "return_pct": round(rng.uniform(-15, 60), 2),
            },
        ]
        return {
            "available": True,
            "items": items,
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "reason": None,
            "caveats": list(FundResearchService.MANAGER_CAVEATS)
            + ["当前为演示数据：经理变动与任职回报为程序模拟。"],
        }

    @staticmethod
    def _demo_scale_history(selected: dict[str, Any]) -> dict[str, Any]:
        seed = zlib.crc32(selected["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = random.Random(seed + 47)
        dates = ["2025-09-30", "2025-12-31", "2026-03-31", "2026-06-30", "2026-09-30"]
        value = rng.uniform(20, 180)
        items = []
        previous = None
        for day in dates:
            value = max(5.0, value * rng.uniform(0.85, 1.15))
            mom = (
                f"{(value / previous - 1.0) * 100:+.2f}%"
                if previous is not None and previous > 0
                else None
            )
            items.append({"date": day, "aum_yi": round(value, 2), "mom": mom})
            previous = value
        return {
            "available": True,
            "items": items,
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "reason": None,
            "note": "演示规模历史（程序模拟，不代表真实基金规模）；" + FundResearchService.SCALE_NOTE,
        }

    def compare(self, codes: list[str]) -> dict[str, Any]:
        cleaned: list[str] = []
        for raw in codes or []:
            text = str(raw or "").strip()
            if text.startswith("fund."):
                text = text[5:]
            if not text:
                continue
            if text not in cleaned:
                cleaned.append(text)
        if len(cleaned) < 2:
            raise ServiceError("请选择 2–4 只不同的基金进行对比")
        if len(cleaned) > 4:
            raise ServiceError("基金对比最多选择 4 只，请减少勾选")
        for code in cleaned:
            if self.funds.find_raw_fund(code) is None:
                raise NotFoundError(f"未找到基金：{code}")

        def build(code: str) -> dict[str, Any]:
            research = self.research(code)
            return {
                "fund": research["fund"],
                "risk_stats": research["risk_stats"],
                "rating_explanation": research["rating_explanation"],
                "style_box": research["style_box"],
                "manager_profiles": research["manager_profiles"],
                "manager_history": research["manager_history"],
                "scale_history": research["scale_history"],
                "is_demo": research["is_demo"],
                "stale": research["stale"],
            }

        with ThreadPoolExecutor(max_workers=min(4, len(cleaned))) as executor:
            items = list(executor.map(build, cleaned))
        any_demo = any(bool(item.get("is_demo")) for item in items)
        any_stale = any(bool(item.get("stale")) for item in items)
        return {
            "codes": cleaned,
            "items": items,
            "generated_at": iso_now(),
            "is_demo": any_demo,
            "stale": any_stale,
            "caveats": [
                "并排对比仅展示各基金在同一页面口径下的指标，不构成推荐或买卖建议；教学星级、同类组排名与风格标签均不预示未来表现。",
                "教学星级为当前本页真实基金样本内近 3 年夏普分位（方法演示，非晨星官方评级）；添加/移除「我的基金」会改变样本与星级。",
                "简化风格箱为季报前十大持仓的加权中位市值/PE/PB 代理（非晨星官方风格箱）；债券、商品、QDII、ETF 联接等不适用时会显示原因。",
                "各项数据可能来自缓存或演示回退（见各基金 is_demo/stale 标注）；费率、规模、经理与持仓以基金合同、定期报告与基金公司最新公告为准。",
            ],
            "disclaimer": (
                "基金对比为学习研究工具，所有指标为历史统计或方法演示，不构成投资建议；"
                "演示/缓存数据不得用于真实投资判断。"
            ),
        }

    def research(self, code: str) -> dict[str, Any]:
        raw = self.funds.find_raw_fund(code)
        if raw is None:
            raise NotFoundError(f"未找到基金：{code}")
        overview = self.funds.overview()
        selected = next(
            (fund for fund in overview.get("funds", []) if fund["code"] == code), None
        )
        if selected is None:
            raise NotFoundError(f"未找到基金：{code}")
        series_info = self.funds.research_series(code)
        risk_stats = build_risk_stats(series_info.get("cumulative_nav"))
        risk_stats["is_demo"] = bool(series_info.get("is_demo"))
        risk_stats["stale"] = bool(series_info.get("stale"))
        peers = build_peer_comparison(overview, selected)
        rating = self._rating_explanation(overview, selected, peers)
        data_notes: list[str] = []
        if selected.get("data_note"):
            data_notes.append(str(selected["data_note"]))
        if bool(selected.get("is_demo")):
            style_box = self._demo_style_box(selected)
        else:
            profile_data: dict[str, Any] | None = None
            profile_stale = False
            profile_error: str | None = None
            try:
                profile_data, profile_stale = self._profile_for(code)
            except Exception as exc:  # noqa: BLE001 - style box is optional on top of overview
                profile_error = str(exc)
                data_notes.append(f"基金档案/持仓获取失败：{profile_error[:120]}")
            style_box = self._real_style_box(
                selected, profile_data, profile_error, profile_stale
            )
            if profile_stale:
                data_notes.append("基金档案/持仓为上次成功缓存（可能滞后）。")
        if risk_stats.get("is_demo") and not selected.get("is_demo"):
            data_notes.append("近 3 年净值序列获取失败，风险调整收益暂用演示序列代替，请勿用于真实判断。")
        if bool(selected.get("is_demo")):
            manager_profiles = self._demo_manager_profiles(selected)
            manager_history = self._demo_manager_history(selected)
            scale_history = self._demo_scale_history(selected)
        else:
            manager_profiles = self._manager_profiles_block(series_info, selected)
            manager_history = self._manager_history_block(code)
            scale_history = self._scale_history_block(series_info, selected)
        metrics = selected.get("metrics") or {}
        fund_summary = {
            "symbol": selected["symbol"],
            "code": selected["code"],
            "name": selected["name"],
            "category": selected["category"],
            "company": selected.get("company"),
            "benchmark": selected.get("benchmark"),
            "risk": selected.get("risk"),
            "description": selected.get("description"),
            "managers": selected.get("managers") or [],
            "aum": selected.get("aum"),
            "aum_date": selected.get("aum_date"),
            "fee_rate": selected.get("fee_rate"),
            "custody_fee": selected.get("custody_fee"),
            "sales_service_fee": selected.get("sales_service_fee"),
            "rating": selected.get("rating"),
            "rating_note": selected.get("rating_note"),
            "is_demo": bool(selected.get("is_demo")),
            "stale": bool(selected.get("stale")),
            "data_note": selected.get("data_note"),
            "nav_date": selected.get("nav_date"),
            "latest_nav": selected.get("latest_nav"),
            "latest_cumulative_nav": selected.get("latest_cumulative_nav"),
            "return_1m": metrics.get("return_1m"),
            "return_3m": metrics.get("return_3m"),
            "return_6m": metrics.get("return_6m"),
            "return_1y": metrics.get("return_1y"),
            "return_3y_annualized": metrics.get("return_3y_annualized"),
            "annualized_vol": metrics.get("annualized_vol"),
            "max_drawdown": metrics.get("max_drawdown"),
            "sharpe": metrics.get("sharpe"),
            "calmar": metrics.get("calmar"),
        }
        caveats = [
            NEUTRAL_GROUP_NOTE,
            RATING_METHOD,
            STYLE_METHOD,
            "风险调整收益按近 3 年累计净值日频计算（无风险利率 2%，索提诺以 2% 为最低可接受收益）；短样本与历史区间不代表未来，演示/缓存行不得用于真实判断。",
            "经理资料（从业年限/在管规模/任期收益）为东财 pingzhongdata 源站展示口径（从业年限为全职业生涯、在管规模可能含共管基金）；基金经理变动与任职回报来自 jjjl 公开页面，历史回报不代表未来，以基金公司公告为准；规模历史仅 pingzhongdata 近 5 个季度、可能滞后；费率以基金合同与最新公告为准；本页仅用于学习研究，不构成投资建议。",
        ]
        return {
            "symbol": selected["symbol"],
            "code": code,
            "name": selected["name"],
            "category": selected["category"],
            "source": overview.get("source"),
            "source_label": overview.get("source_label"),
            "is_demo": bool(selected.get("is_demo")),
            "stale": bool(selected.get("stale") or style_box.get("stale")),
            "data_as_of": overview.get("data_as_of"),
            "updated_at": iso_now(),
            "fund": fund_summary,
            "risk_stats": risk_stats,
            "rating_explanation": rating,
            "style_box": style_box,
            "manager_profiles": manager_profiles,
            "manager_history": manager_history,
            "scale_history": scale_history,
            "peers": peers,
            "data_notes": data_notes,
            "caveats": caveats,
            "disclaimer": (
                "本页基金深度研究（同类对比、简化风格箱、教学星级解释、风险调整收益）为方法演示，"
                "不是晨星（Morningstar）官方评级或风格箱，不构成投资建议。"
            ),
        }
