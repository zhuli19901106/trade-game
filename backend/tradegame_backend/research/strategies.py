"""Multi-strategy portfolio backtests (S3-003) + cost sensitivity (S3-005).

Strategies
- ``factor_top``: equal-weight top quantile of a factor on the research panel
  (reuses the leak-resistant factor engine's periods and transaction-cost /
  tradability rules).
- ``etf_momentum``: long-only momentum rotation across a fixed ETF pool
  (relative + absolute momentum), equal weight top-K, cash when no positive
  momentum. Signal at T close, execute at T+1 open, hold ``rebalance_days``.
- ``rebalance``: constant-weight ETF basket (e.g. 60% equity / 20% bonds /
  20% gold) rebalanced back to target weights; turnover comes from weight drift.

Every strategy returns period-level equity curves (not daily mark-to-market),
benchmark comparison, explicit cost model and a cost-sensitivity grid. Results
are historical sample simulations with disclosed limitations, not forecasts
or investment advice.
"""

from __future__ import annotations

import math
from datetime import date, timedelta
from typing import Any

import numpy as np
import pandas as pd

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from .factors import (
    ALLOWED_REBALANCE_DAYS,
    FACTOR_BY_ID,
    _cumulative,
    _period_metrics,
    run_factor_analysis,
    validate_params,
)

COST_GRID: list[float] = [0.0, 5.0, 10.0, 20.0, 30.0, 50.0]
STRATEGY_REBALANCE_OPTIONS: list[int] = [5, 10, 20, 60]
YEAR_OPTIONS: list[int] = [1, 2, 3, 5]
LOOKBACK_OPTIONS: list[int] = [20, 60, 120]

ETF_POOL: list[dict[str, str]] = [
    {"symbol": "sh.510300", "name": "沪深300ETF", "group": "A股宽基"},
    {"symbol": "sh.510500", "name": "中证500ETF", "group": "A股宽基"},
    {"symbol": "sz.159915", "name": "创业板ETF", "group": "A股成长"},
    {"symbol": "sh.588000", "name": "科创50ETF", "group": "A股成长"},
    {"symbol": "sh.510880", "name": "红利ETF", "group": "A股风格"},
    {"symbol": "sh.511010", "name": "国债ETF", "group": "债券"},
    {"symbol": "sh.518880", "name": "黄金ETF", "group": "商品"},
    {"symbol": "sh.513100", "name": "纳指ETF", "group": "海外"},
]
ETF_NAME_BY_SYMBOL = {item["symbol"]: item["name"] for item in ETF_POOL}

REBALANCE_PRESETS: dict[str, dict[str, Any]] = {
    "60_20_20": {
        "id": "60_20_20",
        "name": "股债金 60/20/20",
        "description": "60% 沪深300ETF + 20% 国债ETF + 20% 黄金ETF，定期再平衡回目标权重。",
        "weights": {"sh.510300": 0.6, "sh.511010": 0.2, "sh.518880": 0.2},
    },
    "50_50": {
        "id": "50_50",
        "name": "股债 50/50",
        "description": "50% 沪深300ETF + 50% 国债ETF，经典股债再平衡对照。",
        "weights": {"sh.510300": 0.5, "sh.511010": 0.5},
    },
    "global": {
        "id": "global",
        "name": "全球分散 40/20/20/20",
        "description": "40% 沪深300ETF + 20% 纳指ETF + 20% 黄金ETF + 20% 国债ETF。",
        "weights": {"sh.510300": 0.4, "sh.513100": 0.2, "sh.518880": 0.2, "sh.511010": 0.2},
    },
}

STRATEGIES: list[dict[str, str]] = [
    {
        "id": "factor_top",
        "name": "因子高分组组合",
        "tagline": "做多因子值最高组，等权持有，按调仓周期换仓；沿用因子引擎的 T+1 成交、涨跌停/停牌约束与成本模型。",
    },
    {
        "id": "etf_momentum",
        "name": "ETF 动量轮动",
        "tagline": "在所选 ETF 中按过去 N 日涨幅排序，持有最强的 K 只；动量 ≤ 0 时空仓。T 日信号、T+1 开盘成交，按换手计双边成本。",
    },
    {
        "id": "rebalance",
        "name": "股债金定期再平衡",
        "tagline": "按预设目标权重持有 ETF 组合，并定期再平衡回目标权重；换手来自权重漂移，首期单边成本、后续双边成本。",
    },
    {
        "id": "dca",
        "name": "定期定额定投",
        "tagline": "每个固定周期买入固定金额的一只 ETF（开盘价成交、计入成本）；给出投入回报率、资金加权 IRR、一次性买入对照与成本敏感性。",
    },
    {
        "id": "grid",
        "name": "规则化网格交易",
        "tagline": "以首日开盘价为基准设上下 N 格（每格步长固定），跌一格买一份、涨一格卖一份；底仓 50%+现金 50%，按日开盘价成交并以收盘价每日盯市，对照买入持有。",
    },
]
STRATEGY_BY_ID = {item["id"]: item for item in STRATEGIES}


def _drawdown(series: list[float]) -> list[float]:
    out: list[float] = []
    peak = 1.0
    for value in series:
        peak = max(peak, float(value))
        out.append(round(float(value) / peak - 1.0, 4) if peak > 0 else 0.0)
    return out


def _pad_pct(value: Any) -> str:
    if value is None:
        return "—"
    try:
        return f"{float(value) * 100:+.2f}%"
    except (TypeError, ValueError):
        return "—"


def grid_band(price: float, reference: float, step_pct: float, levels: int) -> int:
    """Grid band index for a price relative to the fixed reference price.

    Band 0 = [reference, reference*(1+step)); band m = floor((price/reference - 1)/step),
    clamped to [-levels, levels] so trades stop beyond the outermost levels.
    """
    if reference <= 0 or step_pct <= 0:
        return 0
    raw = math.floor((float(price) / reference - 1.0) / (step_pct / 100.0) + 1e-9)
    return int(max(-levels, min(levels, raw)))


def money_weighted_annualized(
    purchase_dates: list[str],
    purchase_amounts: list[float],
    final_date: str,
    final_value: float,
) -> float | None:
    """Annualised money-weighted return (XIRR-style) by bisection.

    Cash flows: negative purchase amounts on their dates, positive final value
    on ``final_date``; time in years = days / 365.25 from the first purchase.
    Returns None when the final value is non-positive or no root is bracketed.
    """
    if not purchase_dates or not purchase_amounts or final_value <= 0:
        return None
    try:
        t0 = date.fromisoformat(str(purchase_dates[0]))
        end_days = (date.fromisoformat(str(final_date)) - t0).days
        if end_days <= 0:
            return None
        flows: list[tuple[float, float]] = []
        for day, amount in zip(purchase_dates, purchase_amounts):
            years = max(0.0, (date.fromisoformat(str(day)) - t0).days / 365.25)
            flows.append((years, -float(amount)))
        flows.append((end_days / 365.25, float(final_value)))
    except (TypeError, ValueError):
        return None

    def npv(rate: float) -> float:
        base = 1.0 + rate
        total = 0.0
        for years, amount in flows:
            try:
                total += amount / (base ** years)
            except OverflowError:
                return float("inf") if amount > 0 else float("-inf")
        return total

    lo, hi = -0.999999, 10.0
    f_lo, f_hi = npv(lo), npv(hi)
    if not (math.isfinite(f_lo) and math.isfinite(f_hi)) or f_lo * f_hi > 0:
        return None
    for _ in range(200):
        mid = (lo + hi) / 2.0
        f_mid = npv(mid)
        if abs(f_mid) < 1e-10 or (hi - lo) < 1e-11:
            return float(mid)
        if f_lo * f_mid <= 0:
            hi, f_hi = mid, f_mid
        else:
            lo, f_lo = mid, f_mid
    return float((lo + hi) / 2.0)


def _cost_sensitivity(
    gross_returns: list[float],
    cost_units: list[float],
    periods_per_year: float,
    risk_free_rate: float,
    base_cost_bps: float,
    grid: list[float] | None = None,
) -> dict[str, Any]:
    costs = sorted({float(item) for item in (grid or COST_GRID)} | {float(base_cost_bps)})
    rows: list[dict[str, Any]] = []
    for cost in costs:
        rate = cost / 10000.0
        net_returns = [
            (1.0 + g) * (1.0 - units * rate) - 1.0
            for g, units in zip(gross_returns, cost_units)
        ]
        metrics = _period_metrics(net_returns, periods_per_year, risk_free_rate)
        rows.append(
            {
                "cost_bps": cost,
                "total_return": metrics["total_return"],
                "annualized_return": metrics["annualized_return"],
                "annualized_vol": metrics["annualized_vol"],
                "sharpe": metrics["sharpe"],
                "max_drawdown": metrics["max_drawdown"],
            }
        )
    return {"grid": costs, "base_cost_bps": float(base_cost_bps), "rows": rows}


def _base_cost_metrics(
    gross_returns: list[float],
    cost_units: list[float],
    periods_per_year: float,
    risk_free_rate: float,
    cost_bps: float,
) -> tuple[list[float], dict[str, Any]]:
    rate = cost_bps / 10000.0
    net = [(1.0 + g) * (1.0 - units * rate) - 1.0 for g, units in zip(gross_returns, cost_units)]
    return net, _period_metrics(net, periods_per_year, risk_free_rate)


def _cost_drag(gross_returns: list[float], net_returns: list[float]) -> float:
    gross_final = 1.0
    net_final = 1.0
    for value in gross_returns:
        gross_final *= 1.0 + value
    for value in net_returns:
        net_final *= 1.0 + value
    return round(gross_final - net_final, 4)


class StrategyLabService:
    def __init__(self, kline, datasets) -> None:
        self.kline = kline
        self.datasets = datasets

    # --------------------------------------------------------------- catalog
    def catalog(self) -> dict[str, Any]:
        demo_mode = bool(self.datasets.settings.force_demo)
        try:
            datasets_catalog = self.datasets.catalog()
        except Exception:  # noqa: BLE001
            datasets_catalog = []
        return {
            "strategies": [dict(item) for item in STRATEGIES],
            "etf_pool": [dict(item) for item in ETF_POOL],
            "rebalance_presets": [
                {
                    "id": preset["id"],
                    "name": preset["name"],
                    "description": preset["description"],
                    "weights": preset["weights"],
                }
                for preset in REBALANCE_PRESETS.values()
            ],
            "rebalance_options": list(STRATEGY_REBALANCE_OPTIONS),
            "lookback_options": list(LOOKBACK_OPTIONS),
            "year_options": list(YEAR_OPTIONS),
            "cost_grid": list(COST_GRID),
            "datasets": datasets_catalog,
            "demo_mode": demo_mode,
            "notes": [
                "策略回测均为历史样本模拟（非每日盯市，按调仓期估值），不预测未来，不构成投资建议。",
                "所有策略均为多头/现金（或债券+黄金 ETF）组合，无杠杆、无做空、无融资融券。",
                "未计冲击成本、税费细节、申赎限制与容量约束；ETF 价格用前复权收盘/开盘，含分红再投近似。",
                "单区间参数选择没有样本外保证；请结合成本敏感性与实验档案记录局限。",
                "ETF 动量轮动默认附带策略级滚动前推：同一 ETF 池上以回看 20/60/120 日 × 持有 1–3 只做参数网格，每折只用之前已实现数据选参再评估样本外，并给出全样本最佳参数对照与警告。",
                "定期定额定投（DCA）：固定周期以开盘价买入固定金额的一只 ETF，展示投入回报率、资金加权 IRR 年化、一次性买入（同总投入）对照与 0–50 bps 成本敏感性；没有可滚动选参的预测参数，不保证盈利。",
                "规则化网格：以首个交易日开盘价为基准，按固定步长设上下各 N 格；价格每下穿一格用一份现金买入、每上穿一格卖出一份底仓；每日只按开盘价执行且最多 1 格，日线收盘盯市，对照同一 ETF 买入持有；未使用日内高低点，结果偏向保守，网格并非稳赚（单边下跌会耗尽现金、单边上涨会卖光底仓）。",
            ],
        }

    # ------------------------------------------------------------------- run
    def run(
        self,
        strategy: str,
        years: int = 2,
        cost_bps: float = 10.0,
        universe: str = "hs300_sample",
        factor: str = "mom_60_5",
        rebalance_days: int = 20,
        etfs: list[str] | None = None,
        lookback: int = 60,
        hold_top: int = 2,
        benchmark: str = "sh.510300",
        preset: str = "60_20_20",
        include_validation: bool = True,
        walk_forward_folds: int = 3,
        dca_symbol: str = "sh.510300",
        grid_symbol: str = "sh.510300",
        grid_step_pct: float = 5.0,
        grid_levels: int = 8,
        base_fraction: float = 0.5,
    ) -> dict[str, Any]:
        key = (strategy or "").strip()
        if key not in STRATEGY_BY_ID:
            raise ServiceError("未知策略：" + key + "（可选：" + " / ".join(STRATEGY_BY_ID) + "）")
        if key == "dca":
            return self._run_dca(
                symbol=dca_symbol,
                interval=rebalance_days,
                cost_bps=cost_bps,
                years=years,
            )
        if key == "grid":
            return self._run_grid(
                symbol=grid_symbol,
                step_pct=grid_step_pct,
                levels=grid_levels,
                base_fraction=base_fraction,
                cost_bps=cost_bps,
                years=years,
            )
        try:
            fold_count = int(walk_forward_folds)
        except (TypeError, ValueError) as exc:
            raise ServiceError("滚动折数应为 2 到 4 的整数") from exc
        if fold_count < 2 or fold_count > 4:
            raise ServiceError("滚动折数应在 2 到 4 之间")
        if key == "factor_top":
            result = self._run_factor_top(
                universe=universe,
                factor_id=factor,
                rebalance_days=rebalance_days,
                cost_bps=cost_bps,
            )
            result["validation"] = {
                "available": False,
                "message": "因子高分组策略的参数选择（调仓周期/因子）请在「因子检验」页签使用样本外验证与滚动前推；策略级滚动前推当前支持 ETF 动量轮动。",
                "grid": {},
                "warnings": [],
                "notes": [],
            }
            return result
        if key == "etf_momentum":
            return self._run_etf_momentum(
                etfs=etfs,
                lookback=lookback,
                hold_top=hold_top,
                rebalance_days=rebalance_days,
                cost_bps=cost_bps,
                benchmark=benchmark,
                years=years,
                include_validation=include_validation,
                walk_forward_folds=fold_count,
            )
        result = self._run_rebalance(
            preset=preset,
            rebalance_days=rebalance_days,
            cost_bps=cost_bps,
            benchmark=benchmark,
            years=years,
        )
        result["validation"] = {
            "available": False,
            "message": "定期再平衡策略只有预设权重与调仓周期，策略级滚动前推当前仅支持 ETF 动量轮动（可调参数：回看窗口 × 持有只数）。",
            "grid": {},
            "warnings": [],
            "notes": [],
        }
        return result

    # ----------------------------------------------------------- factor top
    def _run_factor_top(
        self, universe: str, factor_id: str, rebalance_days: int, cost_bps: float
    ) -> dict[str, Any]:
        factor = FACTOR_BY_ID.get(factor_id)
        if factor is None:
            raise ServiceError(f"未知因子：{factor_id}（可选：{', '.join(FACTOR_BY_ID)}）")
        rebalance, group_count, cost, rf = validate_params(rebalance_days, 5, cost_bps, 0.02)
        panel, meta = self.datasets.load(universe)
        financial_rows = None
        financial_meta = None
        if factor.get("requires_financials"):
            try:
                financial_rows, financial_meta = self.datasets.load_financials(universe)
            except NotFoundError as exc:
                raise ServiceError(str(exc)) from exc
        factor_result = run_factor_analysis(
            panel,
            meta,
            factor_id,
            rebalance_days=rebalance,
            groups=group_count,
            cost_bps=cost,
            risk_free_rate=rf,
            financial_rows=financial_rows,
        )
        periods = factor_result["periods"]
        dates = factor_result["long_short"]["dates"]
        equity = factor_result["long_short"]["top_net"]
        benchmark_equity = factor_result["benchmark"]["series"]
        benchmark_label = factor_result["benchmark"]["label"]
        metrics = factor_result["long_short"]["metrics_top_net"]
        benchmark_metrics = factor_result["benchmark"]["metrics"]
        gross_annualized = factor_result["groups"]["list"][-1]["metrics"]["annualized_return"]
        periods_per_year = 252.0 / rebalance
        gross_returns = [float(p["top_return_gross"]) for p in periods]
        cost_units = [2.0 * float(p["top_turnover"]) for p in periods]
        net_returns, _ = _base_cost_metrics(gross_returns, cost_units, periods_per_year, rf, cost)
        sensitivity = _cost_sensitivity(gross_returns, cost_units, periods_per_year, rf, cost)
        dataset = factor_result["dataset"]
        caveats = [
            f"策略 = 因子 `{factor_id}`（{factor['name']}，{factor['formula']}）每期做多因子值最高的 G5 组，等权持有，按调仓期完全换仓（不考虑个股权重漂移）。",
            "T 日收盘计算因子，T+1 开盘买入；T+1 涨停/停牌/无开盘剔除；卖出遇跌停/停牌最多顺延 10 个交易日，仍不可卖用名义退出日收盘近似。",
            "交易成本按双边估算：每期成本 = 2 × 最高组换手 × 单边 cost_bps（首期满换手）；未计最低佣金、冲击成本与容量约束。",
            "基准为“股票池等权（成本前，每期再平衡）”，只用于比较因子分组是否跑赢同池平均，不是可投资指数。",
            "策略净值按调仓期估值（非每日盯市）；未自动做滚动前推，样本外验证请查看「因子检验」页签的样本外与参数台账。",
            "股票池/成分快照/涨跌停近似等数据偏差见数据集 caveats；演示或抽样池结果不代表真实市场或指数整体。",
            *((financial_meta or {}).get("caveats") or [])[:2],
            *[str(item) for item in (meta.get("caveats") or [])[:3]],
        ]
        return {
            "strategy": dict(STRATEGY_BY_ID["factor_top"]),
            "params": {
                "universe": universe,
                "factor": factor_id,
                "rebalance_days": rebalance,
                "groups": group_count,
                "cost_bps": cost,
                "risk_free_rate": rf,
            },
            "start": dates[0],
            "end": dates[-1],
            "n_periods": len(periods),
            "dates": dates,
            "equity": equity,
            "benchmark_equity": benchmark_equity,
            "benchmark_label": benchmark_label,
            "drawdown": _drawdown(equity),
            "benchmark_drawdown": _drawdown(benchmark_equity),
            "metrics": metrics,
            "benchmark_metrics": benchmark_metrics,
            "gross_annualized_return": gross_annualized,
            "average_turnover": factor_result["turnover"]["average_top"],
            "cost_drag_total": _cost_drag(gross_returns, net_returns),
            "excess_annualized": _round_diff(metrics, benchmark_metrics),
            "cost_sensitivity": sensitivity,
            "periods": [
                {
                    "rebalance_date": p["signal_date"],
                    "entry_date": p["entry_date"],
                    "exit_date": p["exit_date"],
                    "n_holdings": p["n"],
                    "rank_ic": p["rank_ic"],
                    "gross_return": p["top_return_gross"],
                    "net_return": round(net, 4),
                    "turnover": p["top_turnover"],
                    "benchmark_return": p.get("benchmark_return"),
                }
                for p, net in zip(periods, net_returns)
            ],
            "factor_info": {
                "id": factor["id"],
                "name": factor["name"],
                "formula": factor["formula"],
                "ic_mean": factor_result["ic"]["mean"],
                "ic_t": factor_result["ic"]["t_stat"],
                "turnover_average": factor_result["turnover"]["average_top"],
            },
            "data": {
                "source": dataset["source"],
                "source_label": dataset["source_label"],
                "is_demo": bool(dataset["is_demo"]),
                "price_adjust": dataset["price_adjust"],
                "data_version": dataset["dataset_id"],
                "dataset": {
                    key: dataset.get(key)
                    for key in (
                        "dataset_id",
                        "universe",
                        "universe_label",
                        "years",
                        "start",
                        "end",
                        "trade_days",
                        "actual_size",
                        "full_union_size",
                        "size_basis",
                        "snapshot_step_days",
                        "price_adjust",
                        "source",
                        "source_label",
                        "is_demo",
                        "built_at",
                    )
                },
                "caveats": meta.get("caveats") or [],
            },
            "is_demo": bool(meta.get("is_demo")),
            "generated_at": iso_now(),
            "notes": [
                "因子高分组策略把「因子检验」中的 G5 组转换为组合视角；建议结合因子检验的样本内外与 IC 显著性阅读历史净值。",
                "成本敏感性展示单边成本从 0 到 50 bps 时年化收益的变化；换手越高、调仓越频繁，对成本越敏感。",
                "本页为历史样本模拟，不预测未来，不构成投资建议。",
            ],
            "caveats": caveats,
        }

    # ----------------------------------------------------------- ETF data
    def _load_etf_bars(self, symbols: list[str], years: int) -> dict[str, Any]:
        end = date.today()
        start = end - timedelta(days=int(years * 365) + 20)
        opens: dict[str, dict[str, float]] = {}
        closes: dict[str, dict[str, float]] = {}
        payloads: dict[str, dict[str, Any]] = {}
        for symbol in symbols:
            payload = self.kline.get_kline(
                symbol,
                range_key="1y",
                adjust="qfq",
                period="daily",
                start=start.isoformat(),
                end=end.isoformat(),
            )
            bars = payload.get("bars") or []
            if not bars:
                raise ServiceError(f"{payload.get('name', symbol)} 在所选年限内没有行情数据")
            opens[symbol] = {str(bar["date"]): float(bar["open"]) for bar in bars}
            closes[symbol] = {str(bar["date"]): float(bar["close"]) for bar in bars}
            payloads[symbol] = payload
        common: set[str] | None = None
        for symbol in symbols:
            dates_set = set(opens[symbol]) & set(closes[symbol])
            common = dates_set if common is None else common & dates_set
        dates = sorted(common or set())
        if len(dates) < 40:
            raise ServiceError("所选 ETF 与基准的共同交易日不足（少于 40 天），请减少标的或拉长年限")
        open_df = pd.DataFrame(
            {symbol: [opens[symbol].get(day, np.nan) for day in dates] for symbol in symbols},
            index=dates,
        ).astype(float)
        close_df = pd.DataFrame(
            {symbol: [closes[symbol].get(day, np.nan) for day in dates] for symbol in symbols},
            index=dates,
        ).astype(float)
        open_df = open_df.dropna(how="any")
        close_df = close_df.reindex(open_df.index).ffill()
        if len(open_df) < 40:
            raise ServiceError("所选 ETF 与基准的有效共同交易日不足，请调整 ETF 池或年限")
        return {
            "dates": [str(item) for item in open_df.index],
            "open": open_df,
            "close": close_df,
            "payloads": payloads,
            "start": start.isoformat(),
            "end": end.isoformat(),
        }

    @staticmethod
    def _etf_sources(payloads: dict[str, dict[str, Any]]) -> dict[str, Any]:
        sources = {symbol: payload.get("source") for symbol, payload in payloads.items()}
        labels = {
            symbol: payload.get("source_label") or payload.get("source")
            for symbol, payload in payloads.items()
        }
        is_demo = any(bool(payload.get("is_demo")) for payload in payloads.values())
        unique_labels = list(dict.fromkeys(str(value) for value in labels.values() if value))
        return {
            "sources": sources,
            "source_labels": labels,
            "source_label": " / ".join(unique_labels) if unique_labels else "历史行情",
            "is_demo": is_demo,
        }

    # -------------------------------------------------------- ETF momentum
    def _run_etf_momentum(
        self,
        etfs: list[str] | None,
        lookback: int,
        hold_top: int,
        rebalance_days: int,
        cost_bps: float,
        benchmark: str,
        years: int,
        include_validation: bool = True,
        walk_forward_folds: int = 3,
        min_start_idx: int | None = None,
    ) -> dict[str, Any]:
        pool = [str(item) for item in (etfs or []) if str(item)]
        cleaned: list[str] = []
        for symbol in pool:
            if symbol not in ETF_NAME_BY_SYMBOL:
                raise ServiceError(f"ETF 池不含该标的：{symbol}")
            if symbol not in cleaned:
                cleaned.append(symbol)
        if len(cleaned) < 2:
            raise ServiceError("ETF 动量轮动至少需要选择 2 只 ETF")
        if len(cleaned) > len(ETF_POOL):
            raise ServiceError("ETF 数量超出预设池")
        bench = (benchmark or "sh.510300").strip()
        if bench not in ETF_NAME_BY_SYMBOL:
            raise ServiceError(f"基准需为 ETF 池中的标的：{bench}")
        try:
            look = int(lookback)
        except (TypeError, ValueError) as exc:
            raise ServiceError("动量回看窗口应为整数交易日") from exc
        if look < 10 or look > 250:
            raise ServiceError("动量回看窗口应在 10 到 250 个交易日之间")
        try:
            top_n = int(hold_top)
        except (TypeError, ValueError) as exc:
            raise ServiceError("持有只数应为整数") from exc
        if top_n < 1 or top_n > min(5, len(cleaned)):
            raise ServiceError(f"持有只数应在 1 到 {min(5, len(cleaned))} 之间")
        rebalance, _, cost, rf = validate_params(rebalance_days, 5, cost_bps, 0.0)
        try:
            year_count = int(years)
        except (TypeError, ValueError) as exc:
            raise ServiceError("年限应为 1 到 5 的整数") from exc
        if year_count < 1 or year_count > 5:
            raise ServiceError("年限应在 1 到 5 年之间")

        symbols = list(dict.fromkeys(cleaned + [bench]))
        market = self._load_etf_bars(symbols, year_count)
        dates: list[str] = market["dates"]
        open_df: pd.DataFrame = market["open"]
        close_df: pd.DataFrame = market["close"]
        n_dates = len(dates)
        start_idx = max(look, int(min_start_idx or 0))
        if n_dates <= start_idx + rebalance:
            raise ServiceError("数据长度不足以完成至少 2 期动量轮动，请缩短回看窗口/调仓周期或拉长年限")
        signal_indices = list(range(start_idx, n_dates - 1, rebalance))
        if len(signal_indices) < 2:
            raise ServiceError("有效调仓期数不足（少于 2 期），请缩短回看窗口/调仓周期或拉长年限")

        entries: list[int] = []
        exits: list[int] = []
        gross_returns: list[float] = []
        cost_units: list[float] = []
        turnovers: list[float] = []
        log: list[dict[str, Any]] = []
        previous_holdings: set[str] | None = None
        for signal_idx in signal_indices:
            entry_idx = signal_idx + 1
            exit_idx = min(entry_idx + rebalance, n_dates - 1)
            if exit_idx <= entry_idx:
                continue
            signal_date, entry_date, exit_date = dates[signal_idx], dates[entry_idx], dates[exit_idx]
            scores: list[tuple[str, float]] = []
            for symbol in cleaned:
                past = float(close_df[symbol].iat[signal_idx - look])
                now = float(close_df[symbol].iat[signal_idx])
                if past > 0 and now > 0:
                    scores.append((symbol, now / past - 1.0))
            positive = sorted([item for item in scores if item[1] > 0], key=lambda kv: kv[1], reverse=True)
            chosen = positive[:top_n]
            holdings = {symbol for symbol, _ in chosen}
            if holdings:
                returns = []
                for symbol in holdings:
                    entry_price = float(open_df[symbol].iat[entry_idx])
                    exit_price = float(open_df[symbol].iat[exit_idx])
                    if entry_price > 0 and exit_price > 0:
                        returns.append(exit_price / entry_price - 1.0)
                gross = float(np.mean(returns)) if returns else 0.0
            else:
                gross = 0.0
            if previous_holdings is None:
                turnover = 1.0 if holdings else 0.0
            elif not previous_holdings and not holdings:
                turnover = 0.0
            elif not previous_holdings or not holdings:
                turnover = 1.0
            else:
                overlap_weight = len(previous_holdings & holdings) / max(
                    len(previous_holdings), len(holdings)
                )
                turnover = 1.0 - overlap_weight
            units = 2.0 * turnover
            previous_holdings = holdings
            rate = cost / 10000.0
            net = (1.0 + gross) * (1.0 - units * rate) - 1.0
            entries.append(entry_idx)
            exits.append(exit_idx)
            gross_returns.append(gross)
            cost_units.append(units)
            turnovers.append(turnover)
            log.append(
                {
                    "rebalance_date": signal_date,
                    "entry_date": entry_date,
                    "exit_date": exit_date,
                    "n_holdings": len(chosen),
                    "holdings": [
                        {
                            "symbol": symbol,
                            "name": ETF_NAME_BY_SYMBOL.get(symbol, symbol),
                            "score": round(score, 4),
                        }
                        for symbol, score in chosen
                    ],
                    "cash": not chosen,
                    "gross_return": round(gross, 4),
                    "net_return": round(net, 4),
                    "turnover": round(turnover, 4),
                }
            )
        if len(gross_returns) < 2:
            raise ServiceError("有效调仓期数不足（少于 2 期），请调整参数")

        periods_per_year = 252.0 / rebalance
        equity_dates = [dates[entries[0]]] + [dates[exit_idx] for exit_idx in exits]
        net_returns, metrics = _base_cost_metrics(
            gross_returns, cost_units, periods_per_year, rf, cost
        )
        equity = _cumulative(net_returns)
        # Benchmark: buy & hold the benchmark ETF, valued on the same rebalance dates.
        bench_open = open_df[bench].to_numpy(dtype=float)
        bench_returns: list[float] = []
        previous_ref = entries[0]
        for exit_idx in exits:
            bench_returns.append(float(bench_open[exit_idx] / bench_open[previous_ref] - 1.0))
            previous_ref = exit_idx
        benchmark_metrics = _period_metrics(bench_returns, periods_per_year, rf)
        benchmark_equity = _cumulative(bench_returns)
        for idx, bench_return in enumerate(bench_returns):
            if idx < len(log):
                log[idx]["benchmark_return"] = round(float(bench_return), 4)
        sensitivity = _cost_sensitivity(gross_returns, cost_units, periods_per_year, rf, cost)
        source_info = self._etf_sources(market["payloads"])
        gross_annualized = _period_metrics(gross_returns, periods_per_year, rf)["annualized_return"]
        bench_label = f"{ETF_NAME_BY_SYMBOL.get(bench, bench)} 买入持有（同调仓日估值）"
        caveats = [
            "信号：T 日收盘计算过去 N 日涨幅（close_T / close_{T−lookback} − 1），只保留涨幅 > 0 的 ETF，按涨幅降序等权持有前 K 只；若无正动量则空仓（现金收益按 0）。",
            "成交：T+1 开盘价买入，持有 rebalance_days 个交易日后开盘卖出；换手 = 1 − 新旧持仓重合权重，成本 = 2 × 换手 × 单边 cost_bps（首期建仓保守按双边计）。",
            "未单独建模 ETF 涨跌停/停牌/申赎限制与冲击成本；ETF 使用前复权开收盘价（含分红再投近似）。",
            f"基准为 {ETF_NAME_BY_SYMBOL.get(bench, bench)} 买入持有（同调仓日开盘估值）；组合按调仓期估值，不是每日盯市。",
            "单区间历史模拟本身不能消除参数选择偏差；ETF 动量轮动的参数选择偏差与样本外表现见「策略级滚动前推」（若启用）；轮动策略换手较高，请重点看成本敏感性表；本结果仅用于学习，不构成投资建议。",
        ]
        result = {
            "strategy": dict(STRATEGY_BY_ID["etf_momentum"]),
            "params": {
                "etfs": cleaned,
                "lookback": look,
                "hold_top": top_n,
                "rebalance_days": rebalance,
                "cost_bps": cost,
                "years": year_count,
                "benchmark": bench,
                "risk_free_rate": rf,
            },
            "start": equity_dates[0],
            "end": equity_dates[-1],
            "n_periods": len(gross_returns),
            "dates": equity_dates,
            "equity": equity,
            "benchmark_equity": benchmark_equity,
            "benchmark_label": bench_label,
            "drawdown": _drawdown(equity),
            "benchmark_drawdown": _drawdown(benchmark_equity),
            "metrics": metrics,
            "benchmark_metrics": benchmark_metrics,
            "gross_annualized_return": gross_annualized,
            "average_turnover": round(float(np.mean(turnovers)), 4) if turnovers else 0.0,
            "cost_drag_total": _cost_drag(gross_returns, net_returns),
            "excess_annualized": _round_diff(metrics, benchmark_metrics),
            "cost_sensitivity": sensitivity,
            "periods": log,
            "data": {
                "source": "baostock/akshare" if not source_info["is_demo"] else "demo",
                "source_label": source_info["source_label"],
                "is_demo": source_info["is_demo"],
                "price_adjust": "qfq",
                "data_version": f"etf:{','.join(cleaned)}|{year_count}y|{equity_dates[0]}~{equity_dates[-1]}|qfq",
                "sources": source_info["sources"],
                "source_labels": source_info["source_labels"],
                "caveats": [],
            },
            "is_demo": source_info["is_demo"],
            "generated_at": iso_now(),
            "notes": [
                "ETF 动量轮动同时使用相对动量（池内排序）与绝对动量（涨幅 > 0 才持有）；空仓期收益按 0 处理。",
                "换手取决于排名变化；成本敏感性表展示不同单边成本下的年化与最大回撤差异。",
            ],
            "caveats": caveats,
            "validation": None,
        }
        if include_validation and min_start_idx is None:
            result["validation"] = self._etf_momentum_walk_forward(
                cleaned,
                rebalance_days=rebalance,
                cost_bps=cost,
                benchmark=bench,
                years=year_count,
                folds=int(walk_forward_folds),
            )
        return result

    # ----------------------------------------- strategy walk-forward (S3-008)
    def _etf_momentum_walk_forward(
        self,
        etfs: list[str],
        *,
        rebalance_days: int,
        cost_bps: float,
        benchmark: str,
        years: int,
        folds: int = 3,
    ) -> dict[str, Any]:
        """Walk-forward parameter selection for ETF momentum (no lookahead).

        Grid = lookback ∈ LOOKBACK_OPTIONS × hold_top ∈ {1,2,3} (≤ pool size).
        Every grid run shares the same start index (= max lookback) and period
        dates. Expanding-window training (all realised periods before the fold)
        selects the parameter by net annualised return; the chosen parameter is
        then evaluated on that fold's periods out-of-sample and chained across
        folds. Also reports the full-sample best parameter for contrast.
        """
        looks = list(LOOKBACK_OPTIONS)
        holds = sorted({k for k in (1, 2, 3) if k <= min(5, len(etfs))})
        combos = [(look, hold) for look in looks for hold in holds]
        common_start = max(looks)
        try:
            fold_count = int(folds)
        except (TypeError, ValueError):
            fold_count = 3
        fold_count = max(2, min(4, fold_count))
        runs: list[dict[str, Any]] = []
        skipped_combos: list[dict[str, Any]] = []
        for look, hold in combos:
            try:
                res = self._run_etf_momentum(
                    etfs=etfs,
                    lookback=look,
                    hold_top=hold,
                    rebalance_days=rebalance_days,
                    cost_bps=cost_bps,
                    benchmark=benchmark,
                    years=years,
                    include_validation=False,
                    min_start_idx=common_start,
                )
            except ServiceError as exc:
                skipped_combos.append(
                    {"lookback": look, "hold_top": hold, "reason": str(exc)[:100]}
                )
                continue
            runs.append({"lookback": look, "hold_top": hold, "result": res})
        grid_meta = {
            "lookbacks": looks,
            "hold_top": holds,
            "total_combos": len(combos),
            "tested_combos": len(runs),
            "rebalance_days": int(rebalance_days),
        }

        def unavailable(message: str) -> dict[str, Any]:
            return {
                "available": False,
                "message": message,
                "grid": grid_meta,
                "folds": fold_count,
                "skipped_combos": skipped_combos,
                "warnings": [],
                "notes": [],
            }

        if len(runs) < 2:
            return unavailable("可运行参数组合不足 2 组（数据长度不足），无法做滚动前推参数选择。")

        reference = runs[0]["result"]
        n_periods = int(reference["n_periods"])
        periods_per_year = 252.0 / int(rebalance_days)
        if n_periods < 6 or n_periods < fold_count + 3:
            return unavailable(
                f"有效调仓期数不足（当前 {n_periods} 期，至少需要 {max(6, fold_count + 3)} 期）："
                "请增加年限、缩短调仓周期或缩短最大回看窗口"
            )
        initial = max(3, n_periods // (fold_count + 1))
        if initial >= n_periods - fold_count:
            initial = max(3, n_periods - fold_count)
        if initial >= n_periods - 1:
            return unavailable("有效调仓期数不足以划分初始训练段与样本外折。")
        remaining = list(range(initial, n_periods))
        if len(remaining) < fold_count:
            return unavailable("有效调仓期数不足以划分滚动折。")
        chunks = [list(map(int, part)) for part in np.array_split(np.array(remaining), fold_count)]

        grid_results: list[dict[str, Any]] = []
        best_full: tuple[float, dict[str, Any]] | None = None
        for item in runs:
            metrics = item["result"]["metrics"]
            row = {
                "lookback": item["lookback"],
                "hold_top": item["hold_top"],
                "periods": item["result"]["n_periods"],
                "annualized_return": metrics["annualized_return"],
                "total_return": metrics["total_return"],
                "annualized_vol": metrics["annualized_vol"],
                "sharpe": metrics["sharpe"],
                "max_drawdown": metrics["max_drawdown"],
                "average_turnover": item["result"]["average_turnover"],
                "is_full_sample_best": False,
            }
            grid_results.append(row)
            score = metrics.get("annualized_return")
            if score is not None and (best_full is None or float(score) > best_full[0] + 1e-12):
                best_full = (float(score), {**item, "row": row})
        if best_full is not None:
            best_full[1]["row"]["is_full_sample_best"] = True

        fold_details: list[dict[str, Any]] = []
        oos_net: list[float] = []
        oos_gross: list[float] = []
        oos_bench: list[float] = []
        oos_exit_dates: list[str] = []
        oos_first_entry: str | None = None
        chosen_pairs: list[tuple[int, int]] = []
        for fold_idx, chunk in enumerate(chunks, start=1):
            train_n = int(chunk[0])
            best: tuple[tuple[float, int, int], dict[str, Any], float, dict[str, Any]] | None = None
            for item in runs:
                periods = item["result"]["periods"]
                if len(periods) <= train_n:
                    continue
                train_net = [float(periods[i]["net_return"]) for i in range(train_n)]
                train_metrics = _period_metrics(train_net, periods_per_year, 0.0)
                score = train_metrics.get("annualized_return")
                if score is None:
                    continue
                key = (float(score), -item["lookback"], -item["hold_top"])
                if best is None or key > best[0]:
                    best = (key, item, float(score), train_metrics)
            if best is None:
                fold_details.append(
                    {
                        "fold": fold_idx,
                        "test_start": reference["periods"][chunk[0]]["entry_date"],
                        "test_end": reference["periods"][chunk[-1]]["exit_date"],
                        "train_periods": train_n,
                        "periods": len(chunk),
                        "chosen_lookback": None,
                        "chosen_hold_top": None,
                        "train_annualized_return": None,
                        "train_score": None,
                        "oos_metrics": None,
                        "oos_benchmark_metrics": None,
                        "note": "训练期没有可用参数（有效调仓期不足），该折跳过。",
                    }
                )
                continue
            _, chosen, train_score, train_metrics = best
            periods = chosen["result"]["periods"]
            fold_net = [float(periods[i]["net_return"]) for i in chunk]
            fold_gross = [float(periods[i]["gross_return"]) for i in chunk]
            fold_bench = [float(periods[i].get("benchmark_return") or 0.0) for i in chunk]
            fold_metrics = _period_metrics(fold_net, periods_per_year, 0.0)
            fold_bench_metrics = _period_metrics(fold_bench, periods_per_year, 0.0)
            fold_details.append(
                {
                    "fold": fold_idx,
                    "test_start": periods[chunk[0]]["entry_date"],
                    "test_end": periods[chunk[-1]]["exit_date"],
                    "train_periods": train_n,
                    "periods": len(chunk),
                    "chosen_lookback": chosen["lookback"],
                    "chosen_hold_top": chosen["hold_top"],
                    "train_annualized_return": train_metrics["annualized_return"],
                    "train_score": round(train_score, 4),
                    "oos_metrics": fold_metrics,
                    "oos_benchmark_metrics": fold_bench_metrics,
                    "note": "",
                }
            )
            if oos_first_entry is None:
                oos_first_entry = periods[chunk[0]]["entry_date"]
            oos_net.extend(fold_net)
            oos_gross.extend(fold_gross)
            oos_bench.extend(fold_bench)
            oos_exit_dates.extend(periods[i]["exit_date"] for i in chunk)
            chosen_pairs.append((chosen["lookback"], chosen["hold_top"]))

        if not oos_net:
            return unavailable("各折均没有可用的样本外调仓期。")

        oos_metrics = _period_metrics(oos_net, periods_per_year, 0.0)
        oos_bench_metrics = _period_metrics(oos_bench, periods_per_year, 0.0)
        oos_gross_metrics = _period_metrics(oos_gross, periods_per_year, 0.0)
        oos_summary = {
            "periods": len(oos_net),
            "total_return": oos_metrics["total_return"],
            "annualized_return": oos_metrics["annualized_return"],
            "annualized_vol": oos_metrics["annualized_vol"],
            "sharpe": oos_metrics["sharpe"],
            "max_drawdown": oos_metrics["max_drawdown"],
            "win_rate": oos_metrics["win_rate"],
            "gross_annualized_return": oos_gross_metrics["annualized_return"],
            "cost_drag_total": _cost_drag(oos_gross, oos_net),
            "benchmark_annualized_return": oos_bench_metrics["annualized_return"],
            "benchmark_total_return": oos_bench_metrics["total_return"],
            "benchmark_max_drawdown": oos_bench_metrics["max_drawdown"],
            "benchmark_sharpe": oos_bench_metrics["sharpe"],
            "excess_annualized": _round_diff(oos_metrics, oos_bench_metrics),
        }
        equity = _cumulative(oos_net)
        bench_equity = _cumulative(oos_bench)
        equity_dates = [oos_first_entry or oos_exit_dates[0]] + oos_exit_dates

        all_oos_indices = [i for chunk in chunks for i in chunk]
        full_best_oos: dict[str, Any] | None = None
        if best_full is not None:
            best_item = best_full[1]
            periods = best_item["result"]["periods"]
            best_oos_net = [float(periods[i]["net_return"]) for i in all_oos_indices if i < len(periods)]
            if best_oos_net:
                best_oos_metrics = _period_metrics(best_oos_net, periods_per_year, 0.0)
                full_best_oos = {
                    "lookback": best_item["lookback"],
                    "hold_top": best_item["hold_top"],
                    "full_annualized_return": best_item["result"]["metrics"]["annualized_return"],
                    "full_sharpe": best_item["result"]["metrics"]["sharpe"],
                    "oos_annualized_return": best_oos_metrics["annualized_return"],
                    "oos_total_return": best_oos_metrics["total_return"],
                    "oos_sharpe": best_oos_metrics["sharpe"],
                    "oos_periods": len(best_oos_net),
                }

        warnings: list[str] = [
            f"参数台账：在同一 ETF 池与区间上共尝试 {len(combos)} 组参数（回看 {'/'.join(map(str, looks))} 日 × 持有 {'/'.join(map(str, holds))} 只），每折仅用该折开始前已实现的调仓期选参；共评估 {len(runs) * fold_count} 次（{len(runs)} 组 × {fold_count} 折）。"
        ]
        distinct = sorted(set(chosen_pairs))
        if len(distinct) > 1:
            parts = "、".join(
                f"第{f['fold']}折 回看{f['chosen_lookback']}/持有{f['chosen_hold_top']}"
                for f in fold_details
                if f.get("chosen_lookback") is not None
            )
            warnings.append(
                f"各折选出的参数并不相同（{parts}）：最优参数随区间漂移，不宜把单次全样本最优当稳定规律。"
            )
        oos_ann = oos_summary.get("annualized_return")
        bench_ann = oos_summary.get("benchmark_annualized_return")
        if oos_ann is not None and oos_ann <= 0:
            warnings.append("滚动样本外年化 ≤ 0：这一参数选择流程在样本外没有取得正收益。")
        if (
            oos_ann is not None
            and bench_ann is not None
            and oos_ann < bench_ann
        ):
            warnings.append(
                f"滚动样本外年化低于基准买入持有（{oos_ann * 100:.2f}% vs {bench_ann * 100:.2f}%），未体现轮动优势。"
            )
        if len(oos_net) < 8:
            warnings.append(
                f"滚动样本外调仓期数较少（{len(oos_net)} 期），年化、夏普与最大回撤的统计意义有限。"
            )
        if full_best_oos is not None:
            warnings.append(
                f"全样本最佳参数（回看 {full_best_oos['lookback']} 日 / 持有 {full_best_oos['hold_top']} 只）全样本年化 "
                f"{_pad_pct(full_best_oos.get('full_annualized_return'))}，但在同一批样本外调仓期上只有 "
                f"{_pad_pct(full_best_oos.get('oos_annualized_return'))}（vs 滚动前推 {_pad_pct(oos_ann)}）："
                "使用全样本选择参数后再评估样本外表现，存在前视与选择偏差。"
            )
        warnings.append(
            "滚动前推仍不能消除样本期短、ETF 池选择偏差、折数少与风格切换风险；历史模拟不构成投资建议。"
        )
        notes = [
            "每折训练窗口为从样本起点到该折开始前的扩展窗口（所有已实现调仓期）；选择标准为训练期成本后年化收益，并列时偏好更短回看窗口与更少持有只数。",
            "样本外把各折选中参数在下一段时间的收益按顺序复利串联；基准为同一批调仓日的基准 ETF 买入持有收益。",
            "所有参数组合从同一较晚起点（最大回看窗口）开始，保证各组合的调仓日期对齐、选参与评估可比。",
            "全样本最佳参数 = 在整个区间上成本后年化最高的组合；其样本外表现用于对照滚动前推，提醒回看偏差。",
            "训练期与折内年化由调仓期收益按每年 252/rebalance_days 期折算，期数很少时会被明显放大（例如 3–5 期折），应结合期数、最大回撤与基准一起读。",
        ]
        return {
            "available": True,
            "method": "walk_forward_param_selection",
            "grid": grid_meta,
            "folds": fold_count,
            "initial_train_periods": initial,
            "total_attempts": len(runs) * fold_count,
            "selection_metric": "训练期（扩展窗口）成本后年化收益",
            "oos_summary": oos_summary,
            "full_sample_best": full_best_oos,
            "grid_results": grid_results,
            "fold_details": fold_details,
            "equity_dates": equity_dates,
            "equity": equity,
            "benchmark_equity": bench_equity,
            "drawdown": _drawdown(equity),
            "benchmark_drawdown": _drawdown(bench_equity),
            "skipped_combos": skipped_combos,
            "warnings": warnings,
            "notes": notes,
        }

    # ----------------------------------------------------------------- GRID
    def _run_grid(
        self,
        symbol: str,
        step_pct: float,
        levels: int,
        base_fraction: float,
        cost_bps: float,
        years: int,
    ) -> dict[str, Any]:
        """Fixed long-only grid around the first open, executed at daily opens only."""
        target = (symbol or "sh.510300").strip()
        if target not in ETF_NAME_BY_SYMBOL:
            raise ServiceError(f"网格标的需在 ETF 池中：{target}")
        try:
            step = float(step_pct)
        except (TypeError, ValueError) as exc:
            raise ServiceError("网格步长应为 2 到 20 的百分数") from exc
        if not math.isfinite(step) or step < 2.0 or step > 20.0:
            raise ServiceError("网格步长应在 2% 到 20% 之间")
        try:
            level_count = int(levels)
        except (TypeError, ValueError) as exc:
            raise ServiceError("网格格数应为 3 到 15 的整数") from exc
        if level_count < 3 or level_count > 15:
            raise ServiceError("网格格数应在 3 到 15 之间")
        try:
            base = float(base_fraction)
        except (TypeError, ValueError) as exc:
            raise ServiceError("底仓比例应在 0.2 到 0.8 之间") from exc
        if not math.isfinite(base) or base < 0.2 or base > 0.8:
            raise ServiceError("底仓比例应在 0.2 到 0.8 之间")
        _, _, cost, rf = validate_params(20, 5, cost_bps, 0.0)
        try:
            year_count = int(years)
        except (TypeError, ValueError) as exc:
            raise ServiceError("年限应为 1 到 5 的整数") from exc
        if year_count < 1 or year_count > 5:
            raise ServiceError("年限应在 1 到 5 年之间")
        market = self._load_etf_bars([target], year_count)
        dates: list[str] = list(market["dates"])
        open_series = market["open"][target].to_numpy(dtype=float)
        close_series = market["close"][target].to_numpy(dtype=float)
        valid = (
            np.isfinite(open_series)
            & np.isfinite(close_series)
            & (open_series > 0)
            & (close_series > 0)
        )
        if int(valid.sum()) < 60:
            raise ServiceError("网格标的有效交易日不足（少于 60 天），请延长年限或更换标的")
        first_idx = int(np.argmax(valid))
        last_idx = len(dates) - 1
        close_for_value = close_series.astype(float).copy()
        for i in range(first_idx + 1, last_idx + 1):
            if not np.isfinite(close_for_value[i]) or close_for_value[i] <= 0:
                close_for_value[i] = close_for_value[i - 1]
        reference = float(open_series[first_idx])
        upper_bound = reference * (1.0 + step / 100.0 * level_count)
        lower_bound = reference * (1.0 - step / 100.0 * level_count)
        span_years = max(
            (
                date.fromisoformat(dates[last_idx]) - date.fromisoformat(dates[first_idx])
            ).days
            / 365.25,
            1e-9,
        )
        run_dates = dates[first_idx : last_idx + 1]

        def simulate(cost_value: float) -> dict[str, Any]:
            rate = cost_value / 10000.0
            base_units = base * (1.0 - rate) / reference
            buy_lot_cash = (1.0 - base) / level_count
            sell_lot_units = base_units / level_count
            units = base_units
            cash = 1.0 - base
            fees = base * rate
            traded_notional = base
            pos_band = 0
            trades: list[dict[str, Any]] = []
            equity_values: list[float] = []
            out_high = 0
            out_low = 0
            for j, idx in enumerate(range(first_idx, last_idx + 1)):
                if j > 0:
                    raw_open = float(open_series[idx]) if np.isfinite(open_series[idx]) else np.nan
                    price_open = raw_open if raw_open > 0 else float(close_for_value[idx])
                    target_band = grid_band(price_open, reference, step, level_count)
                    if target_band > pos_band:
                        if units >= sell_lot_units * 0.999 and pos_band < level_count:
                            qty = sell_lot_units
                            notional = qty * price_open
                            fee = notional * rate
                            cash += notional - fee
                            units -= qty
                            fees += fee
                            traded_notional += notional
                            trades.append(
                                {
                                    "date": dates[idx],
                                    "side": "sell",
                                    "price": round(price_open, 4),
                                    "units": round(qty, 6),
                                    "notional": round(notional, 4),
                                    "fee": round(fee, 6),
                                    "units_after": round(units, 6),
                                    "cash_after": round(cash, 4),
                                    "band_before": pos_band,
                                    "band_after": pos_band + 1,
                                }
                            )
                            pos_band += 1
                        else:
                            pos_band = target_band
                    elif target_band < pos_band:
                        if cash >= buy_lot_cash * 0.999 and pos_band > -level_count:
                            fee = buy_lot_cash * rate
                            bought = (buy_lot_cash - fee) / price_open
                            units += bought
                            cash -= buy_lot_cash
                            fees += fee
                            traded_notional += buy_lot_cash
                            trades.append(
                                {
                                    "date": dates[idx],
                                    "side": "buy",
                                    "price": round(price_open, 4),
                                    "units": round(bought, 6),
                                    "notional": round(buy_lot_cash, 4),
                                    "fee": round(fee, 6),
                                    "units_after": round(units, 6),
                                    "cash_after": round(cash, 4),
                                    "band_before": pos_band,
                                    "band_after": pos_band - 1,
                                }
                            )
                            pos_band -= 1
                        else:
                            pos_band = target_band
                    close_now = float(close_for_value[idx])
                    if close_now > upper_bound:
                        out_high += 1
                    elif close_now < lower_bound:
                        out_low += 1
                equity_values.append(units * float(close_for_value[idx]) + cash)

            def daily_metrics(values: list[float]) -> tuple[list[float], dict[str, Any]]:
                daily: list[float] = []
                prev = 1.0
                for value in values:
                    daily.append(value / prev - 1.0 if prev > 0 else 0.0)
                    prev = value
                return daily, _period_metrics(daily, 252.0, rf)

            daily_returns, metrics = daily_metrics(equity_values)
            bench_units = (1.0 - rate) / reference
            bench_values = [
                bench_units * float(close_for_value[idx]) for idx in range(first_idx, last_idx + 1)
            ]
            bench_daily, bench_metrics = daily_metrics(bench_values)
            return {
                "units": units,
                "cash": cash,
                "fees": fees,
                "traded_notional": traded_notional,
                "trades": trades,
                "equity_values": equity_values,
                "metrics": metrics,
                "bench_values": bench_values,
                "bench_metrics": bench_metrics,
                "daily_returns": daily_returns,
                "bench_daily": bench_daily,
                "out_high": out_high,
                "out_low": out_low,
            }

        base_sim = simulate(cost)
        zero_sim = simulate(0.0)
        costs = sorted({float(item) for item in COST_GRID} | {float(cost)})
        cost_rows: list[dict[str, Any]] = []
        for cost_value in costs:
            sim = simulate(cost_value)
            m = sim["metrics"]
            cost_rows.append(
                {
                    "cost_bps": cost_value,
                    "total_return": m["total_return"],
                    "annualized_return": m["annualized_return"],
                    "annualized_vol": m["annualized_vol"],
                    "sharpe": m["sharpe"],
                    "max_drawdown": m["max_drawdown"],
                    "win_rate": m["win_rate"],
                    "trade_count": len(sim["trades"]),
                    "final_value": round(1.0 + (m["total_return"] or 0.0), 4),
                }
            )
        equity = base_sim["equity_values"]
        bench_equity = base_sim["bench_values"]
        metrics = base_sim["metrics"]
        bench_metrics = base_sim["bench_metrics"]
        zero_metrics = zero_sim["metrics"]
        buys = sum(1 for item in base_sim["trades"] if item["side"] == "buy")
        sells = len(base_sim["trades"]) - buys
        final_close = float(close_for_value[last_idx])
        final_position_value = base_sim["units"] * final_close
        position_pct = final_position_value / max(final_position_value + base_sim["cash"], 1e-12)
        out_high = base_sim["out_high"]
        out_low = base_sim["out_low"]
        source_info = self._etf_sources(market["payloads"])
        name = ETF_NAME_BY_SYMBOL.get(target, target)
        caveats = [
            f"网格规则：以首个有效交易日开盘价 {reference:.4f} 为基准，按步长 {step:g}% 设上下各 {level_count} 格（上界约 {upper_bound:.4f}、下界约 {max(lower_bound, 0.0):.4f}）；初始资金 {base * 100:.0f}% 在首日开盘买入底仓、{(1.0 - base) * 100:.0f}% 留现金；价格每下穿一格用一份现金（初始现金 / {level_count}）在当日开盘买入，每上穿一格卖出底仓的 1/{level_count}（每份份额 = 底仓份额 / {level_count}）。",
            "成交假设：只用日线开盘价，每天最多执行 1 格；若开盘跳空跨越多格，只在后续交易日逐格补执行（成交价取补执行当日开盘价）；未使用日内高低点，因此真实网格的成交频率与结果可能不同（本模拟通常偏保守）。",
            f"成本：每次买卖（含初始底仓）按成交额 × 单边 {cost} bps 计费，成本敏感性网格 0–50 bps 重算；未计最低佣金、申赎费、税费、冲击成本与 ETF 跟踪误差。",
            f"边界与路径依赖：价格高于上界或低于下界后不再开新格（本区间收盘价高于上界 {out_high} 天、低于下界 {out_low} 天）；单边下跌会把现金用完、单边上涨会把底仓卖光，之后策略退化为持有剩余资产或现金，因此网格不是稳赚策略。",
            "基准为同一 ETF 首次建仓日开盘买入持有（成本后、每日收盘盯市）；网格与买入持有的资金使用与路径依赖不同，历史单区间结果不构成投资建议。",
        ]
        notes = [
            "看网格先看三件事：与买入持有的净值差、最大回撤，以及不同成本下的年化变化；频繁成交会让成本快速累积。",
            "网格更适合震荡市；在单边趋势市中往往跑输买入持有或承担更大机会成本。固定网格不会自动适应趋势，也不是低风险产品。",
            "网格的步长/格数/底仓都是人为规则参数，没有可滚动选参的“预测参数”，因此不做滚动前推；事后更换参数得到的“最佳结果”多来自路径拟合。",
        ]
        grid_summary = {
            "symbol": target,
            "name": name,
            "reference_price": round(reference, 4),
            "step_pct": step,
            "levels": level_count,
            "base_fraction": base,
            "upper_bound": round(upper_bound, 4),
            "lower_bound": round(max(lower_bound, 0.0), 4),
            "trade_count": len(base_sim["trades"]),
            "buy_count": buys,
            "sell_count": sells,
            "final_units": round(base_sim["units"], 6),
            "final_cash": round(base_sim["cash"], 4),
            "final_position_pct": round(float(position_pct), 4),
            "total_traded_notional": round(base_sim["traded_notional"], 4),
            "total_fees": round(base_sim["fees"], 4),
            "out_of_range_high_days": out_high,
            "out_of_range_low_days": out_low,
            "span_years": round(span_years, 3),
        }
        return {
            "strategy": dict(STRATEGY_BY_ID["grid"]),
            "params": {
                "grid_symbol": target,
                "grid_symbol_name": name,
                "grid_step_pct": step,
                "grid_levels": level_count,
                "base_fraction": base,
                "grid_interval": 20,
                "cost_bps": cost,
                "years": year_count,
                "risk_free_rate": rf,
            },
            "start": run_dates[0],
            "end": run_dates[-1],
            "n_periods": len(base_sim["trades"]),
            "dates": run_dates,
            "equity": [round(float(v), 6) for v in equity],
            "benchmark_equity": [round(float(v), 6) for v in bench_equity],
            "benchmark_label": f"{name} 买入持有（首次建仓日开盘，成本后；每日收盘盯市）",
            "drawdown": _drawdown(equity),
            "benchmark_drawdown": _drawdown(bench_equity),
            "metrics": metrics,
            "benchmark_metrics": bench_metrics,
            "gross_annualized_return": zero_metrics["annualized_return"],
            "average_turnover": round(base_sim["traded_notional"] / span_years, 4),
            "cost_drag_total": round(
                (zero_metrics.get("total_return") or 0.0) - (metrics.get("total_return") or 0.0),
                4,
            ),
            "excess_annualized": _round_diff(metrics, bench_metrics),
            "cost_sensitivity": {"grid": costs, "base_cost_bps": float(cost), "rows": cost_rows},
            "periods": base_sim["trades"],
            "grid": grid_summary,
            "grid_trades": base_sim["trades"],
            "data": {
                "source": "baostock/akshare" if not source_info["is_demo"] else "demo",
                "source_label": source_info["source_label"],
                "is_demo": source_info["is_demo"],
                "price_adjust": "qfq",
                "data_version": f"grid:{target}|step{step:g}|levels{level_count}|base{int(base * 100)}|{run_dates[0]}~{run_dates[-1]}|qfq",
                "sources": source_info["sources"],
                "source_labels": source_info["source_labels"],
                "caveats": [],
            },
            "is_demo": source_info["is_demo"],
            "generated_at": iso_now(),
            "notes": notes,
            "caveats": caveats,
            "validation": {
                "available": False,
                "message": "网格策略的步长/格数/底仓比例是人为规则参数，不做滚动选参；请结合买入持有对照、最大回撤与 0–50 bps 成本敏感性来读，网格不是稳赚策略。",
                "grid": {},
                "warnings": [],
                "notes": [],
            },
        }

    # ------------------------------------------------------------------ DCA
    def _run_dca(
        self,
        symbol: str,
        interval: int,
        cost_bps: float,
        years: int,
    ) -> dict[str, Any]:
        """Fixed-amount periodic investment (DCA) in one ETF, shares bought at open."""
        target = (symbol or "sh.510300").strip()
        if target not in ETF_NAME_BY_SYMBOL:
            raise ServiceError(f"定投标的需在 ETF 池中：{target}")
        rebalance, _, cost, rf = validate_params(interval, 5, cost_bps, 0.0)
        try:
            year_count = int(years)
        except (TypeError, ValueError) as exc:
            raise ServiceError("年限应为 1 到 5 的整数") from exc
        if year_count < 1 or year_count > 5:
            raise ServiceError("年限应在 1 到 5 年之间")
        market = self._load_etf_bars([target], year_count)
        dates: list[str] = list(market["dates"])
        open_series = market["open"][target].to_numpy(dtype=float)
        close_series = market["close"][target].to_numpy(dtype=float)
        valid = (
            np.isfinite(open_series)
            & np.isfinite(close_series)
            & (open_series > 0)
            & (close_series > 0)
        )
        if int(valid.sum()) < 40:
            raise ServiceError("定投标的有效交易日不足（少于 40 天），请延长年限或更换标的")
        first_idx = int(np.argmax(valid))
        n_dates = len(dates)
        end_idx = n_dates - 1
        end_date = dates[end_idx]
        final_close = float(close_series[end_idx])
        schedule = [
            idx
            for idx in range(first_idx, n_dates, rebalance)
            if valid[idx] and idx < end_idx
        ]
        if len(schedule) < 2:
            raise ServiceError("定投买入期数不足（少于 2 期），请拉长年限或缩短定投间隔")

        def simulate(cost_value: float) -> dict[str, Any]:
            rate = cost_value / 10000.0
            units = 0.0
            invested = 0.0
            cost_total = 0.0
            purchases: list[dict[str, Any]] = []
            buy_dates: list[str] = []
            amounts: list[float] = []
            for idx in schedule:
                amount = 1.0
                price = float(open_series[idx])
                fee = amount * rate
                bought = (amount - fee) / price
                units += bought
                invested += amount
                cost_total += fee
                buy_dates.append(dates[idx])
                amounts.append(amount)
                purchases.append(
                    {
                        "rebalance_date": dates[idx],
                        "entry_date": dates[idx],
                        "exit_date": end_date,
                        "price": round(price, 4),
                        "amount": round(amount, 4),
                        "fee": round(fee, 6),
                        "units": round(bought, 6),
                        "cumulative_units": round(units, 6),
                        "cumulative_invested": round(invested, 4),
                        "asset_return_to_end": round(final_close / price - 1.0, 4),
                    }
                )
            final_value = units * final_close
            profit = final_value - invested
            roi = profit / invested if invested > 0 else None
            irr = money_weighted_annualized(buy_dates, amounts, end_date, final_value)
            first_open = float(open_series[schedule[0]])
            lump_units = invested * (1.0 - rate) / first_open
            lump_final = lump_units * final_close
            span_years = max(
                (date.fromisoformat(end_date) - date.fromisoformat(buy_dates[0])).days / 365.25,
                1e-9,
            )
            lump_roi = lump_final / invested - 1.0 if invested > 0 else None
            lump_annualized = (
                (lump_final / invested) ** (1.0 / span_years) - 1.0
                if lump_final > 0 and invested > 0
                else None
            )
            return {
                "purchases": purchases,
                "units": units,
                "invested": invested,
                "cost_total": cost_total,
                "final_value": final_value,
                "profit": profit,
                "return_on_invested": roi,
                "irr_annualized": irr,
                "lump_final": lump_final,
                "lump_roi": lump_roi,
                "lump_annualized": lump_annualized,
                "span_years": span_years,
            }

        base = simulate(cost)
        zero_sim = simulate(0.0)
        costs = sorted({float(item) for item in COST_GRID} | {float(cost)})
        cost_rows: list[dict[str, Any]] = []
        for cost_value in costs:
            sim = simulate(cost_value)
            roi = round(sim["return_on_invested"], 4) if sim["return_on_invested"] is not None else None
            irr = round(sim["irr_annualized"], 4) if sim["irr_annualized"] is not None else None
            cost_rows.append(
                {
                    "cost_bps": cost_value,
                    "final_value": round(sim["final_value"], 4),
                    "profit": round(sim["profit"], 4),
                    "return_on_invested": roi,
                    "irr_annualized": irr,
                    "cost_total": round(sim["cost_total"], 4),
                    "lump_sum_annualized": (
                        round(sim["lump_annualized"], 4)
                        if sim["lump_annualized"] is not None
                        else None
                    ),
                    "total_return": roi,
                    "annualized_return": irr,
                    "annualized_vol": None,
                    "sharpe": None,
                    "max_drawdown": None,
                }
            )

        span_close = close_series[first_idx : end_idx + 1]
        span_close = span_close[np.isfinite(span_close)]
        underlying_dd: float | None = None
        if len(span_close) > 0:
            peaks = np.maximum.accumulate(span_close)
            underlying_dd = float(np.min(span_close / peaks - 1.0))
        first_open = float(open_series[schedule[0]])
        span_years = base["span_years"]
        asset_total_return = final_close / first_open - 1.0
        asset_annualized = (
            (1.0 + asset_total_return) ** (1.0 / span_years) - 1.0 if span_years > 0 else None
        )

        points: list[dict[str, Any]] = []
        units_running = 0.0
        invested_running = 0.0
        schedule_pos = 0
        base_rate = cost / 10000.0
        for idx in range(schedule[0], end_idx + 1):
            if schedule_pos < len(schedule) and idx == schedule[schedule_pos]:
                price = float(open_series[idx])
                units_running += (1.0 - base_rate) / price
                invested_running += 1.0
                schedule_pos += 1
            price_close = float(close_series[idx]) if np.isfinite(close_series[idx]) else final_close
            points.append(
                {
                    "date": dates[idx],
                    "market_value": round(units_running * price_close, 4),
                    "invested": round(invested_running, 4),
                    "profit": round(units_running * price_close - invested_running, 4),
                }
            )

        def _round(value: float | None, digits: int = 4) -> float | None:
            return round(float(value), digits) if value is not None else None

        dca_metrics = {
            "invested": _round(base["invested"]),
            "buy_count": len(schedule),
            "final_value": _round(base["final_value"]),
            "profit": _round(base["profit"]),
            "return_on_invested": _round(base["return_on_invested"]),
            "irr_annualized": _round(base["irr_annualized"]),
            "cost_total": _round(base["cost_total"]),
            "zero_cost_final_value": _round(zero_sim["final_value"]),
            "zero_cost_irr_annualized": _round(zero_sim["irr_annualized"]),
            "span_years": _round(base["span_years"], 3),
            "underlying_total_return": _round(asset_total_return),
            "underlying_annualized_return": _round(asset_annualized),
            "underlying_max_drawdown": _round(underlying_dd),
            "lump_sum_final_value": _round(base["lump_final"]),
            "lump_sum_profit": _round(base["lump_final"] - base["invested"]),
            "lump_sum_return_on_invested": _round(base["lump_roi"]),
            "lump_sum_annualized": _round(base["lump_annualized"]),
        }
        metrics = {
            "periods": len(schedule),
            "total_return": dca_metrics["return_on_invested"],
            "annualized_return": dca_metrics["irr_annualized"],
            "annualized_vol": None,
            "sharpe": None,
            "max_drawdown": dca_metrics["underlying_max_drawdown"],
            "win_rate": None,
        }
        benchmark_metrics = {
            "periods": len(schedule),
            "total_return": dca_metrics["lump_sum_return_on_invested"],
            "annualized_return": dca_metrics["lump_sum_annualized"],
            "annualized_vol": None,
            "sharpe": None,
            "max_drawdown": dca_metrics["underlying_max_drawdown"],
            "win_rate": None,
        }
        source_info = self._etf_sources(market["payloads"])
        name = ETF_NAME_BY_SYMBOL.get(target, target)
        freq_label = {5: "每周", 10: "每两周", 20: "每月", 60: "每季"}.get(
            rebalance, f"每 {rebalance} 个交易日"
        )
        caveats = [
            f"定投规则：每个定投日（{freq_label}，每 {rebalance} 个交易日；首次为区间首个有效交易日）以当日开盘价买入固定金额 1 单位（可等比放大到任意金额）；金额扣除单边成本后全部买入，期间不卖出，最后一期按最后收盘价估值。",
            f"成本：每次买入按单边 {cost} bps 计费（成本敏感性网格 0–50 bps 重算）；未计最低佣金（如每笔最低 5 元，小额定投的实际费率可能远高于 bps）、申赎费、税费与冲击成本。",
            "收益口径：投入回报率 =（期末市值 − 累计投入）÷ 累计投入（简单收益，非年化）；IRR 年化为按每笔投入日期与期末市值求解的资金加权年化收益率（XIRR 口径，期数少时会被放大）；一次性买入对照 = 在首次定投日开盘一次性投入同样总金额并持有到期末，年化按区间自然日折算（成本后）。",
            "定投与一次性买入的资金在场时间不同：定投平均在场资金更少，二者差异不能简单解读为“定投更好/更差”；持续追加本金会掩盖账户市值回撤，请同时看底层 ETF 的区间最大回撤。",
            "未做策略级滚动前推（定投没有可滚动选参的预测参数）；标的与频率的选择仍可能存在事后挑选偏差；定投不保证盈利，也不构成投资建议。",
        ]
        notes = [
            "定投是现金流纪律（分批投入），不是提高收益的公式：先看成本敏感性（0→50 bps 的 IRR 与期末市值变化）和一次性买入对照，再看自己是否承受得了底层 ETF 的回撤。",
            "不同频率（5/10/20/60 个交易日）之间没有“最优”：频率越高投入越分散、交易次数越多、成本累计越高。",
            "本页为历史样本模拟（ETF 前复权开/收盘价，含分红再投近似），不预测未来。",
        ]
        return {
            "strategy": dict(STRATEGY_BY_ID["dca"]),
            "params": {
                "dca_symbol": target,
                "dca_symbol_name": name,
                "rebalance_days": rebalance,
                "cost_bps": cost,
                "years": year_count,
                "risk_free_rate": rf,
            },
            "start": dates[schedule[0]],
            "end": end_date,
            "n_periods": len(schedule),
            "dates": [point["date"] for point in points],
            "equity": [point["market_value"] for point in points],
            "benchmark_equity": [point["invested"] for point in points],
            "benchmark_label": f"累计投入本金（定投 {len(schedule)} 期，每期 1 单位）",
            "drawdown": _drawdown([point["market_value"] for point in points]),
            "benchmark_drawdown": _drawdown([point["invested"] for point in points]),
            "metrics": metrics,
            "benchmark_metrics": benchmark_metrics,
            "gross_annualized_return": dca_metrics["zero_cost_irr_annualized"],
            "average_turnover": 1.0,
            "cost_drag_total": round(zero_sim["final_value"] - base["final_value"], 4),
            "excess_annualized": (
                round(
                    metrics["annualized_return"] - benchmark_metrics["annualized_return"], 4
                )
                if metrics["annualized_return"] is not None
                and benchmark_metrics["annualized_return"] is not None
                else None
            ),
            "cost_sensitivity": {"grid": costs, "base_cost_bps": float(cost), "rows": cost_rows},
            "periods": base["purchases"],
            "dca_points": points,
            "dca": dca_metrics,
            "data": {
                "source": "baostock/akshare" if not source_info["is_demo"] else "demo",
                "source_label": source_info["source_label"],
                "is_demo": source_info["is_demo"],
                "price_adjust": "qfq",
                "data_version": f"dca:{target}|{rebalance}d|{year_count}y|{dates[schedule[0]]}~{end_date}|qfq",
                "sources": source_info["sources"],
                "source_labels": source_info["source_labels"],
                "caveats": [],
            },
            "is_demo": source_info["is_demo"],
            "generated_at": iso_now(),
            "notes": notes,
            "caveats": caveats,
            "validation": {
                "available": False,
                "message": "定投策略只有标的与定投频率，没有可滚动选参的预测参数；请结合成本敏感性与一次性买入对照来读，不要只看单区间投入回报率。",
                "grid": {},
                "warnings": [],
                "notes": [],
            },
        }

    # ---------------------------------------------------------- rebalance
    def _run_rebalance(
        self,
        preset: str,
        rebalance_days: int,
        cost_bps: float,
        benchmark: str,
        years: int,
    ) -> dict[str, Any]:
        preset_key = (preset or "60_20_20").strip()
        if preset_key not in REBALANCE_PRESETS:
            raise ServiceError("未知再平衡预设：" + preset_key)
        preset_info = REBALANCE_PRESETS[preset_key]
        weights: dict[str, float] = {
            symbol: float(weight) for symbol, weight in preset_info["weights"].items()
        }
        if abs(sum(weights.values()) - 1.0) > 1e-6:
            raise ServiceError("再平衡预设权重之和应为 1")
        bench = (benchmark or "sh.510300").strip()
        if bench not in ETF_NAME_BY_SYMBOL:
            raise ServiceError(f"基准需为 ETF 池中的标的：{bench}")
        rebalance, _, cost, rf = validate_params(rebalance_days, 5, cost_bps, 0.0)
        try:
            year_count = int(years)
        except (TypeError, ValueError) as exc:
            raise ServiceError("年限应为 1 到 5 的整数") from exc
        if year_count < 1 or year_count > 5:
            raise ServiceError("年限应在 1 到 5 年之间")
        symbols = list(dict.fromkeys(list(weights.keys()) + [bench]))
        market = self._load_etf_bars(symbols, year_count)
        dates: list[str] = market["dates"]
        open_df: pd.DataFrame = market["open"]
        n_dates = len(dates)
        if n_dates < rebalance * 2:
            raise ServiceError("数据长度不足以完成至少 2 次再平衡，请缩短调仓周期或拉长年限")
        boundaries = list(range(0, n_dates, rebalance))
        if boundaries[-1] != n_dates - 1:
            boundaries.append(n_dates - 1)
        entries = boundaries[:-1]
        exits = boundaries[1:]
        if len(entries) < 2:
            raise ServiceError("有效再平衡期数不足（少于 2 期），请缩短调仓周期或拉长年限")

        gross_returns: list[float] = []
        cost_units: list[float] = []
        turnovers: list[float] = []
        log: list[dict[str, Any]] = []
        rate = cost / 10000.0
        target_weights = np.array([weights[symbol] for symbol in weights], dtype=float)
        asset_symbols = list(weights.keys())
        asset_open = open_df[asset_symbols].to_numpy(dtype=float)
        for order, (entry_idx, exit_idx) in enumerate(zip(entries, exits)):
            if exit_idx <= entry_idx:
                continue
            asset_returns = asset_open[exit_idx] / asset_open[entry_idx] - 1.0
            gross = float(np.dot(target_weights, asset_returns))
            if order == 0:
                turnover = 1.0
                units = 1.0  # initial build from cash: buy side only
            else:
                end_weights = target_weights * (1.0 + asset_returns) / (1.0 + gross)
                turnover = float(0.5 * np.abs(target_weights - end_weights).sum())
                units = 2.0 * turnover
            net = (1.0 + gross) * (1.0 - units * rate) - 1.0
            gross_returns.append(gross)
            cost_units.append(units)
            turnovers.append(turnover)
            log.append(
                {
                    "rebalance_date": dates[entry_idx],
                    "entry_date": dates[entry_idx],
                    "exit_date": dates[exit_idx],
                    "turnover": round(turnover, 4),
                    "gross_return": round(gross, 4),
                    "net_return": round(net, 4),
                    "weights": {
                        symbol: round(weight, 4) for symbol, weight in weights.items()
                    },
                    "asset_returns": {
                        symbol: round(float(value), 4)
                        for symbol, value in zip(asset_symbols, asset_returns)
                    },
                }
            )
        if len(gross_returns) < 2:
            raise ServiceError("有效再平衡期数不足（少于 2 期），请调整参数")
        periods_per_year = 252.0 / rebalance
        equity_dates = [dates[entries[0]]] + [dates[exit_idx] for exit_idx in exits]
        net_returns, metrics = _base_cost_metrics(
            gross_returns, cost_units, periods_per_year, rf, cost
        )
        equity = _cumulative(net_returns)
        bench_open = open_df[bench].to_numpy(dtype=float)
        bench_returns: list[float] = []
        previous_ref = entries[0]
        for exit_idx in exits:
            bench_returns.append(float(bench_open[exit_idx] / bench_open[previous_ref] - 1.0))
            previous_ref = exit_idx
        benchmark_metrics = _period_metrics(bench_returns, periods_per_year, rf)
        benchmark_equity = _cumulative(bench_returns)
        sensitivity = _cost_sensitivity(gross_returns, cost_units, periods_per_year, rf, cost)
        source_info = self._etf_sources(market["payloads"])
        gross_annualized = _period_metrics(gross_returns, periods_per_year, rf)["annualized_return"]
        caveats = [
            f"组合按预设权重持有：{', '.join(f'{ETF_NAME_BY_SYMBOL.get(sym, sym)} {weight * 100:.0f}%' for sym, weight in weights.items())}。",
            "再平衡：在调仓日开盘按目标权重再平衡；每期组合收益按目标权重加权各 ETF 开盘到开盘收益（期间不做日度再平衡）。",
            "换手来自权重漂移：先按本期各资产收益推算期末权重，再计算回到目标权重所需单边换手；首期从现金建仓按单边成本（1×换手×cost_bps），此后按双边（2×换手×cost_bps）。",
            "未建模 ETF 申赎限制/停牌/涨跌停与冲击成本；使用前复权开收盘价（含分红再投近似），组合按调仓期估值而非每日盯市。",
            f"基准为 {ETF_NAME_BY_SYMBOL.get(bench, bench)} 买入持有（同调仓日期开盘估值）；再平衡可以降低波动与回撤，但不保证提高收益。",
            "单区间历史模拟，不构成投资建议；成本敏感性表可帮助判断结果对交易成本是否敏感。",
        ]
        return {
            "strategy": dict(STRATEGY_BY_ID["rebalance"]),
            "params": {
                "preset": preset_key,
                "preset_name": preset_info["name"],
                "weights": weights,
                "rebalance_days": rebalance,
                "cost_bps": cost,
                "years": year_count,
                "benchmark": bench,
                "risk_free_rate": rf,
            },
            "start": equity_dates[0],
            "end": equity_dates[-1],
            "n_periods": len(gross_returns),
            "dates": equity_dates,
            "equity": equity,
            "benchmark_equity": benchmark_equity,
            "benchmark_label": f"{ETF_NAME_BY_SYMBOL.get(bench, bench)} 买入持有（同调仓日估值）",
            "drawdown": _drawdown(equity),
            "benchmark_drawdown": _drawdown(benchmark_equity),
            "metrics": metrics,
            "benchmark_metrics": benchmark_metrics,
            "gross_annualized_return": gross_annualized,
            "average_turnover": round(float(np.mean(turnovers[1:])), 4) if len(turnovers) > 1 else round(turnovers[0], 4),
            "cost_drag_total": _cost_drag(gross_returns, net_returns),
            "excess_annualized": _round_diff(metrics, benchmark_metrics),
            "cost_sensitivity": sensitivity,
            "periods": log,
            "preset_info": {
                "id": preset_key,
                "name": preset_info["name"],
                "description": preset_info["description"],
                "weights": weights,
            },
            "data": {
                "source": "baostock/akshare" if not source_info["is_demo"] else "demo",
                "source_label": source_info["source_label"],
                "is_demo": source_info["is_demo"],
                "price_adjust": "qfq",
                "data_version": f"rebalance:{preset_key}|{year_count}y|{equity_dates[0]}~{equity_dates[-1]}|qfq",
                "sources": source_info["sources"],
                "source_labels": source_info["source_labels"],
                "caveats": [],
            },
            "is_demo": source_info["is_demo"],
            "generated_at": iso_now(),
            "notes": [
                "再平衡通过定期卖出涨幅较大的资产、买入跌幅较大的资产来维持目标风险，代价是换手成本，并可能在单边趋势市中落后于买入持有。",
                "对比例子：与 100% 沪深300ETF 基准比较年化、波动与最大回撤，而不仅看谁收益高。",
            ],
            "caveats": caveats,
        }


def _round_diff(metrics: dict[str, Any], benchmark_metrics: dict[str, Any]) -> float | None:
    a = metrics.get("annualized_return")
    b = benchmark_metrics.get("annualized_return")
    if a is None or b is None:
        return None
    return round(float(a) - float(b), 4)
