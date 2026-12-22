from __future__ import annotations

import json
import math
import os
from concurrent.futures import ThreadPoolExecutor
import platform
import re
import threading
import time
import zlib
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from .ai import AiService
from .cache import KlineCache
from .catalog import (
    get_pinyin,
    get_pinyin_full,
    get_raw_fund,
    get_raw_instrument,
    guess_instrument,
    list_funds,
    list_indexes,
    public_instrument,
)
from .config import APP_NAME, APP_VERSION, Settings
from .errors import NotFoundError, ServiceError
from .providers import (
    ADJUST_LABELS,
    KLINE_COLUMNS,
    AkshareProvider,
    BaostockProvider,
    DemoProvider,
    NoDataError,
    ProviderError,
    ProviderRegistry,
    iso_now,
)
from .realtime import TencentProvider, get_market_status
from .daily.alerts import AlertService
from .daily.backup import BackupService
from .daily.journal import JournalService
from .daily.learning import LearningService
from .daily.review import DailyReviewService
from .daily.screener import ScreenerService
from .diagnostics import EventLog, build_bundle, export_diagnostics
from .fund_data import EastmoneyFundProvider, is_etf_fund_name
from .etf_data import EastmoneyEtfProvider
from .etf_service import EtfService
from .fund_research import FundResearchService
from .performance import RequestMetrics, build_performance_snapshot
from .trading_calendar import calendar_meta
from .research.dataset import ResearchDatasetService
from .research.events import EventStudyService
from .research.experiments import ExperimentService
from .research.factors import FactorLabService
from .research.strategies import StrategyLabService
from .situation import SituationService

SOURCE_LABELS = {
    "baostock": "BaoStock",
    "akshare": "AkShare",
    "tencent": "腾讯行情",
    "demo": "演示数据",
}
RANGE_KEYS = {"1m", "3m", "6m", "1y", "3y", "5y", "all"}
RANGE_DAYS = {"1m": 31, "3m": 92, "6m": 183, "1y": 366, "3y": 366 * 3, "5y": 366 * 5}
PERIODS = {"daily", "weekly", "monthly", "m1", "m5", "m15", "m30", "m60"}
MINUTE_PERIODS = {"m1", "m5", "m15", "m30", "m60"}
MINUTE_PERIOD_COUNTS = {"m1": 320, "m5": 320, "m15": 320, "m30": 320, "m60": 320}
MINUTE_ADJUST_LABEL = "分钟 K（不复权）"


def _today() -> date:
    return date.today()


def _clean_records(frame: pd.DataFrame) -> list[dict[str, Any]]:
    records: list[dict[str, Any]] = []
    for raw in frame.to_dict(orient="records"):
        cleaned: dict[str, Any] = {}
        for key, value in raw.items():
            if value is None:
                cleaned[key] = None
            elif isinstance(value, float) and (math.isnan(value) or math.isinf(value)):
                cleaned[key] = None
            elif hasattr(value, "item") and not isinstance(value, (str, bytes)):
                try:
                    cleaned[key] = value.item()
                except Exception:
                    cleaned[key] = value
            else:
                cleaned[key] = value
        records.append(cleaned)
    return records


def _normalize_frame(frame: pd.DataFrame) -> pd.DataFrame:
    out = frame.copy()
    for col in ("date", "open", "high", "low", "close", "volume", "amount", "pct_chg"):
        if col not in out.columns:
            out[col] = np.nan
    out["date"] = pd.to_datetime(out["date"]).dt.strftime("%Y-%m-%d")
    for col in ("open", "high", "low", "close", "volume", "amount", "pct_chg"):
        out[col] = pd.to_numeric(out[col], errors="coerce")
    out = out[KLINE_COLUMNS].dropna(subset=["date", "open", "high", "low", "close"])
    out = out.sort_values("date").drop_duplicates("date", keep="last").reset_index(drop=True)
    return out


def resolve_range(
    range_key: str,
    history_start: str,
    start: str | None = None,
    end: str | None = None,
) -> tuple[str, str]:
    key = (range_key or "1y").lower()
    try:
        end_date = date.fromisoformat(end) if end else _today()
        if start:
            start_date = date.fromisoformat(start)
        elif key in {"all", "max"}:
            start_date = date.fromisoformat(history_start)
        elif key in RANGE_DAYS:
            start_date = end_date - timedelta(days=RANGE_DAYS[key])
        else:
            raise ServiceError(f"不支持的区间参数：{range_key}（可用：{', '.join(sorted(RANGE_KEYS))}）")
    except ValueError as exc:
        raise ServiceError(f"日期格式错误，应为 YYYY-MM-DD：{exc}") from exc

    if end_date > _today():
        end_date = _today()
    if start_date > end_date:
        raise ServiceError("开始日期不能晚于结束日期")
    return start_date.strftime("%Y-%m-%d"), end_date.strftime("%Y-%m-%d")


def _resample_ohlc(frame: pd.DataFrame, period: str) -> pd.DataFrame:
    if period == "daily" or frame.empty:
        return frame
    rule = "W-FRI" if period == "weekly" else "ME"
    work = frame.copy()
    work["_dt"] = pd.to_datetime(work["date"])
    grouped = (
        work.set_index("_dt")
        .resample(rule)
        .agg(
            {
                "date": "last",
                "open": "first",
                "high": "max",
                "low": "min",
                "close": "last",
                "volume": "sum",
                "amount": lambda values: values.sum(min_count=1),
            }
        )
        .dropna(subset=["open", "close"])
    )
    grouped["pct_chg"] = grouped["close"].pct_change().fillna(0.0) * 100.0
    grouped = grouped.reset_index(drop=True)
    return grouped[KLINE_COLUMNS]


def _compute_metrics(close: pd.Series, risk_free_rate: float = 0.02) -> dict[str, Any]:
    series = close.astype(float).dropna()
    n = len(series)
    if n < 2:
        raise ServiceError("数据点不足，无法计算风险收益指标")
    total_return = float(series.iloc[-1] / series.iloc[0] - 1.0)
    years = max((n - 1) / 252.0, 1.0 / 252.0)
    annualized_return = float((1.0 + total_return) ** (1.0 / years) - 1.0)
    returns = series.pct_change().dropna()
    annualized_vol = float(returns.std(ddof=1) * math.sqrt(252.0)) if len(returns) > 1 else 0.0
    drawdown = series / series.cummax() - 1.0
    max_drawdown = float(drawdown.min())
    sharpe = float((annualized_return - risk_free_rate) / annualized_vol) if annualized_vol > 1e-9 else None
    calmar = float(annualized_return / abs(max_drawdown)) if max_drawdown < -1e-9 else None
    return {
        "total_return": round(total_return, 4),
        "annualized_return": round(annualized_return, 4),
        "annualized_vol": round(annualized_vol, 4),
        "max_drawdown": round(max_drawdown, 4),
        "sharpe": round(sharpe, 3) if sharpe is not None else None,
        "calmar": round(calmar, 3) if calmar is not None else None,
        "best_day": round(float(returns.max() * 100.0), 2) if len(returns) else 0.0,
        "worst_day": round(float(returns.min() * 100.0), 2) if len(returns) else 0.0,
    }


def _round_or_none(value: Any, digits: int = 4) -> float | None:
    if value is None:
        return None
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(number):
        return None
    return round(number, digits)


def _annualized_rf_daily(risk_free_rate: float) -> float:
    return (1.0 + risk_free_rate) ** (1.0 / 252.0) - 1.0


def _capm_stats(
    stock_returns: pd.Series, bench_returns: pd.Series, risk_free_rate: float
) -> dict[str, Any]:
    """OLS CAPM on daily returns: (r_i - rf) = alpha + beta * (r_m - rf) + e.

    Returns daily and annualized alpha (arithmetic alpha_daily * 252), beta,
    R-squared, residual volatility, tracking error, information ratio,
    large-sample t statistics and up/down capture ratios. All numbers are
    descriptive statistics of the chosen sample, not forecasts.
    """
    n = int(min(len(stock_returns), len(bench_returns)))
    if n < 3:
        raise ServiceError("共同交易日不足，无法进行 CAPM 回归")
    r = stock_returns.astype(float).to_numpy()[:n]
    m = bench_returns.astype(float).to_numpy()[:n]
    rf_daily = _annualized_rf_daily(risk_free_rate)
    y = r - rf_daily
    x = m - rf_daily
    x_mean = float(x.mean())
    y_mean = float(y.mean())
    dx = x - x_mean
    dy = y - y_mean
    sxx = float((dx * dx).sum())
    if sxx <= 1e-18:
        raise ServiceError("基准收益在所选区间内几乎没有波动，无法进行 CAPM 回归")
    beta = float((dx * dy).sum() / sxx)
    alpha_daily = y_mean - beta * x_mean
    resid = y - (alpha_daily + beta * x)
    sse = float((resid * resid).sum())
    sst = float((dy * dy).sum())
    r2 = 1.0 - sse / sst if sst > 1e-18 else None
    dof = n - 2
    mse = sse / dof if dof > 0 else 0.0
    se_beta = math.sqrt(mse / sxx) if mse > 0 else None
    var_alpha = mse * (1.0 / n + (x_mean * x_mean) / sxx)
    se_alpha = math.sqrt(var_alpha) if var_alpha > 0 else None
    t_beta = beta / se_beta if se_beta and se_beta > 1e-12 else None
    t_alpha = alpha_daily / se_alpha if se_alpha and se_alpha > 1e-12 else None
    p_alpha = math.erfc(abs(t_alpha) / math.sqrt(2.0)) if t_alpha is not None else None
    residual_vol_annual = math.sqrt(mse) * math.sqrt(252.0) if mse >= 0 else None
    active = r - m
    tracking_error = (
        float(np.std(active, ddof=1) * math.sqrt(252.0)) if n > 1 else None
    )
    active_return_annual = float(np.mean(active) * 252.0)
    information_ratio = (
        active_return_annual / tracking_error
        if tracking_error is not None and tracking_error > 1e-12
        else None
    )
    corr = None
    if float(np.std(r)) > 1e-12 and float(np.std(m)) > 1e-12:
        corr = float(np.corrcoef(r, m)[0, 1])
    up_mask = m > 0
    down_mask = m < 0
    up_capture = None
    down_capture = None
    if int(up_mask.sum()) >= 5 and abs(float(m[up_mask].mean())) > 1e-12:
        up_capture = float(r[up_mask].mean() / m[up_mask].mean())
    if int(down_mask.sum()) >= 5 and abs(float(m[down_mask].mean())) > 1e-12:
        down_capture = float(r[down_mask].mean() / m[down_mask].mean())
    return {
        "beta": _round_or_none(beta, 4),
        "alpha_daily": _round_or_none(alpha_daily, 6),
        "alpha_annual": _round_or_none(alpha_daily * 252.0, 4),
        "alpha_t": _round_or_none(t_alpha, 3),
        "alpha_p_approx": _round_or_none(p_alpha, 4),
        "alpha_significant": bool(t_alpha is not None and abs(t_alpha) >= 1.96),
        "beta_t": _round_or_none(t_beta, 3),
        "r_squared": _round_or_none(r2, 4),
        "correlation": _round_or_none(corr, 4),
        "residual_vol_annual": _round_or_none(residual_vol_annual, 4),
        "tracking_error": _round_or_none(tracking_error, 4),
        "information_ratio": _round_or_none(information_ratio, 3),
        "active_return_annual": _round_or_none(active_return_annual, 4),
        "up_capture": _round_or_none(up_capture, 4),
        "down_capture": _round_or_none(down_capture, 4),
    }


def _sortino_ratio(
    returns: pd.Series, annualized_return: float, risk_free_rate: float
) -> float | None:
    rf_daily = _annualized_rf_daily(risk_free_rate)
    values = returns.astype(float).to_numpy()
    if len(values) == 0:
        return None
    downside = np.minimum(values - rf_daily, 0.0)
    downside_dev = float(np.sqrt(np.mean(downside * downside)) * math.sqrt(252.0))
    if downside_dev <= 1e-12:
        return None
    return _round_or_none((annualized_return - risk_free_rate) / downside_dev, 3)


def _drawdown_episodes(
    dates: list[str], values: np.ndarray, top_n: int = 3
) -> list[dict[str, Any]]:
    """Largest peak-to-trough-to-recovery drawdown episodes (by close value)."""
    if len(values) < 2:
        return []
    episodes: list[dict[str, Any]] = []
    peak_val = float(values[0])
    peak_idx = 0
    in_drawdown = False
    trough_val = peak_val
    trough_idx = 0
    for index in range(1, len(values)):
        value = float(values[index])
        if value >= peak_val:
            if in_drawdown:
                episodes.append(
                    {
                        "peak_idx": peak_idx,
                        "trough_idx": trough_idx,
                        "recovery_idx": index,
                        "peak": peak_val,
                        "trough": trough_val,
                    }
                )
                in_drawdown = False
            peak_val = value
            peak_idx = index
            trough_val = value
            trough_idx = index
        else:
            if not in_drawdown:
                in_drawdown = True
                trough_val = value
                trough_idx = index
            elif value < trough_val:
                trough_val = value
                trough_idx = index
    if in_drawdown:
        episodes.append(
            {
                "peak_idx": peak_idx,
                "trough_idx": trough_idx,
                "recovery_idx": None,
                "peak": peak_val,
                "trough": trough_val,
            }
        )
    episodes.sort(key=lambda item: item["trough"] / item["peak"])
    out: list[dict[str, Any]] = []
    for ep in episodes[: max(1, top_n)]:
        recovery_idx = ep["recovery_idx"]
        peak_i, trough_i = ep["peak_idx"], ep["trough_idx"]
        last_idx = recovery_idx if recovery_idx is not None else len(values) - 1
        out.append(
            {
                "peak_date": dates[peak_i],
                "trough_date": dates[trough_i],
                "recovery_date": dates[recovery_idx] if recovery_idx is not None else None,
                "drawdown": _round_or_none(ep["trough"] / ep["peak"] - 1.0, 4),
                "decline_pct": _round_or_none((1.0 - ep["trough"] / ep["peak"]) * 100.0, 2),
                "peak_to_trough_days": int(trough_i - peak_i),
                "trough_to_recovery_days": (
                    int(recovery_idx - trough_i) if recovery_idx is not None else None
                ),
                "total_days": int(last_idx - peak_i),
                "recovered": recovery_idx is not None,
            }
        )
    return out


def _compound_by_key(returns: pd.Series, key_length: int) -> dict[str, float]:
    groups: dict[str, list[float]] = {}
    for date_key, value in returns.items():
        key = str(date_key)[:key_length]
        groups.setdefault(key, []).append(float(value))
    result: dict[str, float] = {}
    for key, values in groups.items():
        product = 1.0
        for value in values:
            product *= 1.0 + value
        result[key] = _round_or_none(product - 1.0, 4)
    return result


# ---------------------------------------------------------------------------
# K-line service
# ---------------------------------------------------------------------------


class KlineService:
    def __init__(
        self,
        settings: Settings,
        cache: KlineCache,
        registry: ProviderRegistry,
        demo: DemoProvider,
        baostock: BaostockProvider,
        akshare: AkshareProvider,
        tencent: TencentProvider | None = None,
    ) -> None:
        self.settings = settings
        self.cache = cache
        self.registry = registry
        self.demo = demo
        self.baostock = baostock
        self.akshare = akshare
        self.tencent = tencent or TencentProvider()
        self.instrument_resolver: Callable[[str], dict[str, Any] | None] | None = None
        self._minute_cache: dict[str, tuple[float, list[dict[str, Any]], str, bool]] = {}
        self._minute_lock = threading.Lock()

    def _resolve(self, symbol: str) -> dict[str, Any] | None:
        inst = get_raw_instrument(symbol)
        if inst is None and self.instrument_resolver is not None:
            inst = self.instrument_resolver(symbol)
        return inst

    def _fetch_daily(
        self, inst: dict[str, Any], adjust: str, fetch_start: str
    ) -> tuple[pd.DataFrame, str, bool]:
        today = _today().isoformat()

        if self.settings.force_demo:
            frame = self.demo.get_daily_kline(inst, fetch_start, today, adjust)
            return _normalize_frame(frame), "demo", True

        key = f"{inst['symbol']}_d_{adjust}"
        cached = self.cache.read(key, self.settings.cache_ttl_hours)
        if cached is not None:
            frame, meta = cached
            cached_start = str(meta.get("requested_start") or meta.get("start") or "")
            if cached_start and cached_start <= fetch_start:
                source = str(meta.get("source", "unknown"))
                return _normalize_frame(frame), source, source == "demo"

        # HK securities are not covered by BaoStock/AkShare here; Tencent serves
        # their daily bars (qfq/hfq/none) directly. A-share chain is unchanged.
        if inst["symbol"].startswith("hk."):
            provider_chain: tuple[tuple[str, Any], ...] = (("tencent", self.tencent),)
        else:
            provider_chain = (("baostock", self.baostock), ("akshare", self.akshare))
        for name, provider in provider_chain:
            if not self.registry.available(name):
                continue
            started = time.perf_counter()
            try:
                frame = provider.get_daily_kline(inst, fetch_start, today, adjust)
                frame = _normalize_frame(frame)
                if frame.empty:
                    raise ProviderError("清洗后数据为空")
                latency_ms = (time.perf_counter() - started) * 1000.0
                self.registry.mark_ok(name, latency_ms)
                self.cache.write(
                    key,
                    frame,
                    {
                        "source": name,
                        "fetched_at": iso_now(),
                        "requested_start": fetch_start,
                        "start": frame["date"].iloc[0],
                        "end": frame["date"].iloc[-1],
                        "today": today,
                        "adjust": adjust,
                    },
                )
                return frame, name, False
            except NoDataError:
                # Provider is healthy but doesn't cover this symbol (e.g. BaoStock
                # has no 科创50 index). Try the next provider without global cooldown.
                continue
            except Exception as exc:  # noqa: BLE001 - providers fail in many ways
                latency_ms = (time.perf_counter() - started) * 1000.0
                message = str(exc)
                cooldown = (
                    300.0
                    if any(token in message for token in ("限流", "RateLimit", "429"))
                    else None
                )
                self.registry.mark_error(name, message, latency_ms, cooldown_seconds=cooldown)

        frame = self.demo.get_daily_kline(inst, fetch_start, today, adjust)
        return _normalize_frame(frame), "demo", True

    def get_kline(
        self,
        symbol: str,
        range_key: str = "1y",
        adjust: str = "qfq",
        period: str = "daily",
        start: str | None = None,
        end: str | None = None,
    ) -> dict[str, Any]:
        if adjust not in ADJUST_LABELS:
            raise ServiceError("adjust 仅支持 qfq（前复权）/ hfq（后复权）/ none（不复权）")
        if period not in PERIODS:
            raise ServiceError("period 仅支持 daily / weekly / monthly")

        inst = self._resolve(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金净值请在「基金」页查看")
            raise NotFoundError(f"未找到标的：{symbol}")

        if period in MINUTE_PERIODS:
            return self._get_minute_kline(inst, period, range_key)

        req_start, req_end = resolve_range(range_key, self.settings.history_start, start, end)
        # Fetch a small buffer before the requested start and cache only what was
        # asked for. Short views (dashboard/watchlist) stay fast; longer ranges
        # transparently refetch and replace the cache.
        fetch_start_date = date.fromisoformat(req_start) - timedelta(days=14)
        fetch_start = max(self.settings.history_start, fetch_start_date.isoformat())
        daily, source, is_demo = self._fetch_daily(inst, adjust, fetch_start)
        selected = daily[(daily["date"] >= req_start) & (daily["date"] <= req_end)].copy()
        selected = selected.reset_index(drop=True)
        selected = _resample_ohlc(selected, period)
        bars = _clean_records(selected)

        return {
            "symbol": inst["symbol"],
            "code": inst["code"],
            "name": inst["name"],
            "type": inst["type"],
            "period": period,
            "adjust": adjust,
            "adjust_label": ADJUST_LABELS[adjust],
            "range": range_key,
            "requested_start": req_start,
            "requested_end": req_end,
            "start": bars[0]["date"] if bars else None,
            "end": bars[-1]["date"] if bars else None,
            "count": len(bars),
            "source": source,
            "source_label": SOURCE_LABELS.get(source, source),
            "is_demo": is_demo,
            "updated_at": iso_now(),
            "bars": bars,
        }

    def _get_minute_kline(
        self, inst: dict[str, Any], period: str, range_key: str
    ) -> dict[str, Any]:
        """Minute bars (A-share stocks/ETFs/indices) from Tencent mkline.

        Not adjusted, not persisted to the daily Parquet cache; a short
        in-memory TTL cache avoids re-fetching on rapid period switches.
        Hong Kong minute K is not provided by the source and is rejected with
        an explicit message instead of returning synthetic data.
        """
        symbol = inst["symbol"]
        if symbol.startswith("hk."):
            raise ServiceError("港股暂不支持分钟 K 线：腾讯分钟 K 暂无港股数据，港股仅提供分时与日 K。")
        count = MINUTE_PERIOD_COUNTS.get(period, 320)
        ttl = 20.0 if get_market_status()["is_trading"] else 600.0
        cache_key = f"{symbol}:{period}"
        now = time.time()
        with self._minute_lock:
            cached = self._minute_cache.get(cache_key)
        if cached is not None and now - cached[0] <= ttl:
            bars, source, is_demo = cached[1], cached[2], cached[3]
        else:
            bars = []
            source = "demo"
            is_demo = True
            if self.settings.force_demo:
                frame = self.demo.get_minute_kline(inst, period, count)
                bars = _clean_records(frame)
            else:
                started = time.perf_counter()
                try:
                    bars = self.tencent.get_minute_kline(symbol, period, count)
                    source = "tencent"
                    is_demo = False
                    self.registry.mark_ok("tencent", (time.perf_counter() - started) * 1000.0)
                except Exception as exc:  # noqa: BLE001 - fall back to demo bars
                    self.registry.mark_error(
                        "tencent",
                        str(exc),
                        (time.perf_counter() - started) * 1000.0,
                    )
                    bars = []
            if not bars:
                frame = self.demo.get_minute_kline(inst, period, count)
                bars = _clean_records(frame)
                source = "demo"
                is_demo = True
            with self._minute_lock:
                self._minute_cache[cache_key] = (now, bars, source, is_demo)
        return {
            "symbol": symbol,
            "code": inst["code"],
            "name": inst["name"],
            "type": inst["type"],
            "period": period,
            "adjust": "none",
            "adjust_label": MINUTE_ADJUST_LABEL,
            "range": range_key,
            "requested_start": bars[0]["date"] if bars else None,
            "requested_end": bars[-1]["date"] if bars else None,
            "start": bars[0]["date"] if bars else None,
            "end": bars[-1]["date"] if bars else None,
            "count": len(bars),
            "source": source,
            "source_label": SOURCE_LABELS.get(source, source),
            "is_demo": is_demo,
            "updated_at": iso_now(),
            "bars": bars,
        }

    def latest_quote(self, symbol: str) -> dict[str, Any]:
        payload = self.get_kline(symbol, range_key="1m", adjust="qfq", period="daily")
        bars = payload["bars"]
        if not bars:
            raise ServiceError(f"{payload['name']} 暂无行情数据")
        last = bars[-1]
        prev = bars[-2] if len(bars) > 1 else last
        change = round(float(last["close"]) - float(prev["close"]), 4)
        spark = [round(float(item["close"]), 4) for item in bars[-20:]]
        return {
            "symbol": payload["symbol"],
            "name": payload["name"],
            "price": last["close"],
            "change": change,
            "pct_chg": last.get("pct_chg"),
            "date": last["date"],
            "spark": spark,
            "source": payload["source"],
            "source_label": payload["source_label"],
            "is_demo": payload["is_demo"],
        }

    def instrument_detail(self, symbol: str) -> dict[str, Any]:
        inst = self._resolve(symbol)
        if inst is None:
            raise NotFoundError(f"未找到标的：{symbol}")
        quote = self.latest_quote(symbol)
        return {**public_instrument(inst), "quote": quote}


# ---------------------------------------------------------------------------
# Market overview service
# ---------------------------------------------------------------------------


class MarketService:
    def __init__(self, kline: KlineService, demo: DemoProvider) -> None:
        self.kline = kline
        self.demo = demo

    def overview(self) -> dict[str, Any]:
        indices: list[dict[str, Any]] = []
        sources: set[str] = set()
        for inst in list_indexes():
            try:
                payload = self.kline.get_kline(inst["symbol"], range_key="3m", adjust="qfq")
            except Exception:  # noqa: BLE001
                continue
            bars = payload["bars"]
            if not bars:
                continue
            last = bars[-1]
            prev = bars[-2] if len(bars) > 1 else last
            sources.add(payload["source"])
            indices.append(
                {
                    "symbol": payload["symbol"],
                    "code": payload["code"],
                    "name": payload["name"],
                    "price": last["close"],
                    "change": round(float(last["close"]) - float(prev["close"]), 2),
                    "pct_chg": last.get("pct_chg"),
                    "date": last["date"],
                    "spark": [round(float(item["close"]), 2) for item in bars[-30:]],
                    "source": payload["source"],
                    "is_demo": payload["is_demo"],
                }
            )

        source_order = {"baostock": 0, "akshare": 1}
        real_sources = sorted(
            (item for item in sources if item != "demo"),
            key=lambda item: (source_order.get(item, 9), item),
        )
        any_demo = "demo" in sources or not sources
        if not real_sources:
            source_label = "演示数据"
            top_source = "demo"
        elif any_demo:
            source_label = "混合数据源"
            top_source = "mixed"
        else:
            source_label = " / ".join(SOURCE_LABELS.get(item, item) for item in real_sources)
            top_source = real_sources[0]

        return {
            "indices": indices,
            "breadth": self.demo.get_breadth(),
            "source": top_source,
            "source_label": source_label,
            "is_demo": any_demo,
            "market_date": indices[0]["date"] if indices else None,
            "updated_at": iso_now(),
        }


# ---------------------------------------------------------------------------
# Fund centre service (demo data for now, clearly labelled)
# ---------------------------------------------------------------------------

FUND_CATEGORY_ORDER = ["主动权益", "指数基金", "债券", "商品", "QDII", "其他"]


def map_fund_category(fund_type: str | None, name: str | None = None) -> str:
    text = f"{fund_type or ''} {name or ''}"
    if "QDII" in text.upper() or "海外" in text:
        return "QDII"
    if any(token in text for token in ("债券型", "偏债", "固收")):
        return "债券"
    if any(token in text for token in ("商品", "黄金", "指数型-其他")):
        return "商品"
    if "指数型-股票" in text or ("指数型" in text and "股票" in text):
        return "指数基金"
    if any(token in text for token in ("股票型", "混合型", "偏股")):
        return "主动权益"
    return "其他"


def map_fund_risk(category: str) -> str:
    return {
        "主动权益": "中高风险",
        "指数基金": "中高风险",
        "QDII": "中高风险",
        "商品": "中高风险",
        "债券": "中低风险",
    }.get(category, "未分类")


def _default_demo_params(category: str) -> tuple[float, float]:
    return {
        "主动权益": (0.24, 0.055),
        "指数基金": (0.20, 0.045),
        "债券": (0.04, 0.03),
        "商品": (0.15, 0.06),
        "QDII": (0.22, 0.075),
    }.get(category, (0.20, 0.04))


class FundService:
    """Fund research centre (S5-001 real NAV + clearly labelled demo fallback).

    Real mode fetches public Eastmoney fund data per code (full NAV history from
    pingzhongdata + fresher latest rows from api.fund + fee disclosure page);
    each fund independently falls back to fresh cache -> stale cache -> demo so
    one unavailable fund never hides the rest. Force-demo mode uses deterministic
    simulated NAVs and marks everything as demo.
    """

    CACHE_TTL_TRADING = 1800.0
    CACHE_TTL_CLOSED = 7200.0

    def __init__(self, settings=None, registry=None, provider=None) -> None:
        self.settings = settings
        self.registry = registry
        self.provider = provider or EastmoneyFundProvider()
        self._cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._cache_lock = threading.Lock()
        self._my_lock = threading.Lock()
        self._search_cache: dict[str, tuple[float, list[dict[str, Any]]]] = {}

    def _cache_ttl(self) -> float:
        try:
            trading = bool(get_market_status().get("is_trading"))
        except Exception:  # noqa: BLE001
            trading = False
        return self.CACHE_TTL_TRADING if trading else self.CACHE_TTL_CLOSED

    # ------------------------------------------------------------ 我的基金/搜索
    def _my_funds_path(self) -> Path | None:
        if self.settings is None or getattr(self.settings, "data_dir", None) is None:
            return None
        return Path(self.settings.data_dir) / "funds" / "my_funds.json"

    def _read_my_entries(self) -> list[dict[str, Any]]:
        path = self._my_funds_path()
        if path is None or not path.exists():
            return []
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - tolerate corrupt local file
            return []
        raw_list = payload.get("funds") if isinstance(payload, dict) else None
        if not isinstance(raw_list, list):
            return []
        entries: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_list:
            if not isinstance(item, dict):
                continue
            code = str(item.get("code") or "").strip()
            name = str(item.get("name") or "").strip()
            if not re.fullmatch(r"\d{6}", code) or not name or code in seen:
                continue
            seen.add(code)
            category = str(item.get("category") or "其他").strip() or "其他"
            fees = item.get("fee_rate")
            managers_raw = item.get("managers")
            entries.append(
                {
                    "code": code,
                    "name": name,
                    "category": category,
                    "company": str(item.get("company") or "").strip(),
                    "fund_type": str(item.get("fund_type") or "").strip(),
                    "benchmark": str(item.get("benchmark") or "").strip(),
                    "fee_rate": float(fees) if isinstance(fees, (int, float)) else None,
                    "risk": str(item.get("risk") or map_fund_risk(category)),
                    "managers": [
                        str(manager).strip()
                        for manager in managers_raw
                        if str(manager).strip()
                    ]
                    if isinstance(managers_raw, list)
                    else [],
                    "added_at": item.get("added_at") or None,
                }
            )
            if len(entries) >= 30:
                break
        return entries

    def _write_my_entries(self, entries: list[dict[str, Any]]) -> None:
        path = self._my_funds_path()
        if path is None:
            raise ServiceError("本地数据目录未配置，无法保存「我的基金」")
        path.parent.mkdir(parents=True, exist_ok=True)
        payload = {"version": 1, "updated_at": iso_now(), "funds": entries[:30]}
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(
            json.dumps(payload, ensure_ascii=False, indent=2),
            encoding="utf-8",
            newline="\n",
        )
        os.replace(tmp, path)

    def export_my_funds_data(self) -> list[dict[str, Any]]:
        """Public fields of local "my funds" for backup export (S4-008 v2)."""
        return [
            {
                "code": entry["code"],
                "name": entry["name"],
                "category": entry.get("category") or "其他",
                "company": entry.get("company") or "",
                "fund_type": entry.get("fund_type") or "",
                "benchmark": entry.get("benchmark") or "",
                "fee_rate": entry.get("fee_rate"),
                "risk": entry.get("risk") or map_fund_risk(entry.get("category") or "其他"),
                "managers": list(entry.get("managers") or []),
                "added_at": entry.get("added_at"),
            }
            for entry in self._read_my_entries()
        ]

    def import_my_funds_data(self, payload: Any, mode: str = "merge") -> dict[str, Any]:
        """Validate and import backup fund entries without any network access."""
        existing = self._read_my_entries()
        raw_items = payload.get("items") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list):
            return {
                "imported": 0,
                "total": len(existing),
                "skipped": [{"item": "funds", "reason": "结构无效（items 需为数组）"}],
            }
        skipped: list[dict[str, str]] = []
        valid: list[dict[str, Any]] = []
        seen_valid: set[str] = set()
        for index, item in enumerate(raw_items[:100]):
            label = f"fund#{index + 1}"
            if not isinstance(item, dict):
                skipped.append({"item": label, "reason": "基金条目需为对象"})
                continue
            code = str(item.get("code") or "").strip()
            if not re.fullmatch(r"\d{6}", code):
                skipped.append({"item": label, "reason": "基金代码应为 6 位数字"})
                continue
            label = code
            if code in seen_valid:
                skipped.append({"item": label, "reason": "同一备份中存在重复代码"})
                continue
            name = str(item.get("name") or "").strip()[:80]
            if not name:
                skipped.append({"item": label, "reason": "缺少基金名称"})
                continue
            if is_etf_fund_name(name):
                skipped.append({"item": label, "reason": "场内 ETF 不加入我的基金"})
                continue
            if get_raw_fund(f"fund.{code}") is not None:
                skipped.append({"item": label, "reason": "已在本地样本中，无需加入我的基金"})
                continue
            category = str(item.get("category") or "其他").strip() or "其他"
            fees = item.get("fee_rate")
            fee_rate = (
                round(float(fees), 6)
                if isinstance(fees, (int, float)) and not isinstance(fees, bool)
                else None
            )
            managers_raw = item.get("managers")
            managers: list[str] = []
            if isinstance(managers_raw, list):
                for manager in managers_raw:
                    text = str(manager).strip()[:40]
                    if text and text not in managers:
                        managers.append(text)
                managers = managers[:8]
            added_at_raw = item.get("added_at")
            added_at = (
                added_at_raw
                if isinstance(added_at_raw, str) and len(added_at_raw) <= 40
                else None
            )
            seen_valid.add(code)
            valid.append(
                {
                    "code": code,
                    "name": name,
                    "category": category,
                    "company": str(item.get("company") or "").strip()[:80],
                    "fund_type": str(item.get("fund_type") or "").strip()[:80],
                    "benchmark": str(item.get("benchmark") or "").strip()[:120],
                    "fee_rate": fee_rate,
                    "risk": str(item.get("risk") or map_fund_risk(category)).strip()[:20],
                    "managers": managers,
                    "added_at": added_at,
                }
            )

        if mode == "replace":
            if raw_items and not valid:
                return {
                    "imported": 0,
                    "total": len(existing),
                    "skipped": skipped + [{"item": "funds", "reason": "替换列表全部无效，已保留原「我的基金」"}],
                    "preserved": True,
                }
            final = valid[:30]
            for item in valid[30:]:
                skipped.append({"item": item["code"], "reason": "超过 30 只上限"})
            with self._my_lock:
                self._write_my_entries(final)
            return {"imported": len(final), "total": len(final), "skipped": skipped}

        merged = list(existing)
        existing_codes = {entry["code"] for entry in merged}
        imported = 0
        for entry in valid:
            if entry["code"] in existing_codes:
                skipped.append({"item": entry["code"], "reason": "已存在于我的基金（merge 不覆盖）"})
                continue
            if len(merged) >= 30:
                skipped.append({"item": entry["code"], "reason": "超过 30 只上限"})
                continue
            merged.append(entry)
            existing_codes.add(entry["code"])
            imported += 1
        if imported:
            with self._my_lock:
                self._write_my_entries(merged)
        return {"imported": imported, "total": len(merged), "skipped": skipped}

    @staticmethod
    def _entry_to_raw(entry: dict[str, Any]) -> dict[str, Any]:
        code = entry["code"]
        category = entry.get("category") or "其他"
        vol, drift = _default_demo_params(category)
        return {
            "symbol": f"fund.{code}",
            "code": code,
            "name": entry["name"],
            "category": category,
            "company": entry.get("company") or "",
            "fee_rate": entry.get("fee_rate"),
            "benchmark": entry.get("benchmark") or "",
            "risk": entry.get("risk") or map_fund_risk(category),
            "description": (
                f"通过搜索加入的场外基金（{entry.get('fund_type') or category}），"
                "净值与费率来自东方财富公开基金页面。"
            ),
            "managers": entry.get("managers") or [],
            "_is_custom": True,
            "_fund_type": entry.get("fund_type") or "",
            "_demo_vol": vol,
            "_demo_drift": drift,
        }

    def my_fund_codes(self) -> list[str]:
        return [entry["code"] for entry in self._read_my_entries()]

    def find_raw_fund(self, code: str) -> dict[str, Any] | None:
        text = str(code or "").strip()
        if text.startswith("fund."):
            text = text[5:]
        if not re.fullmatch(r"\d{6}", text):
            return None
        catalog_raw = get_raw_fund(f"fund.{text}")
        if catalog_raw is not None:
            return catalog_raw
        for entry in self._read_my_entries():
            if entry["code"] == text:
                return self._entry_to_raw(entry)
        return None

    def _overview_raw_funds(self) -> list[dict[str, Any]]:
        raws = list(list_funds())
        seen = {raw["code"] for raw in raws}
        for entry in self._read_my_entries():
            if entry["code"] in seen:
                continue
            seen.add(entry["code"])
            raws.append(self._entry_to_raw(entry))
        return raws

    @staticmethod
    def _search_sort_key(item: dict[str, Any], needle: str) -> tuple[int, str]:
        code = item["code"]
        name = str(item["name"]).lower()
        if code.startswith(needle):
            return (0, code)
        if name.startswith(needle):
            return (1, name)
        if needle and needle in code:
            return (2, code)
        return (3, name)

    def _local_search_items(self, query: str, limit: int) -> list[dict[str, Any]]:
        needle = query.strip().lower()
        if not needle:
            return []
        items: list[dict[str, Any]] = []
        for raw in self._overview_raw_funds():
            symbol = raw["symbol"]
            code = raw["code"]
            name = raw["name"]
            company = raw.get("company") or ""
            custom = bool(raw.get("_is_custom"))
            pinyin = "" if custom else get_pinyin(symbol)
            pinyin_full = "" if custom else get_pinyin_full(symbol)
            haystack = " ".join([code, name, company, pinyin, pinyin_full]).lower()
            if needle not in haystack:
                continue
            items.append(
                {
                    "code": code,
                    "symbol": symbol,
                    "name": name,
                    "type": raw.get("_fund_type") or raw.get("category") or "场外基金",
                    "company": company or None,
                    "manager": "、".join(raw.get("managers") or []) or None,
                    "nav": None,
                    "nav_date": None,
                    "is_catalog": not custom,
                    "is_custom": custom,
                    "is_etf": False,
                    "source": "my_funds" if custom else "catalog",
                    "is_demo": False,
                }
            )
        items.sort(key=lambda item: self._search_sort_key(item, needle))
        return items[:limit]

    def search_funds(self, query: str = "", limit: int = 10) -> dict[str, Any]:
        q = str(query or "").strip()
        try:
            capped = max(1, min(int(limit), 20))
        except (TypeError, ValueError):
            capped = 10
        force_demo = bool(self.settings is not None and self.settings.force_demo)
        if not q:
            return {
                "q": "",
                "items": [],
                "remote_available": False,
                "source": "demo" if force_demo else "catalog",
                "source_label": "演示数据 / 本地目录" if force_demo else "本地目录",
                "is_demo": force_demo,
                "note": "请输入基金代码、名称或拼音搜索场外基金。",
            }
        merged = self._local_search_items(q, capped)
        seen = {item["code"] for item in merged}
        remote_items: list[dict[str, Any]] = []
        remote_available = False
        remote_error: str | None = None
        if not force_demo:
            allow_remote = (
                self.registry is None or self.registry.available("eastmoney_fund")
            )
            cache_key = f"{q.lower()}|{capped}"
            now = time.time()
            with self._my_lock:
                cached = self._search_cache.get(cache_key)
            ttl = 120.0 if get_market_status().get("is_trading") else 600.0
            if cached is not None and now - cached[0] <= ttl:
                remote_items = cached[1]
                remote_available = True
            elif allow_remote:
                started = time.perf_counter()
                try:
                    remote_items = self.provider.search_funds(q, capped)
                    elapsed = (time.perf_counter() - started) * 1000.0
                    if self.registry is not None:
                        self.registry.mark_ok(
                            "eastmoney_fund", elapsed, note="基金搜索"
                        )
                    with self._my_lock:
                        self._search_cache[cache_key] = (time.time(), remote_items)
                    remote_available = True
                except Exception as exc:  # noqa: BLE001 - fall back to local results
                    elapsed = (time.perf_counter() - started) * 1000.0
                    if self.registry is not None:
                        self.registry.mark_error(
                            "eastmoney_fund",
                            str(exc),
                            elapsed,
                            cooldown_seconds=60.0,
                        )
                    remote_error = str(exc)[:120]
            else:
                remote_error = "基金数据源处于冷却期"
        for item in remote_items:
            if item["code"] in seen or len(merged) >= capped:
                continue
            seen.add(item["code"])
            merged.append(
                {
                    **item,
                    "symbol": f"fund.{item['code']}",
                    "is_catalog": False,
                    "is_custom": False,
                    "source": "eastmoney",
                    "is_demo": False,
                }
            )
        merged = merged[:capped]
        if force_demo:
            source = "demo"
            source_label = "演示数据 / 本地目录"
            is_demo = True
            note = (
                "演示模式：仅搜索本地样本基金，不访问网络；关闭演示模式后可搜索任意场外基金。"
            )
        elif remote_available:
            source = "eastmoney_fund"
            source_label = "东方财富（基金搜索）+ 本地目录"
            is_demo = False
            note = (
                "远程搜索结果来自东方财富公开基金搜索接口；场内 ETF 请到行情页查看「ETF 资料」，"
                "此处仅支持加入场外基金；远程结果仅作目录线索，净值/费率以详情加载为准。"
            )
        else:
            source = "catalog"
            source_label = "本地目录"
            is_demo = False
            note = (
                f"远程基金搜索暂不可用（{remote_error or '网络/限流'}），仅显示本地样本与「我的基金」；"
                "可稍后重试，或直接按 6 位代码尝试加入。"
            )
        return {
            "q": q,
            "items": merged,
            "remote_available": remote_available,
            "source": source,
            "source_label": source_label,
            "is_demo": is_demo,
            "note": note,
        }

    def add_my_fund(self, code: str) -> dict[str, Any]:
        text = str(code or "").strip()
        if text.startswith("fund."):
            text = text[5:]
        if not re.fullmatch(r"\d{6}", text):
            raise ServiceError("基金代码应为 6 位数字")
        force_demo = bool(self.settings is not None and self.settings.force_demo)
        catalog_raw = get_raw_fund(f"fund.{text}")
        if catalog_raw is not None:
            return {
                "added": False,
                "code": text,
                "name": catalog_raw["name"],
                "category": catalog_raw["category"],
                "is_demo": force_demo,
                "note": "该基金已在本地样本中，无需重复加入。",
            }
        with self._my_lock:
            entries = self._read_my_entries()
            existing = next((entry for entry in entries if entry["code"] == text), None)
            if existing is not None:
                return {
                    "added": False,
                    "code": text,
                    "name": existing["name"],
                    "category": existing["category"],
                    "is_demo": False,
                    "note": "该基金已在「我的基金」中。",
                }
            if len(entries) >= 30:
                raise ServiceError("「我的基金」最多保存 30 只，请先移除部分基金")
            if force_demo:
                raise ServiceError(
                    "演示模式仅支持本地样本基金，关闭演示模式后可搜索并添加任意场外基金"
                )
            if self.registry is not None and not self.registry.available("eastmoney_fund"):
                raise ServiceError("基金数据源暂不可用（冷却中），请稍后重试")
            started = time.perf_counter()
            try:
                dataset = self.provider.fetch_fund(text)
            except Exception as exc:  # noqa: BLE001
                elapsed = (time.perf_counter() - started) * 1000.0
                if self.registry is not None:
                    self.registry.mark_error(
                        "eastmoney_fund",
                        str(exc),
                        elapsed,
                        cooldown_seconds=120.0,
                    )
                raise ServiceError(
                    f"未找到场外基金 {text} 或基金数据源暂不可用（{str(exc)[:120]}）"
                )
            basic: dict[str, Any] = {}
            try:
                basic = self.provider.fetch_basic_meta(text) or {}
            except Exception:  # noqa: BLE001 - optional profile metadata
                basic = {}
            name = str(basic.get("short_name") or dataset.get("name") or "").strip()
            if not name:
                raise ServiceError(f"基金 {text} 缺少名称信息，无法加入「我的基金」")
            if is_etf_fund_name(name):
                raise ServiceError(
                    "场内 ETF 请在行情页查看「ETF 资料」，此处仅支持场外基金。"
                )
            fund_type = str(basic.get("fund_type") or "").strip()
            category = map_fund_category(fund_type, name)
            risk = map_fund_risk(category)
            fees = dataset.get("fees") or {}
            fee_rate = basic.get("management_fee")
            if fee_rate is None:
                fee_rate = fees.get("management_fee")
            entry = {
                "code": text,
                "name": name,
                "category": category,
                "company": str(basic.get("company") or "").strip(),
                "fund_type": fund_type,
                "benchmark": str(basic.get("benchmark") or "").strip(),
                "fee_rate": round(float(fee_rate), 6) if fee_rate is not None else None,
                "risk": risk,
                "managers": list(dataset.get("managers") or basic.get("managers") or []),
                "added_at": iso_now(),
            }
            entries.append(entry)
            self._write_my_entries(entries)
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_ok("eastmoney_fund", elapsed, note="添加我的基金")
            with self._cache_lock:
                self._cache[text] = (time.time(), dataset)
            return {
                "added": True,
                "code": text,
                "name": name,
                "category": category,
                "is_demo": False,
                "note": "已加入「我的基金」。",
            }

    def remove_my_fund(self, code: str) -> dict[str, Any]:
        text = str(code or "").strip()
        if text.startswith("fund."):
            text = text[5:]
        with self._my_lock:
            entries = self._read_my_entries()
            if not any(entry["code"] == text for entry in entries):
                if get_raw_fund(f"fund.{text}") is not None:
                    raise NotFoundError("样本基金不在「我的基金」中，无法移除")
                raise NotFoundError(f"未找到我的基金：{text}")
            self._write_my_entries(
                [entry for entry in entries if entry["code"] != text]
            )
        with self._cache_lock:
            self._cache.pop(text, None)
        return {"removed": True, "code": text}

    def _dataset_for(self, code: str, allow_network: bool) -> tuple[dict[str, Any], bool]:
        now = time.time()
        with self._cache_lock:
            cached = self._cache.get(code)
        if cached is not None and now - cached[0] <= self._cache_ttl():
            return cached[1], False
        if not allow_network:
            if cached is not None:
                return cached[1], True
            raise ProviderError("基金数据源处于冷却期或强制演示模式")
        started = time.perf_counter()
        try:
            dataset = self.provider.fetch_fund(code)
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_ok("eastmoney_fund", elapsed)
            with self._cache_lock:
                self._cache[code] = (time.time(), dataset)
            return dataset, False
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_error("eastmoney_fund", str(exc), elapsed, cooldown_seconds=120.0)
            if cached is not None:
                return cached[1], True
            raise

    @staticmethod
    def _period_return(series: pd.Series, days: int) -> float | None:
        if len(series) < 2:
            return None
        end_date = series.index[-1]
        subset = series[series.index >= end_date - pd.Timedelta(days=days)]
        if len(subset) < 2:
            return None
        start = float(subset.iloc[0])
        end = float(subset.iloc[-1])
        if start <= 0:
            return None
        return round(end / start - 1.0, 4)

    @staticmethod
    def _monthly_series(
        cumulative: pd.Series, unit: pd.Series, end: pd.Timestamp
    ) -> list[dict[str, Any]]:
        if len(cumulative) == 0:
            return []
        subset = cumulative[cumulative.index >= end - pd.Timedelta(days=3 * 365 + 7)]
        buckets: list[tuple[pd.Timestamp, float]] = []
        seen: dict[tuple[int, int], int] = {}
        for timestamp, value in subset.items():
            key = (timestamp.year, timestamp.month)
            if key in seen:
                buckets[seen[key]] = (timestamp, float(value))
            else:
                seen[key] = len(buckets)
                buckets.append((timestamp, float(value)))
        if not buckets or buckets[-1][0] != subset.index[-1]:
            buckets.append((subset.index[-1], float(subset.iloc[-1])))
        points: list[dict[str, Any]] = []
        for timestamp, value in buckets:
            unit_value = unit.get(timestamp)
            points.append(
                {
                    "date": timestamp.strftime("%Y-%m-%d"),
                    "nav": round(float(value), 4),
                    "unit_nav": round(float(unit_value), 4) if unit_value is not None else round(float(value), 4),
                }
            )
        return points

    def _build_fund_real(
        self, raw: dict[str, Any], dataset: dict[str, Any], stale: bool, today: date
    ) -> dict[str, Any]:
        cumulative_map = dataset.get("cumulative_nav") or {}
        unit_map = dataset.get("unit_nav") or {}
        cumulative = pd.Series(
            {pd.Timestamp(day): float(nav) for day, nav in cumulative_map.items() if nav is not None},
            dtype=float,
        )
        cumulative = cumulative[cumulative > 0].sort_index()
        if len(cumulative) < 60:
            raise ProviderError("历史净值不足 60 个交易日，暂无法计算指标")
        unit = pd.Series(
            {pd.Timestamp(day): float(nav) for day, nav in unit_map.items() if nav is not None},
            dtype=float,
        )
        unit = unit[unit > 0].sort_index()
        end = cumulative.index[-1]
        slice_3y = cumulative[cumulative.index >= end - pd.Timedelta(days=3 * 365 + 7)]
        if len(slice_3y) < 60:
            raise ProviderError("近 3 年净值数据不足，暂无法计算 3 年指标")
        metrics = _compute_metrics(slice_3y, 0.02)
        fees = dataset.get("fees") or {}
        management_fee = fees.get("management_fee")
        raw_fee = raw.get("fee_rate")
        fee_rate = management_fee if management_fee is not None else raw_fee
        fee_rate_value = round(float(fee_rate), 6) if fee_rate is not None else None
        latest_unit = float(unit.iloc[-1]) if len(unit) else float(cumulative.iloc[-1])
        latest_cumulative = float(cumulative.iloc[-1])
        return {
            "symbol": raw["symbol"],
            "code": raw["code"],
            "name": dataset.get("name") or raw["name"],
            "category": raw["category"],
            "company": raw["company"],
            "fee_rate": fee_rate_value,
            "custody_fee": fees.get("custody_fee"),
            "sales_service_fee": fees.get("sales_service_fee"),
            "fee_source": "eastmoney_fund" if management_fee is not None else "catalog",
            "is_custom": bool(raw.get("_is_custom")),
            "benchmark": raw["benchmark"],
            "risk": raw["risk"],
            "description": raw["description"],
            "rating": None,
            "aum": dataset.get("aum"),
            "aum_date": dataset.get("aum_date"),
            "managers": dataset.get("managers") or [],
            "source": "eastmoney_fund",
            "source_label": "东方财富（基金）",
            "is_demo": False,
            "stale": bool(stale),
            "data_note": "基金数据源暂不可用，显示上次成功的缓存数据（可能滞后）" if stale else None,
            "nav_date": end.strftime("%Y-%m-%d"),
            "latest_nav": round(latest_unit, 4),
            "latest_cumulative_nav": round(latest_cumulative, 4),
            "nav_basis": "cumulative_nav",
            "metrics": {
                "return_1m": self._period_return(cumulative, 30),
                "return_3m": self._period_return(cumulative, 91),
                "return_6m": self._period_return(cumulative, 183),
                "return_1y": self._period_return(cumulative, 365),
                "return_3y_annualized": metrics["annualized_return"],
                "annualized_vol": metrics["annualized_vol"],
                "max_drawdown": metrics["max_drawdown"],
                "sharpe": metrics["sharpe"],
                "calmar": metrics["calmar"],
            },
            "nav_series": self._monthly_series(cumulative, unit, end),
        }

    def _build_fund_demo(self, raw: dict[str, Any], today: date) -> dict[str, Any]:
        seed = zlib.crc32(raw["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = np.random.default_rng(seed)
        n_days = 252 * 3
        index = pd.bdate_range(end=pd.Timestamp(today), periods=n_days)
        t = np.arange(n_days, dtype=np.float64)
        default_vol, default_drift = _default_demo_params(raw.get("category") or "其他")
        vol = float(raw.get("_demo_vol", default_vol))
        drift = float(raw.get("_demo_drift", default_drift))
        daily_vol = vol / math.sqrt(252.0)
        cycle = 0.07 * np.sin(2 * np.pi * t / (252.0 * 2.4) + (seed % 360) / 57.2958)
        log_ret = (drift + cycle) / 252.0 - 0.5 * daily_vol**2 + rng.normal(0.0, daily_vol, n_days)
        nav = pd.Series(np.exp(np.cumsum(log_ret)), index=index)

        metrics_block = _compute_metrics(nav, 0.02)
        return_1y = float(nav.iloc[-1] / nav.iloc[-253] - 1.0) if n_days > 253 else 0.0
        monthly = nav.resample("ME").last()
        nav_series = [
            {"date": timestamp.strftime("%Y-%m-%d"), "nav": round(float(value), 4), "unit_nav": round(float(value), 4)}
            for timestamp, value in monthly.items()
        ]
        aum = round(30.0 + (seed >> 5) % 1200 * 0.1, 1)
        rating = 3 + seed % 3
        return {
            "symbol": raw["symbol"],
            "code": raw["code"],
            "name": raw["name"],
            "category": raw["category"],
            "company": raw["company"],
            "fee_rate": raw.get("fee_rate"),
            "custody_fee": None,
            "sales_service_fee": None,
            "fee_source": "catalog",
            "is_custom": bool(raw.get("_is_custom")),
            "benchmark": raw["benchmark"],
            "risk": raw["risk"],
            "description": raw["description"],
            "rating": rating,
            "aum": aum,
            "aum_date": None,
            "managers": raw.get("managers") or [],
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "data_note": "演示净值与指标（程序模拟，不代表真实基金）",
            "nav_date": index[-1].strftime("%Y-%m-%d"),
            "latest_nav": round(float(nav.iloc[-1]), 4),
            "latest_cumulative_nav": round(float(nav.iloc[-1]), 4),
            "nav_basis": "unit_nav",
            "metrics": {
                "return_1m": self._period_return(nav, 30),
                "return_3m": self._period_return(nav, 91),
                "return_6m": self._period_return(nav, 183),
                "return_1y": round(return_1y, 4),
                "return_3y_annualized": metrics_block["annualized_return"],
                "annualized_vol": metrics_block["annualized_vol"],
                "max_drawdown": metrics_block["max_drawdown"],
                "sharpe": metrics_block["sharpe"],
                "calmar": metrics_block["calmar"],
            },
            "nav_series": nav_series,
        }

    def _finalize_overview(self, funds: list[dict[str, Any]]) -> dict[str, Any]:
        real_rankable = [
            fund
            for fund in funds
            if not fund.get("is_demo") and (fund.get("metrics") or {}).get("sharpe") is not None
        ]
        if len(real_rankable) >= 3:
            ranked = sorted(
                real_rankable,
                key=lambda item: float(item["metrics"]["sharpe"]),
                reverse=True,
            )
            total = len(ranked)
            for index, fund in enumerate(ranked, start=1):
                pos = index / total
                fund["rating"] = 5 if pos <= 0.2 else 4 if pos <= 0.4 else 3 if pos <= 0.6 else 2 if pos <= 0.8 else 1
                fund["rating_note"] = (
                    "教学星级（演示方法，非晨星官方评级）：按本页真实基金近 3 年夏普比率分位排名，"
                    f"样本仅 {total} 只（含「我的基金」时随增删变化），不具同类排名意义"
                )
        for fund in funds:
            if fund.get("is_demo"):
                fund["rating_note"] = "演示星级（模拟数据，不代表真实评级）"
            elif fund.get("rating") is None:
                fund["rating_note"] = "真实基金样本不足 3 只或夏普缺失，未计算教学星级"

        categories = [c for c in FUND_CATEGORY_ORDER if any(f["category"] == c for f in funds)]
        my_codes = [fund["code"] for fund in funds if fund.get("is_custom")]
        count = len(funds)
        real_count = sum(1 for fund in funds if not fund.get("is_demo"))
        demo_count = count - real_count
        stale_count = sum(1 for fund in funds if not fund.get("is_demo") and fund.get("stale"))
        # Summary aggregates never blend simulated rows into real averages: when
        # at least one real fund exists, only real funds feed the summary; all-demo
        # mode aggregates the demo sample and says so in the UI.
        sample = [fund for fund in funds if not fund.get("is_demo")] if real_count > 0 else funds
        return_values = [
            float(fund["metrics"]["return_1y"])
            for fund in sample
            if (fund.get("metrics") or {}).get("return_1y") is not None
        ]
        fee_values = [float(fund["fee_rate"]) for fund in sample if fund.get("fee_rate") is not None]
        rating_values = [int(fund["rating"]) for fund in sample if fund.get("rating") is not None]
        avg_return_1y = round(sum(return_values) / len(return_values), 4) if return_values else 0.0
        avg_fee = round(sum(fee_values) / len(fee_values), 4) if fee_values else 0.0
        avg_rating = round(sum(rating_values) / len(rating_values), 2) if rating_values else 0.0
        nav_dates = [str(fund["nav_date"]) for fund in funds if fund.get("nav_date")]
        data_as_of = max(nav_dates) if nav_dates else None

        if real_count == 0:
            source = "demo"
            source_label = "演示数据"
            is_demo = True
            mixed = False
            disclaimer = (
                "当前为演示模式：基金净值、指标、规模与评级均为程序模拟的演示数据，不代表任何真实基金的历史表现或评级；"
                "真实数据源可用时会自动改用东方财富公开基金净值（失败时仍可能逐只回退并明确标注）。"
            )
        elif demo_count == 0:
            source = "eastmoney_fund"
            source_label = "东方财富（基金）"
            is_demo = False
            mixed = False
            stale_note = f"；其中 {stale_count} 只基金显示上次成功缓存（数据源暂不可用）" if stale_count else ""
            disclaimer = (
                "净值/累计净值来自东方财富公开基金接口（历史净值 + 最新披露）；管理费/托管费/销售服务费来自基金档案页"
                "（以基金合同与最新公告为准）；规模与基金经理来自东财基金页面。阶段收益、回撤、波动、夏普按日频累计净值"
                "计算（近 3 年区间，252 交易日年化）；累计净值口径近似包含现金分红但未按红利再投资复利；"
                "教学星级为本页样本内近 3 年夏普分位排名（方法演示，非晨星官方评级），不构成投资建议"
                + stale_note
                + "。"
            )
        else:
            source = "mixed"
            source_label = "真实数据 + 演示数据（部分回退）"
            is_demo = True
            mixed = True
            disclaimer = (
                f"共 {count} 只基金中 {real_count} 只为东方财富公开真实净值，{demo_count} 只获取失败或处于冷却期已回退为"
                "明确标注的演示数据（见各行徽标与说明）；演示行不得用于判断真实基金，真实行口径同真实数据说明。"
            )
        if my_codes:
            disclaimer = (
                disclaimer.rstrip("。")
                + f"；「我的基金」{len(my_codes)} 只已计入本页样本、同类组与教学星级，添加/移除会改变样本分位（非晨星官方评级）。"
            )

        return {
            "funds": funds,
            "categories": categories,
            "summary": {
                "count": count,
                "sample_count": len(sample),
                "avg_return_1y": avg_return_1y,
                "avg_fee_rate": avg_fee,
                "avg_rating": avg_rating,
            },
            "source": source,
            "source_label": source_label,
            "is_demo": is_demo,
            "mixed": mixed,
            "real_count": real_count,
            "demo_count": demo_count,
            "stale_count": stale_count,
            "data_as_of": data_as_of,
            "my_fund_codes": my_codes,
            "updated_at": iso_now(),
            "disclaimer": disclaimer,
        }

    def overview(self) -> dict[str, Any]:
        today = _today()
        raw_funds = self._overview_raw_funds()
        force_demo = bool(self.settings is not None and self.settings.force_demo)
        if force_demo:
            funds = [self._build_fund_demo(raw, today) for raw in raw_funds]
            return self._finalize_overview(funds)
        allow_network = self.registry is None or self.registry.available("eastmoney_fund")

        def load(raw: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any] | None, bool, str | None]:
            try:
                dataset, stale = self._dataset_for(raw["code"], allow_network)
                return raw, dataset, stale, None
            except Exception as exc:  # noqa: BLE001 - per-fund isolated fallback
                return raw, None, False, str(exc)

        with ThreadPoolExecutor(max_workers=4) as executor:
            results = list(executor.map(load, raw_funds))

        funds: list[dict[str, Any]] = []
        for raw, dataset, stale, error in results:
            if dataset is not None:
                try:
                    funds.append(self._build_fund_real(raw, dataset, stale, today))
                    continue
                except Exception as exc:  # noqa: BLE001
                    error = str(exc)
            demo = self._build_fund_demo(raw, today)
            demo["data_note"] = f"真实净值获取失败，已回退演示数据（{(error or '未知原因')[:160]}）"
            funds.append(demo)
        return self._finalize_overview(funds)

    def research_series(self, code: str) -> dict[str, Any]:
        """Daily cumulative NAV for on-demand fund deep research (S5-003)."""
        raw = self.find_raw_fund(code)
        if raw is None:
            raise NotFoundError(f"未找到基金：{code}")
        today = _today()

        def demo_payload() -> dict[str, Any]:
            seed = zlib.crc32(raw["symbol"].encode("utf-8")) & 0xFFFFFFFF
            rng = np.random.default_rng(seed)
            n_days = 252 * 3
            index = pd.bdate_range(end=pd.Timestamp(today), periods=n_days)
            t = np.arange(n_days, dtype=np.float64)
            default_vol, default_drift = _default_demo_params(raw.get("category") or "其他")
            vol = float(raw.get("_demo_vol", default_vol))
            drift = float(raw.get("_demo_drift", default_drift))
            daily_vol = vol / math.sqrt(252.0)
            cycle = 0.07 * np.sin(2 * np.pi * t / (252.0 * 2.4) + (seed % 360) / 57.2958)
            log_ret = (
                (drift + cycle) / 252.0
                - 0.5 * daily_vol**2
                + rng.normal(0.0, daily_vol, n_days)
            )
            nav = np.exp(np.cumsum(log_ret))
            cumulative = {
                timestamp.strftime("%Y-%m-%d"): round(float(value), 6)
                for timestamp, value in zip(index, nav)
            }
            return {
                "code": code,
                "cumulative_nav": cumulative,
                "manager_details": [],
                "scale_history": [],
                "is_demo": True,
                "stale": False,
            }

        force_demo = bool(self.settings is not None and self.settings.force_demo)
        if force_demo:
            return demo_payload()
        if self.registry is not None and not self.registry.available("eastmoney_fund"):
            with self._cache_lock:
                cached = self._cache.get(code)
            if cached is not None:
                return {
                    "code": code,
                    "cumulative_nav": cached[1].get("cumulative_nav") or {},
                    "manager_details": cached[1].get("manager_details") or [],
                    "scale_history": cached[1].get("scale_history") or [],
                    "is_demo": False,
                    "stale": True,
                }
            return demo_payload()
        try:
            dataset, stale = self._dataset_for(code, True)
            return {
                "code": code,
                "cumulative_nav": dataset.get("cumulative_nav") or {},
                "manager_details": dataset.get("manager_details") or [],
                "scale_history": dataset.get("scale_history") or [],
                "is_demo": False,
                "stale": bool(stale),
            }
        except Exception:  # noqa: BLE001 - research falls back to deterministic demo series
            return demo_payload()


# ---------------------------------------------------------------------------
# Research lab service
# ---------------------------------------------------------------------------


class LabService:
    def __init__(self, kline: KlineService) -> None:
        self.kline = kline

    def compare(
        self,
        symbols: list[str],
        range_key: str = "3y",
        start: str | None = None,
        end: str | None = None,
        risk_free_rate: float = 0.02,
    ) -> dict[str, Any]:
        cleaned: list[str] = []
        for symbol in symbols:
            if symbol not in cleaned:
                cleaned.append(symbol)
        if not cleaned:
            raise ServiceError("请至少选择一个标的")
        if len(cleaned) > 6:
            raise ServiceError("最多同时对比 6 个标的，避免图表过于拥挤")
        if any(symbol.startswith("hk.") for symbol in cleaned):
            raise ServiceError("港股暂不支持研究实验室对比：港股以港元计价、交易规则不同，跨币种对比未做汇率折算，后续阶段单独支持。")
        if not (0.0 <= risk_free_rate <= 0.2):
            raise ServiceError("无风险利率参数应在 0 到 0.2 之间（例如 0.02 表示 2%）")

        payloads: list[dict[str, Any]] = []
        for symbol in cleaned:
            payloads.append(
                self.kline.get_kline(
                    symbol,
                    range_key=range_key,
                    adjust="qfq",
                    period="daily",
                    start=start,
                    end=end,
                )
            )

        frames: dict[str, pd.Series] = {}
        for payload in payloads:
            bars = payload["bars"]
            if not bars:
                raise ServiceError(f"{payload['name']} 在所选区间内没有行情数据")
            series = pd.Series(
                {bar["date"]: float(bar["close"]) for bar in bars},
                dtype=float,
            ).sort_index()
            frames[payload["symbol"]] = series

        aligned = pd.DataFrame(frames).sort_index().dropna(how="any")
        if len(aligned) < 5:
            raise ServiceError("所选标的在区间内的共同交易日不足，请调整区间或标的")

        normalized = aligned / aligned.iloc[0]
        drawdown_frame = aligned / aligned.cummax() - 1.0
        dates = [str(item) for item in aligned.index]

        series_out = {
            symbol: [round(float(value), 4) for value in normalized[symbol]]
            for symbol in cleaned
        }
        drawdowns_out = {
            symbol: [round(float(value), 4) for value in drawdown_frame[symbol]]
            for symbol in cleaned
        }

        payload_by_symbol = {payload["symbol"]: payload for payload in payloads}
        metrics: list[dict[str, Any]] = []
        for symbol in cleaned:
            block = _compute_metrics(aligned[symbol], risk_free_rate)
            payload = payload_by_symbol[symbol]
            metrics.append(
                {
                    "symbol": symbol,
                    "name": payload["name"],
                    "type": payload["type"],
                    "source": payload["source"],
                    "is_demo": payload["is_demo"],
                    **block,
                }
            )

        correlation_frame = aligned.pct_change().dropna().corr()
        matrix = [
            [round(float(correlation_frame.loc[row, col]), 3) for col in cleaned]
            for row in cleaned
        ]
        sources = {payload["symbol"]: payload["source"] for payload in payloads}
        is_demo = any(payload["is_demo"] for payload in payloads)

        return {
            "range": range_key,
            "start": dates[0],
            "end": dates[-1],
            "trading_days": len(aligned),
            "dates": dates,
            "series": series_out,
            "drawdowns": drawdowns_out,
            "metrics": metrics,
            "correlation": {"symbols": cleaned, "matrix": matrix},
            "sources": sources,
            "source_labels": {symbol: SOURCE_LABELS.get(source, source) for symbol, source in sources.items()},
            "is_demo": is_demo,
            "risk_free_rate": risk_free_rate,
            "generated_at": iso_now(),
            "notes": [
                "区间起点净值归一为 1.0，便于比较累计走势；不代表可投资业绩。",
                "年化收益按 252 个交易日折算；夏普比率使用界面设定的无风险利率。",
                "最大回撤按区间内每日收盘净值计算；真实回测还需考虑交易成本、滑点与涨跌停限制。",
            ],
        }

    def attribution(
        self,
        symbols: list[str],
        benchmark: str = "sh.000300",
        range_key: str = "3y",
        start: str | None = None,
        end: str | None = None,
        risk_free_rate: float = 0.02,
        rolling_window: int = 60,
    ) -> dict[str, Any]:
        """CAPM attribution vs a benchmark: beta, alpha, R², rolling stats,
        drawdown episodes, calendar-year and monthly returns.

        All figures are sample statistics of the chosen window (price-based,
        before fees/taxes) and depend on the benchmark, window and frequency.
        """
        cleaned: list[str] = []
        for symbol in symbols:
            if symbol not in cleaned:
                cleaned.append(symbol)
        if not cleaned:
            raise ServiceError("请至少选择一个标的")
        if len(cleaned) > 6:
            raise ServiceError("最多同时对比 6 个标的，避免图表过于拥挤")
        bench_symbol = str(benchmark or "").strip()
        if not bench_symbol:
            raise ServiceError("请选择基准（例如沪深300 sh.000300）")
        if any(symbol.startswith("hk.") for symbol in cleaned) or bench_symbol.startswith("hk."):
            raise ServiceError(
                "港股暂不支持研究实验室归因：港股以港元计价、交易规则不同，跨币种对比未做汇率折算，后续阶段单独支持。"
            )
        if not (0.0 <= risk_free_rate <= 0.2):
            raise ServiceError("无风险利率参数应在 0 到 0.2 之间（例如 0.02 表示 2%）")
        try:
            window = int(rolling_window)
        except (TypeError, ValueError) as exc:
            raise ServiceError("滚动窗口应为 20 到 250 之间的交易日数") from exc
        if window < 20 or window > 250:
            raise ServiceError("滚动窗口应在 20 到 250 个交易日之间")

        payloads: list[dict[str, Any]] = []
        for symbol in cleaned:
            payloads.append(
                self.kline.get_kline(
                    symbol,
                    range_key=range_key,
                    adjust="qfq",
                    period="daily",
                    start=start,
                    end=end,
                )
            )
        bench_payload = self.kline.get_kline(
            bench_symbol,
            range_key=range_key,
            adjust="qfq",
            period="daily",
            start=start,
            end=end,
        )

        frames: dict[str, pd.Series] = {}
        for payload in payloads:
            bars = payload["bars"]
            if not bars:
                raise ServiceError(f"{payload['name']} 在所选区间内没有行情数据")
            frames[payload["symbol"]] = pd.Series(
                {bar["date"]: float(bar["close"]) for bar in bars}, dtype=float
            ).sort_index()
        bench_bars = bench_payload["bars"]
        if not bench_bars:
            raise ServiceError(f"基准 {bench_payload['name']} 在所选区间内没有行情数据")
        bench_series = pd.Series(
            {bar["date"]: float(bar["close"]) for bar in bench_bars}, dtype=float
        ).sort_index()

        aligned = pd.DataFrame({**frames, "__bench__": bench_series}).sort_index().dropna(how="any")
        if len(aligned) < 30:
            raise ServiceError(
                f"所选标的与基准在区间内的共同交易日仅 {len(aligned)} 天，至少需要 30 天才能做归因；请调整区间或标的"
            )
        dates = [str(item) for item in aligned.index]
        asset_closes = aligned[cleaned]
        bench_close = aligned["__bench__"]
        ret_df = asset_closes.pct_change().iloc[1:]
        bench_ret = bench_close.pct_change().iloc[1:]
        rf_daily = _annualized_rf_daily(risk_free_rate)

        bench_metrics = _compute_metrics(bench_close, risk_free_rate)
        normalized = asset_closes.div(asset_closes.iloc[0])
        bench_normalized = bench_close / bench_close.iloc[0]
        drawdown_frame = asset_closes.div(asset_closes.cummax()) - 1.0
        bench_drawdown = bench_close / bench_close.cummax() - 1.0

        payload_by_symbol = {payload["symbol"]: payload for payload in payloads}
        metrics: list[dict[str, Any]] = []
        drawdown_episodes: dict[str, list[dict[str, Any]]] = {}
        for symbol in cleaned:
            payload = payload_by_symbol[symbol]
            block = _compute_metrics(asset_closes[symbol], risk_free_rate)
            capm = _capm_stats(ret_df[symbol], bench_ret, risk_free_rate)
            metrics.append(
                {
                    "symbol": symbol,
                    "name": payload["name"],
                    "type": payload["type"],
                    "source": payload["source"],
                    "source_label": payload.get("source_label")
                    or SOURCE_LABELS.get(payload["source"], payload["source"]),
                    "is_demo": payload["is_demo"],
                    **block,
                    "sortino": _sortino_ratio(ret_df[symbol], block["annualized_return"], risk_free_rate),
                    **capm,
                }
            )
            drawdown_episodes[symbol] = _drawdown_episodes(
                dates, asset_closes[symbol].to_numpy(dtype=float), top_n=3
            )
        drawdown_episodes["__benchmark__"] = _drawdown_episodes(
            dates, bench_close.to_numpy(dtype=float), top_n=3
        )

        # Rolling CAPM / risk statistics on daily returns.
        rolling_payload: dict[str, Any] = {
            "window": window,
            "dates": [],
            "beta": {symbol: [] for symbol in cleaned},
            "alpha_annual": {symbol: [] for symbol in cleaned},
            "volatility": {symbol: [] for symbol in cleaned},
            "sharpe": {symbol: [] for symbol in cleaned},
            "correlation": {symbol: [] for symbol in cleaned},
            "available": False,
        }
        if len(ret_df) >= window:
            excess_ret = ret_df - rf_daily
            excess_bench = bench_ret - rf_daily
            roll_var = excess_bench.rolling(window).var()
            roll_cov = excess_ret.rolling(window).cov(excess_bench)
            roll_beta = roll_cov.div(roll_var, axis=0)
            roll_alpha_daily = excess_ret.rolling(window).mean().sub(
                roll_beta.mul(excess_bench.rolling(window).mean(), axis=0)
            )
            roll_vol = ret_df.rolling(window).std() * math.sqrt(252.0)
            roll_sharpe = (ret_df.rolling(window).mean() * 252.0 - risk_free_rate).div(roll_vol)
            roll_corr = ret_df.rolling(window).corr(bench_ret)
            rolling_dates = [str(item) for item in ret_df.index[window - 1 :]]
            rolling_payload["dates"] = rolling_dates
            rolling_payload["available"] = True
            for symbol in cleaned:
                rolling_payload["beta"][symbol] = [
                    _round_or_none(value, 4) for value in roll_beta[symbol].iloc[window - 1 :]
                ]
                rolling_payload["alpha_annual"][symbol] = [
                    _round_or_none(value * 252.0, 4)
                    for value in roll_alpha_daily[symbol].iloc[window - 1 :]
                ]
                rolling_payload["volatility"][symbol] = [
                    _round_or_none(value, 4) for value in roll_vol[symbol].iloc[window - 1 :]
                ]
                rolling_payload["sharpe"][symbol] = [
                    _round_or_none(value, 3) for value in roll_sharpe[symbol].iloc[window - 1 :]
                ]
                rolling_payload["correlation"][symbol] = [
                    _round_or_none(value, 4) for value in roll_corr[symbol].iloc[window - 1 :]
                ]

        years = sorted({str(item)[:4] for item in ret_df.index})
        months = sorted({str(item)[:7] for item in ret_df.index})
        bench_annual = _compound_by_key(bench_ret, 4)
        bench_monthly = _compound_by_key(bench_ret, 7)
        annual_by_symbol: dict[str, list[dict[str, Any]]] = {}
        monthly_by_symbol: dict[str, list[float | None]] = {}
        for symbol in cleaned:
            annual_compound = _compound_by_key(ret_df[symbol], 4)
            rows: list[dict[str, Any]] = []
            for year in years:
                asset_value = annual_compound.get(year)
                bench_value = bench_annual.get(year)
                rows.append(
                    {
                        "year": year,
                        "return": asset_value,
                        "benchmark_return": bench_value,
                        "excess_return": (
                            _round_or_none(asset_value - bench_value, 4)
                            if asset_value is not None and bench_value is not None
                            else None
                        ),
                    }
                )
            annual_by_symbol[symbol] = rows
            monthly_compound = _compound_by_key(ret_df[symbol], 7)
            monthly_by_symbol[symbol] = [monthly_compound.get(month) for month in months]

        sources = {payload["symbol"]: payload["source"] for payload in payloads}
        source_labels = {
            symbol: SOURCE_LABELS.get(source, source) for symbol, source in sources.items()
        }
        is_demo = any(payload["is_demo"] for payload in payloads) or bool(
            bench_payload["is_demo"]
        )
        notes = [
            "收益与风险指标按标的与基准的共同交易日对齐、日频计算；年化按 252 个交易日折算，无风险利率按 (1+rf)^(1/252)-1 折算到日。",
            "Beta / Alpha 来自 CAPM 回归（普通最小二乘）：(r_i − rf) = α + β(r_m − rf) + ε；Alpha 年化 = α_日 × 252（算术年化）。",
            "t 值与 p 值为大样本正态近似（|t| ≥ 1.96 约对应 5% 水平），不等于经济显著；Alpha 不显著时应视为与噪声无法区分。",
            "R² 表示基准对标的波动的解释力；R² 偏低时 Beta 与 Alpha 的解读需谨慎。Alpha / Beta 会随基准、区间、频率变化，且未扣除交易费用与税费。",
            "使用前复权收盘价（含分红再投近似）；若基准为价格指数（如沪深300）不含股息，则高股息标的的 Alpha 会包含股息贡献；可改用复权 ETF 基准对照。",
            "回撤区间按区间内收盘净值计算；未修复回撤的 recovery_date 为空，总天数按至区间末计算。",
            "择时/选股能力不能仅凭单一区间 Alpha 判断；本页为历史描述与归因，不预测未来，不构成投资建议。",
        ]
        if not rolling_payload["available"]:
            notes.append("所选区间共同交易日少于滚动窗口，滚动 Beta / Alpha 暂无数据；请缩短滚动窗口或拉长区间。")

        return {
            "range": range_key,
            "start": dates[0],
            "end": dates[-1],
            "trading_days": len(aligned),
            "dates": dates,
            "benchmark": {
                "symbol": bench_payload["symbol"],
                "name": bench_payload["name"],
                "type": bench_payload["type"],
                "source": bench_payload["source"],
                "source_label": bench_payload.get("source_label")
                or SOURCE_LABELS.get(bench_payload["source"], bench_payload["source"]),
                "is_demo": bench_payload["is_demo"],
                "total_return": bench_metrics["total_return"],
                "annualized_return": bench_metrics["annualized_return"],
                "annualized_vol": bench_metrics["annualized_vol"],
                "max_drawdown": bench_metrics["max_drawdown"],
                "sharpe": bench_metrics["sharpe"],
            },
            "series": {
                symbol: [round(float(value), 4) for value in normalized[symbol]]
                for symbol in cleaned
            },
            "benchmark_series": [round(float(value), 4) for value in bench_normalized],
            "drawdowns": {
                symbol: [round(float(value), 4) for value in drawdown_frame[symbol]]
                for symbol in cleaned
            },
            "benchmark_drawdown": [round(float(value), 4) for value in bench_drawdown],
            "metrics": metrics,
            "rolling": rolling_payload,
            "drawdown_episodes": drawdown_episodes,
            "annual_returns": {
                "years": years,
                "benchmark": [bench_annual.get(year) for year in years],
                "by_symbol": annual_by_symbol,
            },
            "monthly_returns": {
                "months": months,
                "benchmark": [bench_monthly.get(month) for month in months],
                "by_symbol": monthly_by_symbol,
            },
            "sources": sources,
            "source_labels": source_labels,
            "is_demo": is_demo,
            "risk_free_rate": risk_free_rate,
            "price_adjust": "qfq",
            "model": "CAPM-OLS",
            "generated_at": iso_now(),
            "notes": notes,
        }


# ---------------------------------------------------------------------------
# Backtest service (self-written, deliberately transparent)
# ---------------------------------------------------------------------------


def _simple_ma(values: np.ndarray, window: int) -> np.ndarray:
    out = np.full(len(values), np.nan, dtype=float)
    if window <= 0 or len(values) < window:
        return out
    cumulative = np.cumsum(np.insert(values.astype(float), 0, 0.0))
    out[window - 1 :] = (cumulative[window:] - cumulative[:-window]) / float(window)
    return out


class BacktestService:
    """A small, readable daily backtester for the dual moving-average strategy.

    Every mechanic is explicit so it can be taught and audited:

    - signals use the close of day T; "next_open" executes at the open of T+1;
    - all-in / all-out, 100-share lots;
    - commission on both sides with a minimum ticket, stamp duty on stock sells;
    - slippage applied to the execution price;
    - optional approximate limit-up / limit-down fill check against prev close;
    - an optional "mistake" run (same-close execution, zero costs, no limits)
      returned only as a labelled counter-example.
    """

    def __init__(self, kline: KlineService) -> None:
        self.kline = kline

    @staticmethod
    def _price_limit_pct(inst: dict[str, Any]) -> float:
        if inst["type"] == "etf":
            return 0.20 if inst["symbol"] in {"sz.159915", "sh.588000"} else 0.10
        code = str(inst["code"])
        if code.startswith(("300", "301", "688", "689")):
            return 0.20
        return 0.10

    @staticmethod
    def _benchmark(
        bars: list[dict[str, Any]],
        initial_capital: float,
        risk_free_rate: float,
    ) -> dict[str, Any]:
        closes = np.array([float(bar["close"]) for bar in bars], dtype=float)
        equity = initial_capital * closes / closes[0]
        metrics = _compute_metrics(pd.Series(equity), risk_free_rate)
        metrics.update(
            {
                "final_equity": round(float(equity[-1]), 2),
                "total_pnl": round(float(equity[-1] - initial_capital), 2),
                "trade_count": 1,
                "round_trips": 0,
                "win_rate": None,
                "avg_trade_return": None,
                "total_fees": 0.0,
                "exposure": 1.0,
                "blocked_count": 0,
            }
        )
        drawdown = equity / np.maximum.accumulate(equity) - 1.0
        return {
            "label": "买入持有（收盘价归一，不计交易成本）",
            "equity": [round(float(value), 2) for value in equity],
            "drawdown": [round(float(value), 4) for value in drawdown],
            "metrics": metrics,
        }

    def _run_strategy(
        self,
        inst: dict[str, Any],
        bars: list[dict[str, Any]],
        *,
        fast_window: int,
        slow_window: int,
        initial_capital: float,
        commission_rate: float,
        stamp_duty_rate: float,
        slippage_rate: float,
        respect_price_limits: bool,
        execution: str,
        risk_free_rate: float,
        label: str,
    ) -> dict[str, Any]:
        dates = [bar["date"] for bar in bars]
        opens = np.array([float(bar["open"]) for bar in bars], dtype=float)
        closes = np.array([float(bar["close"]) for bar in bars], dtype=float)
        n = len(bars)
        fast_ma = _simple_ma(closes, fast_window)
        slow_ma = _simple_ma(closes, slow_window)
        target = np.full(n, np.nan, dtype=float)
        valid = ~np.isnan(fast_ma) & ~np.isnan(slow_ma)
        target[valid] = (fast_ma[valid] > slow_ma[valid]).astype(float)
        limit_pct = self._price_limit_pct(inst)
        lot = 100

        cash = float(initial_capital)
        shares = 0
        avg_cost = 0.0
        entry_index: int | None = None
        equity = np.zeros(n, dtype=float)
        in_position = np.zeros(n, dtype=bool)
        trades: list[dict[str, Any]] = []
        blocked: list[dict[str, Any]] = []
        round_trip_returns: list[float] = []
        total_fees = 0.0

        def calc_commission(amount: float) -> float:
            if commission_rate <= 0:
                return 0.0
            return max(5.0, amount * commission_rate)

        for i in range(n):
            desired: float | None = None
            signal_index: int | None = None
            base_price: float | None = None
            if execution == "next_open":
                if i >= 1 and not math.isnan(target[i - 1]):
                    desired = float(target[i - 1])
                    signal_index = i - 1
                    base_price = float(opens[i])
            else:
                if not math.isnan(target[i]):
                    desired = float(target[i])
                    signal_index = i
                    base_price = float(closes[i])

            if desired is not None and signal_index is not None and base_price is not None:
                want_long = desired > 0.5
                signal_date = dates[signal_index]

                if want_long and shares == 0:
                    blocked_reason: str | None = None
                    if respect_price_limits and i >= 1:
                        prev_close = float(closes[i - 1])
                        if base_price >= prev_close * (1.0 + limit_pct) * 0.999:
                            blocked_reason = "涨停附近，无法买入（近似）"
                    if blocked_reason:
                        blocked.append(
                            {
                                "date": dates[i],
                                "side": "buy",
                                "price": round(base_price, 4),
                                "reason": blocked_reason,
                            }
                        )
                    else:
                        exec_price = base_price * (1.0 + slippage_rate)
                        quantity = int(math.floor(cash / (exec_price * lot))) * lot
                        while quantity > 0:
                            amount = quantity * exec_price
                            fee = calc_commission(amount)
                            if amount + fee <= cash + 1e-9:
                                break
                            quantity -= lot
                        if quantity <= 0:
                            raise ServiceError(
                                f"初始资金 {initial_capital:,.0f} 元不足以完成一手（{lot} 股/份）交易，"
                                "请提高初始资金或更换标的。"
                            )
                        amount = quantity * exec_price
                        fee = calc_commission(amount)
                        cash -= amount + fee
                        shares = quantity
                        avg_cost = (amount + fee) / shares
                        entry_index = i
                        total_fees += fee
                        trades.append(
                            {
                                "date": dates[i],
                                "side": "buy",
                                "price": round(exec_price, 4),
                                "shares": int(shares),
                                "amount": round(amount, 2),
                                "commission": round(fee, 2),
                                "stamp_duty": 0.0,
                                "fee_total": round(fee, 2),
                                "pnl": None,
                                "return_ratio": None,
                                "holding_days": None,
                                "reason": f"MA{fast_window} > MA{slow_window} 且空仓（信号日 {signal_date}）",
                            }
                        )

                elif (not want_long) and shares > 0:
                    blocked_reason = None
                    if respect_price_limits and i >= 1:
                        prev_close = float(closes[i - 1])
                        if base_price <= prev_close * (1.0 - limit_pct) * 1.001:
                            blocked_reason = "跌停附近，无法卖出（近似）"
                    if blocked_reason:
                        blocked.append(
                            {
                                "date": dates[i],
                                "side": "sell",
                                "price": round(base_price, 4),
                                "reason": blocked_reason,
                            }
                        )
                    else:
                        exec_price = base_price * (1.0 - slippage_rate)
                        amount = shares * exec_price
                        fee = calc_commission(amount)
                        stamp = amount * stamp_duty_rate if inst["type"] == "stock" else 0.0
                        proceeds = amount - fee - stamp
                        cash += proceeds
                        cost_basis = avg_cost * shares
                        pnl = proceeds - cost_basis
                        trade_return = pnl / cost_basis if cost_basis > 0 else 0.0
                        round_trip_returns.append(trade_return)
                        total_fees += fee + stamp
                        trades.append(
                            {
                                "date": dates[i],
                                "side": "sell",
                                "price": round(exec_price, 4),
                                "shares": int(shares),
                                "amount": round(amount, 2),
                                "commission": round(fee, 2),
                                "stamp_duty": round(stamp, 2),
                                "fee_total": round(fee + stamp, 2),
                                "pnl": round(pnl, 2),
                                "return_ratio": round(trade_return, 4),
                                "holding_days": (i - entry_index) if entry_index is not None else None,
                                "reason": f"MA{fast_window} < MA{slow_window}（信号日 {signal_date}）",
                            }
                        )
                        shares = 0
                        avg_cost = 0.0
                        entry_index = None

            equity[i] = cash + shares * float(closes[i])
            in_position[i] = shares > 0

        metrics = _compute_metrics(pd.Series(equity), risk_free_rate)
        metrics.update(
            {
                "final_equity": round(float(equity[-1]), 2),
                "total_pnl": round(float(equity[-1] - initial_capital), 2),
                "trade_count": len(trades),
                "round_trips": len(round_trip_returns),
                "win_rate": (
                    round(sum(1 for item in round_trip_returns if item > 0) / len(round_trip_returns), 4)
                    if round_trip_returns
                    else None
                ),
                "avg_trade_return": (
                    round(float(np.mean(round_trip_returns)), 4) if round_trip_returns else None
                ),
                "total_fees": round(total_fees, 2),
                "exposure": round(float(in_position.mean()), 4),
                "blocked_count": len(blocked),
                "shares_at_end": int(shares),
                "position_at_end": bool(shares > 0),
            }
        )
        drawdown = equity / np.maximum.accumulate(equity) - 1.0
        return {
            "label": label,
            "execution": execution,
            "equity": [round(float(value), 2) for value in equity],
            "drawdown": [round(float(value), 4) for value in drawdown],
            "trades": trades,
            "blocked_trades": blocked,
            "metrics": metrics,
        }

    def run(
        self,
        symbol: str,
        range_key: str = "3y",
        fast_window: int = 20,
        slow_window: int = 60,
        initial_capital: float = 100000.0,
        commission_rate: float = 0.0003,
        stamp_duty_rate: float = 0.0005,
        slippage_rate: float = 0.001,
        respect_price_limits: bool = True,
        include_mistake_comparison: bool = True,
        risk_free_rate: float = 0.02,
    ) -> dict[str, Any]:
        if slow_window < fast_window + 2:
            raise ServiceError("慢线窗口必须大于快线窗口至少 2 个交易日")
        if symbol.startswith("hk."):
            raise ServiceError("港股暂不支持策略回测：港股交易成本（印花税等）、T+0 与整手规则与 A 股不同，后续阶段单独支持。")
        inst = get_raw_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金暂不支持策略回测，请前往「基金」页查看净值与指标。")
            raise NotFoundError(f"未找到标的：{symbol}")
        if inst["type"] not in {"stock", "etf"}:
            raise ServiceError("回测目前仅支持股票与 ETF；指数不可直接交易，场外基金请前往「基金」页。")

        payload = self.kline.get_kline(symbol, range_key=range_key, adjust="qfq", period="daily")
        bars = payload["bars"]
        needed = slow_window + 5
        if len(bars) < needed:
            raise ServiceError(
                f"数据不足：所选区间仅有 {len(bars)} 根K线，至少需要 {needed} 根"
                f"（慢线 {slow_window} + 5）。请扩大区间或调小均线窗口。"
            )
        min_open = min(float(bar["open"]) for bar in bars)
        minimum_capital = 100 * min_open * (1.0 + slippage_rate + commission_rate) + 5.0
        if initial_capital < minimum_capital:
            raise ServiceError(
                f"初始资金不足以买入 1 手（100 股/份）：该区间最低开盘价约 {min_open:.3f} 元，"
                f"至少需要约 {minimum_capital:,.0f} 元（当前 {initial_capital:,.0f} 元）。"
            )

        correct = self._run_strategy(
            inst,
            bars,
            fast_window=fast_window,
            slow_window=slow_window,
            initial_capital=initial_capital,
            commission_rate=commission_rate,
            stamp_duty_rate=stamp_duty_rate,
            slippage_rate=slippage_rate,
            respect_price_limits=respect_price_limits,
            execution="next_open",
            risk_free_rate=risk_free_rate,
            label="正确口径（次日开盘成交 + 全部成本）",
        )
        benchmark = self._benchmark(bars, initial_capital, risk_free_rate)
        mistake: dict[str, Any] | None = None
        if include_mistake_comparison:
            mistake = self._run_strategy(
                inst,
                bars,
                fast_window=fast_window,
                slow_window=slow_window,
                initial_capital=initial_capital,
                commission_rate=0.0,
                stamp_duty_rate=0.0,
                slippage_rate=0.0,
                respect_price_limits=False,
                execution="same_close",
                risk_free_rate=risk_free_rate,
                label="错误示范（当日收盘成交 + 零成本 + 忽略涨跌停）",
            )

        dates = [bar["date"] for bar in bars]
        notes = [
            "信号在收盘后生成，正确口径于下一交易日开盘成交并计入滑点，这是避免未来函数的基本做法。",
            "费用：佣金买卖双边收取、单笔最低 5 元；印花税仅在卖出股票时收取（ETF 免征）；均可在左侧调整。",
            "成交约束：按 100 股/份整手全仓买卖；涨跌停判断基于前收盘价的近似阈值，未处理停牌、盘口冲击与分红税费。",
            "价格口径：使用前复权日线；严格长期回测应注意前复权因子可能引入未来信息（见《回测的七个坑》）。",
        ]
        if mistake is not None:
            notes.append("「错误示范」固定使用当日收盘成交、零成本、忽略涨跌停，仅用于展示偏差，不能视为有效策略业绩。")
        if payload["is_demo"]:
            notes.append("当前行情为演示数据，回测结果仅用于验证流程，不代表真实市场。")

        return {
            "strategy": {
                "id": "dual_ma",
                "name": "双均线趋势（MA 金叉 / 死叉）",
                "description": "快线在慢线上方时持有，快线跌破慢线时空仓；信号使用收盘价计算。",
            },
            "symbol": payload["symbol"],
            "name": payload["name"],
            "type": payload["type"],
            "range": range_key,
            "start": dates[0],
            "end": dates[-1],
            "bars_count": len(bars),
            "source": payload["source"],
            "source_label": payload["source_label"],
            "is_demo": payload["is_demo"],
            "params": {
                "fast_window": fast_window,
                "slow_window": slow_window,
                "initial_capital": initial_capital,
                "commission_rate": commission_rate,
                "stamp_duty_rate": stamp_duty_rate,
                "slippage_rate": slippage_rate,
                "respect_price_limits": respect_price_limits,
                "include_mistake_comparison": include_mistake_comparison,
                "risk_free_rate": risk_free_rate,
                "lot_size": 100,
            },
            "dates": dates,
            "correct": correct,
            "benchmark": benchmark,
            "mistake": mistake,
            "notes": notes,
            "generated_at": iso_now(),
        }


# ---------------------------------------------------------------------------
# Watchlist service
# ---------------------------------------------------------------------------

DEFAULT_WATCHLIST = ["sh.510300", "sh.518880", "sh.511010", "sh.600519", "sz.300750"]
DEFAULT_WATCH_GROUP = "默认分组"


class WatchlistService:
    """Local watchlist stored in data/watchlist.json (read-only app, no broker).

    File format (backwards compatible with the old ``{"symbols": [...]}``)::

        {
          "symbols": ["sh.600519", ...],
          "meta": {"sh.600519": {"group": "核心", "note": "...", "tags": ["消费"]}}
        }
    """

    def __init__(
        self,
        path: Path,
        kline: KlineService,
        live_service: SituationService | None = None,
    ) -> None:
        self.path = Path(path)
        self.kline = kline
        self.live_service = live_service
        self._lock = threading.Lock()

    @staticmethod
    def normalize_meta(
        group: Any = None, note: Any = None, tags: Any = None
    ) -> dict[str, Any]:
        """Normalize user metadata: group ≤24 chars, note ≤300, tags ≤8×16."""
        cleaned_group = re.sub(r"\s+", " ", str(group or "")).strip()[:24] or DEFAULT_WATCH_GROUP
        cleaned_note = str(note or "").strip()[:300]
        raw_tags: list[str] = []
        if isinstance(tags, str):
            raw_tags = re.split(r"[,，;；\s]+", tags)
        elif isinstance(tags, (list, tuple)):
            raw_tags = [str(tag) for tag in tags]
        cleaned_tags: list[str] = []
        for tag in raw_tags:
            value = re.sub(r"\s+", " ", tag).strip()[:16]
            if value and value not in cleaned_tags:
                cleaned_tags.append(value)
            if len(cleaned_tags) >= 8:
                break
        return {"group": cleaned_group, "note": cleaned_note, "tags": cleaned_tags}

    @staticmethod
    def _is_default_meta(meta: dict[str, Any]) -> bool:
        return (
            meta.get("group", DEFAULT_WATCH_GROUP) == DEFAULT_WATCH_GROUP
            and not meta.get("note")
            and not meta.get("tags")
        )

    def _read_payload(self) -> dict[str, Any]:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
            raw_symbols = raw.get("symbols", []) if isinstance(raw, dict) else []
            raw_meta = raw.get("meta", {}) if isinstance(raw, dict) else {}
        except Exception:  # noqa: BLE001 - missing/corrupt file -> defaults
            return {"symbols": list(DEFAULT_WATCHLIST), "meta": {}}
        symbols: list[str] = []
        for symbol in raw_symbols:
            if not isinstance(symbol, str) or symbol in symbols:
                continue
            if get_raw_instrument(symbol) or guess_instrument(symbol):
                symbols.append(symbol)
        meta: dict[str, dict[str, Any]] = {}
        if isinstance(raw_meta, dict):
            for symbol in symbols:
                entry = raw_meta.get(symbol)
                if not isinstance(entry, dict):
                    continue
                normalized = self.normalize_meta(entry.get("group"), entry.get("note"), entry.get("tags"))
                if not self._is_default_meta(normalized):
                    meta[symbol] = normalized
        return {"symbols": symbols, "meta": meta}

    def _write_payload(self, symbols: list[str], meta: dict[str, dict[str, Any]]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps({"symbols": symbols, "meta": meta}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(self.path)

    def symbols(self) -> list[str]:
        return self._read_payload()["symbols"]

    # Kept for backwards compatibility with earlier call sites/tests.
    def _load(self) -> list[str]:
        return self.symbols()

    def count(self) -> int:
        return len(self.symbols())

    def export_data(self) -> dict[str, Any]:
        payload = self._read_payload()
        return {
            "version": 1,
            "exported_at": iso_now(),
            "symbols": payload["symbols"],
            "meta": payload["meta"],
        }

    def _attach_meta(self, items: list[dict[str, Any]], meta: dict[str, dict[str, Any]]) -> None:
        for item in items:
            entry = meta.get(str(item.get("symbol") or "")) or {}
            tags = entry.get("tags") if isinstance(entry.get("tags"), list) else []
            item["group"] = entry.get("group") or DEFAULT_WATCH_GROUP
            item["note"] = entry.get("note") or ""
            item["tags"] = list(tags)

    def list(self) -> dict[str, Any]:
        payload = self._read_payload()
        symbols, meta = payload["symbols"], payload["meta"]
        if self.live_service is not None:
            try:
                return self.live_service.watchlist_payload(symbols, meta)
            except Exception:  # noqa: BLE001 - never let live quote failure break the watchlist
                pass
        items: list[dict[str, Any]] = []
        for symbol in symbols:
            inst = get_raw_instrument(symbol)
            if inst is None:
                continue
            try:
                quote = self.kline.latest_quote(symbol)
                items.append({**public_instrument(inst), **quote})
            except Exception as exc:  # noqa: BLE001
                items.append(
                    {
                        **public_instrument(inst),
                        "price": None,
                        "change": None,
                        "pct_chg": None,
                        "date": None,
                        "spark": [],
                        "source": "unknown",
                        "source_label": "暂无数据",
                        "is_demo": False,
                        "error": str(exc),
                    }
                )
        self._attach_meta(items, meta)
        return {
            "items": items,
            "groups": sorted({str(item.get("group") or DEFAULT_WATCH_GROUP) for item in items}),
            "updated_at": iso_now(),
        }

    def add(self, symbol: str, group: str | None = None) -> dict[str, Any]:
        inst = get_raw_instrument(symbol)
        if inst is None and self.live_service is not None:
            inst = self.live_service.resolve_instrument(symbol)
        if inst is None:
            raise NotFoundError(f"未找到标的：{symbol}（场外基金暂不支持加入自选）")
        with self._lock:
            payload = self._read_payload()
            symbols, meta = payload["symbols"], payload["meta"]
            if symbol not in symbols:
                symbols.append(symbol)
            if group is not None:
                existing = meta.get(symbol) or {}
                normalized = self.normalize_meta(group, existing.get("note"), existing.get("tags"))
                if self._is_default_meta(normalized) or normalized["group"] == DEFAULT_WATCH_GROUP:
                    # Explicit group equal to default: keep other fields, drop default group storage.
                    merged = self.normalize_meta(None, existing.get("note"), existing.get("tags"))
                    if self._is_default_meta(merged):
                        meta.pop(symbol, None)
                    else:
                        meta[symbol] = merged
                else:
                    meta[symbol] = normalized
            self._write_payload(symbols, meta)
        return self.list()

    def remove(self, symbol: str) -> dict[str, Any]:
        with self._lock:
            payload = self._read_payload()
            symbols = [item for item in payload["symbols"] if item != symbol]
            meta = {key: value for key, value in payload["meta"].items() if key != symbol}
            self._write_payload(symbols, meta)
        return self.list()

    def update(
        self,
        symbol: str,
        group: str | None = None,
        note: str | None = None,
        tags: list[str] | None = None,
    ) -> dict[str, Any]:
        with self._lock:
            payload = self._read_payload()
            if symbol not in payload["symbols"]:
                raise NotFoundError(f"自选列表中没有该标的：{symbol}")
            normalized = self.normalize_meta(group, note, tags)
            if self._is_default_meta(normalized):
                payload["meta"].pop(symbol, None)
            else:
                payload["meta"][symbol] = normalized
            self._write_payload(payload["symbols"], payload["meta"])
        return self.list()

    def import_data(
        self,
        symbols: list[str],
        meta: dict[str, dict[str, Any]] | None = None,
        mode: str = "merge",
    ) -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        skipped: list[str] = []
        valid: list[str] = []
        for raw_symbol in symbols[:200]:
            symbol = str(raw_symbol or "").strip()
            if not symbol or symbol in valid:
                continue
            if get_raw_instrument(symbol) or guess_instrument(symbol):
                valid.append(symbol)
            elif symbol not in skipped:
                skipped.append(symbol)
        with self._lock:
            payload = self._read_payload()
            if mode == "replace":
                base_symbols: list[str] = []
                base_meta: dict[str, dict[str, Any]] = {}
            else:
                base_symbols = list(payload["symbols"])
                base_meta = dict(payload["meta"])
            for symbol in valid:
                if symbol not in base_symbols:
                    base_symbols.append(symbol)
            incoming_meta = meta or {}
            for symbol in base_symbols:
                entry = incoming_meta.get(symbol)
                if not isinstance(entry, dict):
                    continue
                normalized = self.normalize_meta(entry.get("group"), entry.get("note"), entry.get("tags"))
                if self._is_default_meta(normalized):
                    base_meta.pop(symbol, None)
                else:
                    base_meta[symbol] = normalized
            self._write_payload(base_symbols, base_meta)
        result = self.list()
        result["imported"] = len(valid)
        result["skipped"] = skipped
        result["mode"] = mode
        return result

    def reorder(self, symbols: list[str]) -> dict[str, Any]:
        """Persist a new display order.

        Unknown symbols are rejected (400) so a stale client cannot silently
        drop or relocate entries. Duplicates are ignored; any current symbol
        omitted from the request keeps its relative order at the end.
        """
        requested: list[str] = []
        for raw in symbols[:200]:
            symbol = str(raw or "").strip()
            if symbol and symbol not in requested:
                requested.append(symbol)
        if not requested:
            raise ServiceError("排序列表不能为空")
        with self._lock:
            payload = self._read_payload()
            current = payload["symbols"]
            unknown = [symbol for symbol in requested if symbol not in current]
            if unknown:
                raise ServiceError("以下标的不在自选列表中：" + "、".join(unknown[:8]))
            ordered = requested + [symbol for symbol in current if symbol not in requested]
            self._write_payload(ordered, payload["meta"])
        result = self.list()
        result["affected"] = len(ordered)
        return result

    def rename_group(self, from_name: str, to_name: str) -> dict[str, Any]:
        old = re.sub(r"\s+", " ", str(from_name or "")).strip()[:24]
        new = self.normalize_meta(to_name)["group"]
        if not old or old == DEFAULT_WATCH_GROUP:
            raise ServiceError("不能重命名“默认分组”")
        if new == DEFAULT_WATCH_GROUP:
            raise ServiceError("新分组名不能为空或“默认分组”；如需并入默认分组请使用删除分组")
        with self._lock:
            payload = self._read_payload()
            symbols, meta = payload["symbols"], payload["meta"]
            affected = 0
            for symbol in symbols:
                entry = meta.get(symbol)
                if entry and entry.get("group") == old:
                    meta[symbol] = {**entry, "group": new}
                    affected += 1
            if affected == 0:
                raise ServiceError(f"分组不存在或没有成员：{old}")
            self._write_payload(symbols, meta)
        result = self.list()
        result["affected"] = affected
        result["renamed"] = {"from": old, "to": new}
        return result

    def delete_group(self, name: str) -> dict[str, Any]:
        target = re.sub(r"\s+", " ", str(name or "")).strip()[:24]
        if not target or target == DEFAULT_WATCH_GROUP:
            raise ServiceError("不能删除“默认分组”")
        with self._lock:
            payload = self._read_payload()
            symbols, meta = payload["symbols"], payload["meta"]
            affected = 0
            for symbol in symbols:
                entry = meta.get(symbol)
                if entry and entry.get("group") == target:
                    demoted = self.normalize_meta(None, entry.get("note"), entry.get("tags"))
                    if self._is_default_meta(demoted):
                        meta.pop(symbol, None)
                    else:
                        meta[symbol] = demoted
                    affected += 1
            if affected == 0:
                raise ServiceError(f"分组不存在或没有成员：{target}")
            self._write_payload(symbols, meta)
        result = self.list()
        result["affected"] = affected
        result["deleted_group"] = target
        return result

    def batch(
        self, symbols: list[str], action: str, group: str | None = None
    ) -> dict[str, Any]:
        """Apply an action to several watchlist symbols in one atomic write."""
        if action not in {"remove", "set_group"}:
            raise ServiceError("action 仅支持 remove（批量移除）或 set_group（批量分组）")
        requested: list[str] = []
        for raw in symbols[:200]:
            symbol = str(raw or "").strip()
            if symbol and symbol not in requested:
                requested.append(symbol)
        if not requested:
            raise ServiceError("请先选择至少一个标的")
        with self._lock:
            payload = self._read_payload()
            current = payload["symbols"]
            meta = payload["meta"]
            targets = [symbol for symbol in requested if symbol in current]
            missing = [symbol for symbol in requested if symbol not in current]
            if not targets:
                raise ServiceError("所选标的均不在自选列表中")
            if action == "remove":
                remove_set = set(targets)
                self._write_payload(
                    [symbol for symbol in current if symbol not in remove_set],
                    {key: value for key, value in meta.items() if key not in remove_set},
                )
            else:
                new_group = self.normalize_meta(group)["group"]
                for symbol in targets:
                    existing = meta.get(symbol) or {}
                    normalized = self.normalize_meta(new_group, existing.get("note"), existing.get("tags"))
                    if self._is_default_meta(normalized):
                        meta.pop(symbol, None)
                    else:
                        meta[symbol] = normalized
                self._write_payload(current, meta)
        result = self.list()
        result["affected"] = len(targets)
        result["missing"] = missing
        result["action"] = action
        if action == "set_group":
            result["group"] = self.normalize_meta(group)["group"]
        return result


# ---------------------------------------------------------------------------
# Docs (tutorial) service
# ---------------------------------------------------------------------------


def _parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    meta: dict[str, str] = {}
    body = text
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) == 3:
            for line in parts[1].strip().splitlines():
                if ":" in line:
                    key, value = line.split(":", 1)
                    meta[key.strip()] = value.strip().strip('"').strip("'")
            body = parts[2].lstrip("\n")
    return meta, body


class DocsService:
    def __init__(self, docs_dir: Path) -> None:
        self.docs_dir = Path(docs_dir)

    def _read_doc(self, path: Path) -> dict[str, Any]:
        text = path.read_text(encoding="utf-8")
        meta, body = _parse_frontmatter(text)
        title = meta.get("title") or path.stem
        if not meta.get("title"):
            for line in body.splitlines():
                if line.startswith("# "):
                    title = line[2:].strip()
                    break
        try:
            order = int(meta.get("order", "99"))
        except ValueError:
            order = 99
        return {
            "slug": path.stem,
            "title": title,
            "summary": meta.get("summary", ""),
            "category": meta.get("category", "教程"),
            "order": order,
            "read_minutes": max(1, round(len(body) / 500)),
            "content": body,
        }

    def list(self) -> list[dict[str, Any]]:
        if not self.docs_dir.exists():
            return []
        docs: list[dict[str, Any]] = []
        for path in sorted(self.docs_dir.glob("*.md")):
            try:
                doc = self._read_doc(path)
            except Exception:  # noqa: BLE001
                continue
            doc.pop("content", None)
            docs.append(doc)
        docs.sort(key=lambda item: (item["order"], item["title"]))
        return docs

    def get(self, slug: str) -> dict[str, Any]:
        if not re.fullmatch(r"[a-zA-Z0-9_-]+", slug):
            raise NotFoundError("章节不存在")
        path = self.docs_dir / f"{slug}.md"
        if not path.exists():
            raise NotFoundError(f"章节不存在：{slug}")
        return self._read_doc(path)


# ---------------------------------------------------------------------------
# Application service container
# ---------------------------------------------------------------------------


class AppServices:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        settings.ensure_dirs()
        self.performance = RequestMetrics()
        self.events = EventLog(settings.logs_dir / "events.jsonl")
        self.registry = ProviderRegistry()
        self.registry.event_sink = self.events.record
        self.cache = KlineCache(settings.cache_dir)
        self.demo = DemoProvider()
        self.baostock = BaostockProvider()
        self.akshare = AkshareProvider()
        self.situation = SituationService(settings, self.registry)
        self.kline = KlineService(settings, self.cache, self.registry, self.demo, self.baostock, self.akshare)
        self.kline.instrument_resolver = self.situation.resolve_instrument
        self.market = MarketService(self.kline, self.demo)
        self.funds_provider = EastmoneyFundProvider()
        self.funds = FundService(settings, self.registry, self.funds_provider)
        self.etf_provider = EastmoneyEtfProvider()
        self.etfs = EtfService(
            settings, self.registry, self.etf_provider, self.situation.tencent
        )
        self.fund_research = FundResearchService(
            settings,
            self.registry,
            self.funds,
            self.etf_provider,
            self.situation.tencent,
        )
        self.lab = LabService(self.kline)
        self.research_datasets = ResearchDatasetService(settings, self.baostock)
        self.factor_lab = FactorLabService(self.research_datasets)
        self.strategy_lab = StrategyLabService(self.kline, self.research_datasets)
        self.event_study = EventStudyService(self.research_datasets)
        self.experiments = ExperimentService(
            settings, self.factor_lab, self.lab, self.strategy_lab, self.event_study
        )
        self.backtest = BacktestService(self.kline)
        self.watchlist = WatchlistService(
            settings.watchlist_path, self.kline, live_service=self.situation
        )
        self.docs = DocsService(settings.docs_dir)
        self.alerts = AlertService(settings, self.situation, self.watchlist)
        self.daily_review = DailyReviewService(
            settings, self.situation, self.watchlist, self.experiments, self.alerts
        )
        self.screener = ScreenerService(settings, self.situation, self.watchlist)
        self.journal = JournalService(settings)
        self.learning = LearningService(settings)
        self.backup = BackupService(
            settings,
            self.watchlist,
            self.alerts,
            self.screener,
            self.daily_review,
            self.journal,
            self.learning,
            self.experiments,
            self.funds,
        )
        self.ai = AiService(self)

    def diagnostics_bundle(self, limit: int = 100) -> dict[str, Any]:
        return build_bundle(self, limit)

    def diagnostics_export(self) -> dict[str, Any]:
        return export_diagnostics(self)

    def performance_snapshot(self, routes_limit: int = 50) -> dict[str, Any]:
        return build_performance_snapshot(self.performance, routes_limit)

    def instruments(self, query: str = "", instrument_type: str | None = None, limit: int = 50) -> dict[str, Any]:
        capped = max(1, min(limit, 200))
        items = self.situation.search_instruments(query, instrument_type, capped)
        return {"items": items, "total": len(items)}

    def system_status(self) -> dict[str, Any]:
        providers = self.registry.snapshot()
        return {
            "app": {"name": APP_NAME, "version": APP_VERSION},
            "runtime": {
                "python": platform.python_version(),
                "platform": platform.platform(),
                "mode": "demo" if self.settings.force_demo else "auto",
                "force_demo": self.settings.force_demo,
                "history_start": self.settings.history_start,
                "cache_ttl_hours": self.settings.cache_ttl_hours,
            },
            "providers": providers,
            "data_dir": str(self.settings.data_dir),
            "docs_dir": str(self.settings.docs_dir),
            "cache": self.cache.stats(),
            "docs_count": len(self.docs.list()),
            "trading_calendar": calendar_meta(),
            "watchlist_count": self.watchlist.count(),
            "source_policy": "历史日线按 BaoStock → AkShare 尝试（港股动态标的日线走腾讯行情）；实时快照/分时/搜索联想用腾讯行情，广度/板块/资金/异动/公告用东方财富，7×24 快讯用新浪财经；全部失败时回退本机缓存或内置演示数据，并在界面明确标注。",
            "read_only": True,
            "updated_at": iso_now(),
        }

    def check_providers(self) -> dict[str, Any]:
        for name, provider in (("baostock", self.baostock), ("akshare", self.akshare)):
            started = time.perf_counter()
            try:
                note = provider.health_check()
                latency_ms = (time.perf_counter() - started) * 1000.0
                self.registry.mark_ok(name, latency_ms, note=note)
            except Exception as exc:  # noqa: BLE001
                latency_ms = (time.perf_counter() - started) * 1000.0
                self.registry.mark_error(name, str(exc), latency_ms)
        return self.system_status()
