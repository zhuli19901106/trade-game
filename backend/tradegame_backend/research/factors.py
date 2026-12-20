"""Cross-sectional factor testing engine (S3-002 MVP).

Design goals: transparent, leak-resistant, honest about limitations.

Timeline for each rebalance period:
- signal date T: factor value uses only data up to and including T close;
- entry: T+1 open (stocks suspended or approx. limit-up at T+1 are excluded);
- exit: open of the day ``rebalance_days`` trading days after entry (fallback:
  first sellable open within 10 trading days, else close at nominal exit);
- membership: most recent historical index-constituent snapshot on/before T.

Outputs are sample statistics (RankIC, quantile groups, long-short gross/net
of a simple cost model), not forecasts and not investment advice.
"""

from __future__ import annotations

import bisect
import math
from typing import Any

import numpy as np
import pandas as pd

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now

ALLOWED_REBALANCE_DAYS = (5, 10, 20, 60)

FACTOR_DEFS: list[dict[str, Any]] = [
    {
        "id": "mom_60_5",
        "name": "动量（60日，剔除最近5日）",
        "category": "量价",
        "lookback": 65,
        "formula": "close(t−5) / close(t−65) − 1（后复权收盘）",
        "summary": "过去约 3 个月（剔除最近 5 日）涨幅越高的股票，下期是否倾向继续跑赢？剔除最近 5 日是为避开短期反转。",
        "caveats": [
            "A 股动量并不稳定，常与反转、风格切换交替出现；未做行业/市值中性化。",
        ],
        "data_needed": "后复权收盘价",
    },
    {
        "id": "rev_20",
        "name": "20日反转",
        "category": "量价",
        "lookback": 20,
        "formula": "−(close(t) / close(t−20) − 1)",
        "summary": "过去 20 个交易日跌幅越大的股票，下期是否倾向反弹？（因子值已取反，值越大表示过去跌得越多）",
        "caveats": [
            "反转可能来自流动性冲击、错杀或短期情绪；样本期不同结论可能完全相反。",
        ],
        "data_needed": "后复权收盘价",
    },
    {
        "id": "rev_5",
        "name": "5日反转（周度）",
        "category": "量价",
        "lookback": 5,
        "formula": "−(close(t) / close(t−5) − 1)",
        "summary": "过去一周跌幅越大的股票，下期是否倾向反弹？（因子值已取反）",
        "caveats": [
            "周期很短、换手高，对交易成本非常敏感；与 20 日反转高度相关。",
        ],
        "data_needed": "后复权收盘价",
    },
    {
        "id": "vol_20",
        "name": "低波动（20日）",
        "category": "量价",
        "lookback": 20,
        "formula": "−std(日收益率, 20日)",
        "summary": "过去 20 个交易日波动越低的股票，下期是否风险调整后表现更好？（因子值已取反，值越大表示波动越低）",
        "caveats": [
            "低波因子在 A 股有时表现为“低波溢价”，有时由小盘/防御风格主导；需看分组与分年度稳健性。",
        ],
        "data_needed": "后复权收盘价",
    },
    {
        "id": "turn_20",
        "name": "低换手（20日）",
        "category": "量价",
        "lookback": 20,
        "formula": "−mean(换手率, 20日)",
        "summary": "过去 20 日平均换手率越低的股票，下期是否倾向跑赢？（因子值已取反）",
        "caveats": [
            "换手率受流通盘、指数成分调整与市场情绪影响；停牌日按缺失处理。",
        ],
        "data_needed": "日换手率（BaoStock turn）",
    },
    {
        "id": "amt_20",
        "name": "低成交额（20日）",
        "category": "量价",
        "lookback": 20,
        "formula": "−ln(mean(成交额, 20日))",
        "summary": "过去 20 日平均成交额越低的股票，下期是否倾向跑赢？（因子值已取反，对应流动性/关注度溢价假说）",
        "caveats": [
            "低成交额常与小市值、壳价值、流动性折价混杂；未控制市值暴露，不能直接解读为流动性因果。",
        ],
        "data_needed": "日成交额",
    },
    {
        "id": "ep_ttm",
        "name": "盈利收益率 EP（TTM）",
        "category": "价值（PIT 财务）",
        "lookback": 1,
        "requires_financials": True,
        "formula": "epsTTM ÷ close(T)（epsTTM 来自公告日 ≤ T 的最近一期报告）",
        "summary": "市盈率的倒数：盈利收益率越高（估值相对盈利越便宜），下期是否倾向跑赢？",
        "caveats": [
            "EP 为负表示亏损，会排在最“便宜”的一端还是另一端取决于符号；未做行业中性化，银行/周期等行业估值天然不同。",
            "epsTTM 来自源方 TTM 计算，只按公告日做 PIT 对齐，不处理事后追溯重述。",
        ],
        "data_needed": "PIT 财务 epsTTM（BaoStock profit_data）+ 信号日后复权收盘价",
    },
    {
        "id": "bp",
        "name": "账面市值比 BP（PIT 近似）",
        "category": "价值（PIT 财务）",
        "lookback": 1,
        "requires_financials": True,
        "formula": "BPS_est ÷ close(T)，BPS_est = netProfit ÷ roeAvg ÷ totalShare（同一报告期）",
        "summary": "净资产相对市值越高（越“便宜”），下期是否倾向跑赢？BPS 由同期净利润与 ROE 推导，并非直接披露的每股净资产。",
        "caveats": [
            "BPS 为推导值（netProfit / roeAvg / totalShare），受报告期累计口径与 roeAvg 计算方式影响；netProfit≤0 或 roeAvg≤0 时置空。",
            "重资产/金融行业账面价值与市值的含义不同；未做行业中性化。",
        ],
        "data_needed": "PIT 财务 netProfit、roeAvg、totalShare（BaoStock profit_data）+ 信号日收盘价",
    },
    {
        "id": "roe_annual",
        "name": "年度 ROE（质量）",
        "category": "质量（PIT 财务）",
        "lookback": 1,
        "requires_financials": True,
        "formula": "最近一期已公告年报（stat_date 以 12-31 结尾）的 roeAvg",
        "summary": "最近年报 ROE 越高的公司，下期是否倾向跑赢？仅使用已公告年报，信息滞后最多约 11 个月。",
        "caveats": [
            "只看年报 ROE，无法反映最新季度变化；高 ROE 可能来自高杠杆或周期高点，需结合 BP/负债与行业看。",
            "若某公司年报缺失或 roeAvg 为空，该期因子值缺失并被剔除。",
        ],
        "data_needed": "PIT 财务 roeAvg（仅年报，BaoStock profit_data）",
    },
    {
        "id": "np_yoy",
        "name": "归母净利同比增速（PIT）",
        "category": "质量/成长（PIT 财务）",
        "lookback": 1,
        "requires_financials": True,
        "formula": "最近一期已公告报告的 YOYNI（净利润同比增速）",
        "summary": "最近一期报告净利润同比增速越高，下期是否倾向跑赢？",
        "caveats": [
            "YOYNI 为报告期累计同比，存在基数效应与周期波动；亏损/微利公司的同比增速可能极端。",
            "只按公告日做 PIT 对齐，不处理业绩预告/快报；未做行业中性化。",
        ],
        "data_needed": "PIT 财务 YOYNI（BaoStock growth_data）",
    },
]

for _definition in FACTOR_DEFS:
    _definition.setdefault("requires_financials", False)

FACTOR_BY_ID: dict[str, dict[str, Any]] = {item["id"]: item for item in FACTOR_DEFS}


def public_factor_defs() -> list[dict[str, Any]]:
    return [dict(item) for item in FACTOR_DEFS]


def validate_params(
    rebalance_days: int, groups: int, cost_bps: float, risk_free_rate: float
) -> tuple[int, int, float, float]:
    try:
        rebalance = int(rebalance_days)
    except (TypeError, ValueError) as exc:
        raise ServiceError("调仓周期应为整数交易日") from exc
    if rebalance not in ALLOWED_REBALANCE_DAYS:
        raise ServiceError("调仓周期仅支持 5 / 10 / 20 / 60 个交易日")
    try:
        group_count = int(groups)
    except (TypeError, ValueError) as exc:
        raise ServiceError("分组数应为整数") from exc
    if group_count < 3 or group_count > 10:
        raise ServiceError("分组数应在 3 到 10 之间")
    cost = float(cost_bps)
    if not (0.0 <= cost <= 200.0):
        raise ServiceError("单边成本应在 0 到 200 bps 之间")
    rf = float(risk_free_rate)
    if not (0.0 <= rf <= 0.2):
        raise ServiceError("无风险利率应在 0 到 0.2 之间")
    return rebalance, group_count, cost, rf


def prepare_matrices(panel: pd.DataFrame) -> dict[str, Any]:
    work = panel.copy()
    work["date"] = work["date"].astype(str)
    work["symbol"] = work["symbol"].astype(str)
    work = work.sort_values(["date", "symbol"]).drop_duplicates(["date", "symbol"], keep="last")
    dates = sorted(work["date"].unique())
    symbols = sorted(work["symbol"].unique())

    def pivot(column: str) -> pd.DataFrame:
        return (
            work.pivot(index="date", columns="symbol", values=column)
            .reindex(index=dates, columns=symbols)
        )

    close = pivot("close").astype(float).ffill()
    open_raw = pivot("open").astype(float)
    high = pivot("high").astype(float)
    low = pivot("low").astype(float)
    pct = pivot("pct_chg").astype(float).fillna(0.0)
    status = pivot("trade_status").fillna(0).astype(float)
    volume = pivot("volume").fillna(0).astype(float)
    tradable = (status == 1) & (volume > 0) & open_raw.notna()
    limit_up = pivot("limit_up").fillna(0).astype(bool)
    limit_down = pivot("limit_down").fillna(0).astype(bool)
    turn = pivot("turn").astype(float)
    amount = pivot("amount").astype(float)
    ret1 = close.pct_change()
    return {
        "dates": dates,
        "symbols": symbols,
        "close": close,
        "open_raw": open_raw,
        "high": high,
        "low": low,
        "pct": pct,
        "tradable": tradable,
        "limit_up": limit_up,
        "limit_down": limit_down,
        "turn": turn,
        "amount": amount,
        "ret1": ret1,
    }


NEUTRALIZE_DIMS = ("size", "industry")
NEUTRALIZE_LABELS = {"size": "市值", "industry": "行业"}
NEUTRALIZE_MIN_STOCKS = 10


def normalize_neutralize_dims(neutralize: list[str] | None) -> list[str]:
    dims: list[str] = []
    for raw in neutralize or []:
        key = str(raw or "").strip().lower()
        if not key:
            continue
        if key not in NEUTRALIZE_DIMS:
            raise ServiceError(f"未知中性化维度：{raw}（可选：size、industry）")
        if key not in dims:
            dims.append(key)
    return [dim for dim in NEUTRALIZE_DIMS if dim in dims]


def build_size_exposure(matrices: dict[str, Any]) -> pd.DataFrame:
    """Trailing 20-day mean of log(float market cap proxy), computed from ≤T data."""
    amount = matrices["amount"].astype(float)
    turn = matrices["turn"].astype(float)
    valid_turn = turn.where(turn > 0)
    mcap = amount * 100.0 / valid_turn
    mcap = mcap.where(mcap > 0).ffill()
    log_mcap = np.log(mcap.where(mcap > 0))
    return log_mcap.rolling(20, min_periods=1).mean()


def neutralize_factor_frame(
    frame: pd.DataFrame,
    dims: list[str],
    *,
    size_exposure: pd.DataFrame | None = None,
    industry_labels: dict[str, str] | None = None,
) -> pd.DataFrame:
    """Cross-sectional OLS residualization on size and/or industry exposures.

    Each date: rank→z normalize the factor among usable stocks, regress on
    intercept + standardized log-size + industry dummies (categories with <2
    stocks merged into 其他; largest group as baseline), take the residual and
    re-standardize. Dates with too few usable stocks become NaN. No lookahead:
    size uses trailing data; industry is a static snapshot (documented caveat).
    """
    dims = normalize_neutralize_dims(dims)
    if not dims:
        return frame.copy()
    if "size" in dims and size_exposure is None:
        raise ServiceError("缺少市值暴露数据，无法做市值中性化")
    if "industry" in dims and not industry_labels:
        raise ServiceError("缺少行业分类数据，无法做行业中性化")
    n_rows, n_cols = frame.shape
    result = np.full((n_rows, n_cols), np.nan, dtype=float)
    symbols = list(frame.columns)
    size_aligned = (
        size_exposure.reindex(index=frame.index, columns=frame.columns)
        if "size" in dims
        else None
    )
    for row_pos in range(n_rows):
        y_raw = frame.iloc[row_pos].to_numpy(dtype=float)
        valid = np.isfinite(y_raw)
        size_row = None
        if size_aligned is not None:
            size_row = size_aligned.iloc[row_pos].to_numpy(dtype=float)
            valid &= np.isfinite(size_row)
        labels: list[str] = []
        if "industry" in dims:
            labels = [
                str((industry_labels or {}).get(sym) or "未分类").strip() or "未分类"
                for sym in symbols
            ]
        if int(valid.sum()) < NEUTRALIZE_MIN_STOCKS:
            continue
        idx = np.where(valid)[0]
        y = y_raw[idx]
        y_rank = pd.Series(y).rank(pct=True).to_numpy(dtype=float)
        y_denom = float(y_rank.std(ddof=0))
        if y_denom <= 1e-12:
            continue
        y_z = (y_rank - y_rank.mean()) / y_denom
        cols: list[np.ndarray] = [np.ones(len(idx), dtype=float)]
        if size_row is not None:
            s = size_row[idx]
            s_std = float(s.std(ddof=0))
            if s_std > 1e-12:
                cols.append((s - s.mean()) / s_std)
            else:
                cols.append(np.zeros(len(idx), dtype=float))
        if "industry" in dims:
            raw_labels = [labels[i] for i in idx]
            counts: dict[str, int] = {}
            for lab in raw_labels:
                counts[lab] = counts.get(lab, 0) + 1
            merged = [lab if counts[lab] >= 2 else "其他" for lab in raw_labels]
            cat_counts: dict[str, int] = {}
            for lab in merged:
                cat_counts[lab] = cat_counts.get(lab, 0) + 1
            ordered = sorted(cat_counts, key=lambda cat: (-cat_counts[cat], cat))
            for cat in ordered[1:]:  # the largest category is the baseline
                col = np.array([1.0 if lab == cat else 0.0 for lab in merged], dtype=float)
                if float(col.std(ddof=0)) > 1e-12:
                    cols.append(col)
        design = np.column_stack(cols)
        if design.shape[0] <= design.shape[1] + 1:
            continue
        beta, *_ = np.linalg.lstsq(design, y_z, rcond=None)
        resid = y_z - design @ beta
        r_std = float(resid.std(ddof=0))
        if not np.isfinite(r_std) or r_std <= 1e-12:
            continue
        result[row_pos, idx] = (resid - resid.mean()) / r_std
    return pd.DataFrame(result, index=frame.index, columns=frame.columns)


def decorate_factor_for_neutralization(
    factor: dict[str, Any], dims: list[str]
) -> dict[str, Any]:
    dims = normalize_neutralize_dims(dims)
    out = dict(factor)
    if not dims:
        out["neutralize"] = []
        out["neutralize_label"] = None
        return out
    labels = [NEUTRALIZE_LABELS[dim] for dim in dims]
    label = "+".join(labels) + "中性化"
    exp_parts: list[str] = []
    if "size" in dims:
        exp_parts.append("标准化 log 流通市值（20 日尾随均值）")
    if "industry" in dims:
        exp_parts.append("证监会行业大类哑变量（少于 2 只的类别并入“其他”，最大类别为基准）")
    caveats: list[str] = [
        f"已做{'+'.join(labels)}中性化：每日横截面先把因子值转为秩标准化得分（rank→z），再对 "
        + " + ".join(exp_parts)
        + f" 做 OLS 回归（含截距）取残差并重新标准化；至少 {NEUTRALIZE_MIN_STOCKS} 只可用股票才回归，否则当日因子值置空。"
    ]
    if "size" in dims:
        caveats.append(
            "市值暴露为近似值：流通市值 ≈ 成交额 ÷ (换手率 / 100)，取对数后做 20 日尾随均值（仅用 ≤T 数据）；停牌/换手为 0 的日期前值填充，存在测量误差。"
        )
    if "industry" in dims:
        caveats.append(
            "行业分类来自 BaoStock query_stock_industry 的查询日快照（证监会行业大类），不是历史时点分类；样本期内行业变更/分类口径差异会带来偏差。"
        )
    out["name"] = f"{factor['name']} · {label}"
    out["neutralize"] = list(dims)
    out["neutralize_label"] = label
    out["caveats"] = [*caveats, *[str(item) for item in (factor.get("caveats") or [])]]
    return out


def _financial_asof_matrix(
    financials: pd.DataFrame,
    dates: list[str],
    symbols: list[str],
    *,
    value_column: str,
    annual_only: bool = False,
) -> pd.DataFrame:
    """As-of matrix date × symbol using publication date (pub_date ≤ date).

    Never uses a report before its publication date (PIT). Forward-fill only.
    """
    if financials is None or len(financials) == 0:
        raise ServiceError("该因子需要 PIT 财务数据，但财务面板为空")
    work = financials.copy()
    if "pub_date" not in work.columns or "symbol" not in work.columns:
        raise ServiceError("PIT 财务数据缺少 pub_date/symbol 字段")
    if value_column not in work.columns:
        raise ServiceError(f"PIT 财务数据缺少字段：{value_column}")
    work["pub_date"] = work["pub_date"].astype(str).str.slice(0, 10)
    work["stat_date"] = work.get("stat_date", pd.Series([""] * len(work))).astype(str).str.slice(0, 10)
    if annual_only:
        work = work[work["stat_date"].str.endswith("-12-31")]
    work["_value"] = pd.to_numeric(work[value_column], errors="coerce")
    work = work[np.isfinite(work["_value"]) & (work["pub_date"] != "") & (work["pub_date"] != "nan")]
    if work.empty:
        raise ServiceError("PIT 财务数据中没有该因子可用的有效记录")
    matrix = pd.DataFrame(np.nan, index=dates, columns=symbols, dtype=float)
    for symbol, group in work.groupby("symbol"):
        if symbol not in matrix.columns:
            continue
        ordered = group.sort_values(["pub_date", "stat_date"]).drop_duplicates("pub_date", keep="last")
        series = pd.Series(
            ordered["_value"].to_numpy(dtype=float),
            index=pd.Index(ordered["pub_date"].astype(str)),
        )
        series = series[~series.index.duplicated(keep="last")].sort_index()
        # Forward-fill to dates at or after each publication date; dates earlier than
        # the first publication stay NaN (no look-ahead).
        matrix[symbol] = series.reindex(dates, method="ffill").to_numpy(dtype=float)
    return matrix


def _compute_financial_factor_frame(
    factor_id: str, matrices: dict[str, Any], financials: pd.DataFrame | None
) -> pd.DataFrame:
    dates: list[str] = list(matrices["dates"])
    symbols: list[str] = list(matrices["symbols"])
    close: pd.DataFrame = matrices["close"]
    if financials is None:
        raise ServiceError("该因子需要 PIT 财务数据；请先构建 PIT 财务数据")
    if factor_id == "ep_ttm":
        eps = _financial_asof_matrix(financials, dates, symbols, value_column="eps_ttm")
        return eps / close.where(close > 0)
    if factor_id == "bp":
        work = financials.copy()
        roe = pd.to_numeric(work.get("roe_avg"), errors="coerce")
        profit = pd.to_numeric(work.get("net_profit"), errors="coerce")
        shares = pd.to_numeric(work.get("total_share"), errors="coerce")
        valid = (roe > 0) & (profit > 0) & (shares > 0)
        work["bps_est"] = np.where(valid, profit / roe / shares, np.nan)
        bps = _financial_asof_matrix(work, dates, symbols, value_column="bps_est")
        return bps / close.where(close > 0)
    if factor_id == "roe_annual":
        return _financial_asof_matrix(
            financials, dates, symbols, value_column="roe_avg", annual_only=True
        )
    if factor_id == "np_yoy":
        return _financial_asof_matrix(financials, dates, symbols, value_column="yoy_ni")
    raise ServiceError(f"未知财务因子：{factor_id}")


def compute_factor_frame(
    factor_id: str, matrices: dict[str, Any], financials: pd.DataFrame | None = None
) -> pd.DataFrame:
    """Compute factor values for every date/symbol (higher = expected higher return)."""
    close: pd.DataFrame = matrices["close"]
    ret1: pd.DataFrame = matrices["ret1"]
    definition = FACTOR_BY_ID.get(factor_id)
    if definition is not None and definition.get("requires_financials"):
        return _compute_financial_factor_frame(factor_id, matrices, financials)
    if factor_id == "mom_60_5":
        return close.shift(5) / close.shift(65) - 1.0
    if factor_id == "rev_20":
        return -(close / close.shift(20) - 1.0)
    if factor_id == "rev_5":
        return -(close / close.shift(5) - 1.0)
    if factor_id == "vol_20":
        return -ret1.rolling(20, min_periods=15).std(ddof=1)
    if factor_id == "turn_20":
        return -matrices["turn"].rolling(20, min_periods=10).mean()
    if factor_id == "amt_20":
        amount = matrices["amount"].where(matrices["amount"] > 0)
        mean_amount = amount.rolling(20, min_periods=10).mean()
        return -np.log(mean_amount.where(mean_amount > 0))
    raise ServiceError(f"未知因子：{factor_id}（可选：{', '.join(FACTOR_BY_ID)}）")


def winsorize_mad(values: pd.Series) -> pd.Series:
    """Cross-sectional MAD winsorization (median ± 5 × 1.4826 × MAD)."""
    vals = values.astype(float)
    median = float(vals.median())
    mad = float((vals - median).abs().median())
    if mad > 1e-12:
        scale = 1.4826 * mad
        return vals.clip(median - 5.0 * scale, median + 5.0 * scale)
    low = float(vals.quantile(0.05))
    high = float(vals.quantile(0.95))
    return vals.clip(low, high)


def _period_metrics(
    returns: list[float], periods_per_year: float, risk_free_rate: float
) -> dict[str, Any]:
    values = np.asarray(returns, dtype=float)
    n = len(values)
    if n == 0:
        return {
            "periods": 0,
            "total_return": None,
            "annualized_return": None,
            "annualized_vol": None,
            "sharpe": None,
            "max_drawdown": None,
            "win_rate": None,
        }
    equity = np.cumprod(1.0 + values)
    total = float(equity[-1] - 1.0)
    annualized = float((1.0 + total) ** (periods_per_year / n) - 1.0) if total > -1 else -1.0
    vol = float(np.std(values, ddof=1) * math.sqrt(periods_per_year)) if n > 1 else 0.0
    sharpe = (annualized - risk_free_rate) / vol if vol > 1e-12 else None
    curve = np.insert(equity, 0, 1.0)
    max_drawdown = float((curve / np.maximum.accumulate(curve) - 1.0).min())
    return {
        "periods": n,
        "total_return": round(total, 4),
        "annualized_return": round(annualized, 4),
        "annualized_vol": round(vol, 4),
        "sharpe": round(sharpe, 3) if sharpe is not None else None,
        "max_drawdown": round(max_drawdown, 4),
        "win_rate": round(float(np.mean(values > 0)), 4),
    }


def _cumulative(returns: list[float]) -> list[float]:
    values = [1.0]
    current = 1.0
    for item in returns:
        current *= 1.0 + item
        values.append(round(current, 4))
    return values


def analyse_factor_values(
    factor_frame: pd.DataFrame,
    matrices: dict[str, Any],
    meta: dict[str, Any],
    factor: dict[str, Any],
    *,
    rebalance_days: int = 20,
    groups: int = 5,
    cost_bps: float = 10.0,
    risk_free_rate: float = 0.02,
) -> dict[str, Any]:
    """Run the leak-resistant rebalance backtest on a provided factor frame.

    Kept separate from the factor formulas so unit tests can inject a known
    cross-sectional factor (signal or pure noise) and verify the IC / groups /
    cost accounting independently of price-path construction.
    """
    rebalance, group_count, cost, rf = validate_params(
        rebalance_days, groups, cost_bps, risk_free_rate
    )
    dates: list[str] = list(matrices["dates"])
    columns: list[str] = list(matrices["symbols"])
    n_dates = len(dates)
    col_index = {symbol: idx for idx, symbol in enumerate(columns)}
    lookback = int(factor.get("lookback") or 20)
    start_idx = max(lookback, 20) + 1
    if n_dates <= start_idx + 2:
        raise ServiceError("数据集交易日过短，无法进行因子检验；请选择更长区间构建数据集")

    factor_frame = factor_frame.reindex(index=dates, columns=columns)
    open_raw: pd.DataFrame = matrices["open_raw"]
    close: pd.DataFrame = matrices["close"]
    tradable: pd.DataFrame = matrices["tradable"]
    limit_up: pd.DataFrame = matrices["limit_up"]
    limit_down: pd.DataFrame = matrices["limit_down"]

    snapshot_items = sorted(
        (str(day), set(syms)) for day, syms in (meta.get("membership") or {}).items()
    )
    snapshot_dates = [day for day, _ in snapshot_items]

    def members_on(day: str) -> set[str]:
        pos = bisect.bisect_right(snapshot_dates, day) - 1
        if pos < 0:
            return set()
        return snapshot_items[pos][1]

    signal_indices = list(range(start_idx, n_dates - 1, rebalance))
    periods: list[dict[str, Any]] = []
    group_returns: list[list[float]] = [[] for _ in range(group_count)]
    top_gross_series: list[float] = []
    top_net_series: list[float] = []
    bottom_gross_series: list[float] = []
    bottom_net_series: list[float] = []
    long_short_gross_series: list[float] = []
    long_short_net_series: list[float] = []
    benchmark_returns: list[float] = []
    top_turnovers: list[float] = []
    ls_turnovers: list[float] = []
    previous_top: set[str] | None = None
    previous_bottom: set[str] | None = None
    cost_rate = cost / 10000.0

    for signal_idx in signal_indices:
        signal_date = dates[signal_idx]
        entry_idx = signal_idx + 1
        exit_idx = min(entry_idx + rebalance, n_dates - 1)
        members = members_on(signal_date)
        factor_row = factor_frame.iloc[signal_idx]
        eligible: dict[str, float] = {}
        forward: dict[str, float] = {}
        for symbol in members:
            if symbol not in col_index:
                continue
            value = factor_row.get(symbol)
            if value is None or not np.isfinite(value):
                continue
            c = col_index[symbol]
            entry_price = open_raw.iat[entry_idx, c]
            if not np.isfinite(entry_price) or entry_price <= 0:
                continue
            if not bool(tradable.iat[entry_idx, c]) or bool(limit_up.iat[entry_idx, c]):
                continue
            exit_price: float | None = None
            for k in range(exit_idx, min(exit_idx + 11, n_dates)):
                if bool(tradable.iat[k, c]) and not bool(limit_down.iat[k, c]):
                    price = open_raw.iat[k, c]
                    if np.isfinite(price) and price > 0:
                        exit_price = float(price)
                        break
            if exit_price is None:
                fallback = close.iat[exit_idx, c]
                if np.isfinite(fallback) and fallback > 0:
                    exit_price = float(fallback)
            if exit_price is None:
                continue
            eligible[symbol] = float(value)
            forward[symbol] = exit_price / float(entry_price) - 1.0
        if len(eligible) < max(group_count, 5):
            continue

        winsorized = winsorize_mad(pd.Series(eligible, dtype=float))
        ordered = sorted(winsorized.items(), key=lambda kv: (kv[1], kv[0]))
        buckets = np.array_split(np.arange(len(ordered)), group_count)
        bucket_symbols = [[ordered[j][0] for j in bucket] for bucket in buckets]

        fwd_series = pd.Series({symbol: forward[symbol] for symbol in winsorized.index})
        fv_series = winsorized
        rank_ic: float | None = None
        if len(fv_series) >= 5 and fv_series.nunique() > 1 and fwd_series.nunique() > 1:
            rank_ic = float(fv_series.rank().corr(fwd_series.rank()))
            if not math.isfinite(rank_ic):
                rank_ic = None

        gross_by_group = [float(np.mean([forward[s] for s in syms])) for syms in bucket_symbols]
        benchmark_return = float(np.mean(list(forward.values())))
        benchmark_returns.append(benchmark_return)
        for g in range(group_count):
            group_returns[g].append(gross_by_group[g])

        top_symbols = set(bucket_symbols[-1])
        bottom_symbols = set(bucket_symbols[0])
        top_turnover = (
            1.0
            if previous_top is None
            else 1.0 - len(top_symbols & previous_top) / max(len(top_symbols), 1)
        )
        bottom_turnover = (
            1.0
            if previous_bottom is None
            else 1.0 - len(bottom_symbols & previous_bottom) / max(len(bottom_symbols), 1)
        )
        top_cost = 2.0 * top_turnover * cost_rate
        bottom_cost = 2.0 * bottom_turnover * cost_rate
        top_gross = gross_by_group[-1]
        bottom_gross = gross_by_group[0]
        top_net = (1.0 + top_gross) * (1.0 - top_cost) - 1.0
        bottom_net = (1.0 + bottom_gross) * (1.0 - bottom_cost) - 1.0
        ls_gross = top_gross - bottom_gross
        ls_net = top_net - bottom_net
        ls_turnover = (top_turnover + bottom_turnover) / 2.0

        previous_top = top_symbols
        previous_bottom = bottom_symbols
        top_gross_series.append(top_gross)
        top_net_series.append(top_net)
        bottom_gross_series.append(bottom_gross)
        bottom_net_series.append(bottom_net)
        long_short_gross_series.append(ls_gross)
        long_short_net_series.append(ls_net)
        top_turnovers.append(top_turnover)
        ls_turnovers.append(ls_turnover)
        periods.append(
            {
                "signal_date": signal_date,
                "entry_date": dates[entry_idx],
                "exit_date": dates[exit_idx],
                "n": len(eligible),
                "rank_ic": round(rank_ic, 4) if rank_ic is not None else None,
                "top_return_gross": round(top_gross, 4),
                "top_return_net": round(top_net, 4),
                "bottom_return_gross": round(bottom_gross, 4),
                "bottom_return_net": round(bottom_net, 4),
                "long_short_gross": round(ls_gross, 4),
                "long_short_net": round(ls_net, 4),
                "top_turnover": round(top_turnover, 4),
                "long_short_turnover": round(ls_turnover, 4),
                "benchmark_return": round(benchmark_return, 4),
            }
        )

    if len(periods) < 2:
        raise ServiceError(
            f"有效调仓期数不足（仅 {len(periods)} 期）：请选择更长的时间区间、更大的股票池，或缩短调仓周期/因子回看窗口"
        )

    periods_per_year = 252.0 / rebalance
    cumulative_dates = [periods[0]["entry_date"]] + [p["exit_date"] for p in periods]
    group_list: list[dict[str, Any]] = []
    for g in range(group_count):
        if g == 0:
            label = "G1（因子值最低）"
        elif g == group_count - 1:
            label = f"G{group_count}（因子值最高）"
        else:
            label = f"G{g + 1}"
        group_list.append(
            {
                "group": g + 1,
                "label": label,
                "series": _cumulative(group_returns[g]),
                "metrics": _period_metrics(group_returns[g], periods_per_year, rf),
            }
        )

    ics = [p["rank_ic"] for p in periods if p["rank_ic"] is not None]
    if ics:
        ic_mean = float(np.mean(ics))
        ic_std = float(np.std(ics, ddof=1)) if len(ics) > 1 else 0.0
        icir = ic_mean / ic_std * math.sqrt(periods_per_year) if ic_std > 1e-12 else None
        ic_t = ic_mean / ic_std * math.sqrt(len(ics)) if ic_std > 1e-12 else None
        ic_positive = float(np.mean(np.asarray(ics) > 0))
    else:
        ic_mean = None
        ic_std = None
        icir = None
        ic_t = None
        ic_positive = None

    by_year: list[dict[str, Any]] = []
    year_keys = sorted({p["signal_date"][:4] for p in periods})
    for year in year_keys:
        year_periods = [p for p in periods if p["signal_date"][:4] == year]
        year_ics = [p["rank_ic"] for p in year_periods if p["rank_ic"] is not None]
        top_compound = float(np.prod([1.0 + p["top_return_gross"] for p in year_periods]) - 1.0)
        top_net_compound = float(np.prod([1.0 + p["top_return_net"] for p in year_periods]) - 1.0)
        ls_compound = float(np.prod([1.0 + p["long_short_gross"] for p in year_periods]) - 1.0)
        ls_net_compound = float(np.prod([1.0 + p["long_short_net"] for p in year_periods]) - 1.0)
        by_year.append(
            {
                "year": year,
                "periods": len(year_periods),
                "ic_mean": round(float(np.mean(year_ics)), 4) if year_ics else None,
                "ic_positive_ratio": (
                    round(float(np.mean(np.asarray(year_ics) > 0)), 4) if year_ics else None
                ),
                "top_return_gross": round(top_compound, 4),
                "top_return_net": round(top_net_compound, 4),
                "long_short_gross": round(ls_compound, 4),
                "long_short_net": round(ls_net_compound, 4),
            }
        )

    meta_caveats = list(meta.get("caveats") or [])
    neutralize_dims = list(factor.get("neutralize") or [])
    if neutralize_dims:
        neutralize_labels = "+".join(
            NEUTRALIZE_LABELS.get(dim, dim) for dim in neutralize_dims
        )
        group_caveat = (
            f"分组为等权组合，已做{neutralize_labels}中性化（每日横截面 OLS 取残差）；"
            "中性化只剔除对应暴露，不保证因子有效，组内股票数较少时单期收益噪声大。"
        )
    else:
        group_caveat = "分组为等权组合，未做行业/市值中性化；组内股票数较少时单期收益噪声大。"
    caveats = [
        "因子值只使用信号日 T 及之前的数据；前向收益从 T+1 开盘到下一调仓日开盘（T+1 涨停/停牌/无开盘价视为不可买入并剔除）。",
        "卖出遇到跌停/停牌时，最多顺延 10 个交易日按首个可卖开盘价成交，仍不可卖则用名义退出日收盘价近似（可能存在跨期重叠）。",
        group_caveat,
        "交易成本模型：换手率 = 1 − 与上期持仓重合权重（等权近似）；每期成本 = 2 × 换手率 × 单边成本 bps（买卖双边）；首期按满换手。未计冲击成本与容量约束。",
        "股票池成分按每约 60 个交易日的指数成分快照近似，快照之间发生的调整不会逐日反映。",
        "涨跌停为近似标记（按原始涨跌幅与板块规则）；未识别新股无涨跌幅限制等特殊情形。",
        "尝试多个因子、参数或区间后再挑选“最好看”的结果存在多重检验与过拟合风险；本期结果为样本内历史描述，不预测未来，不构成投资建议。",
        *[str(item) for item in (factor.get("caveats") or [])],
    ]
    if meta.get("is_demo"):
        caveats.insert(
            0,
            "当前为演示数据（合成行情）：IC、分组与多空结果仅用于走通流程，不代表任何真实市场规律。",
        )

    def rounded_metrics(metrics: dict[str, Any]) -> dict[str, Any]:
        return metrics

    return {
        "factor": dict(factor),
        "params": {
            "rebalance_days": rebalance,
            "groups": group_count,
            "cost_bps": cost,
            "risk_free_rate": rf,
        },
        "dataset": {
            key: meta.get(key)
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
        "trading_days": n_dates,
        "n_periods": len(periods),
        "ic": {
            "mean": round(ic_mean, 4) if ic_mean is not None else None,
            "std": round(ic_std, 4) if ic_std is not None else None,
            "icir": round(icir, 3) if icir is not None else None,
            "t_stat": round(ic_t, 3) if ic_t is not None else None,
            "positive_ratio": round(ic_positive, 4) if ic_positive is not None else None,
            "n_periods": len(ics),
            "icir_formula": "mean(RankIC) / std(RankIC) × √(252 / rebalance_days)",
        },
        "groups": {
            "dates": cumulative_dates,
            "list": group_list,
        },
        "benchmark": {
            "label": "股票池等权（成本前，每期再平衡）",
            "dates": cumulative_dates,
            "series": _cumulative(benchmark_returns),
            "metrics": _period_metrics(benchmark_returns, periods_per_year, rf),
        },
        "long_short": {
            "dates": cumulative_dates,
            "gross": _cumulative(long_short_gross_series),
            "net": _cumulative(long_short_net_series),
            "top_net": _cumulative(top_net_series),
            "bottom_net": _cumulative(bottom_net_series),
            "metrics_gross": rounded_metrics(
                _period_metrics(long_short_gross_series, periods_per_year, rf)
            ),
            "metrics_net": rounded_metrics(
                _period_metrics(long_short_net_series, periods_per_year, rf)
            ),
            "metrics_top_net": rounded_metrics(
                _period_metrics(top_net_series, periods_per_year, rf)
            ),
        },
        "turnover": {
            "average_top": round(float(np.mean(top_turnovers)), 4) if top_turnovers else None,
            "average_long_short": round(float(np.mean(ls_turnovers)), 4) if ls_turnovers else None,
            "periods": [
                {
                    "date": p["signal_date"],
                    "top_turnover": p["top_turnover"],
                    "long_short_turnover": p["long_short_turnover"],
                }
                for p in periods
            ],
        },
        "by_year": by_year,
        "periods": periods,
        "dataset_caveats": meta_caveats,
        "caveats": caveats,
        "is_demo": bool(meta.get("is_demo")),
        "generated_at": iso_now(),
    }


def _subset_summary(
    periods: list[dict[str, Any]], periods_per_year: float, risk_free_rate: float
) -> dict[str, Any] | None:
    if not periods:
        return None
    ics = [p["rank_ic"] for p in periods if p["rank_ic"] is not None]
    ic_mean = float(np.mean(ics)) if ics else None
    if len(ics) > 1:
        ic_std = float(np.std(ics, ddof=1))
    elif len(ics) == 1:
        ic_std = 0.0
    else:
        ic_std = None
    ic_t = (
        ic_mean / ic_std * math.sqrt(len(ics))
        if ic_mean is not None and ic_std is not None and ic_std > 1e-12
        else None
    )
    ic_positive = float(np.mean(np.asarray(ics) > 0)) if ics else None

    def series(key: str) -> list[float]:
        return [float(p[key]) for p in periods]

    top_gross = _period_metrics(series("top_return_gross"), periods_per_year, risk_free_rate)
    top_net = _period_metrics(series("top_return_net"), periods_per_year, risk_free_rate)
    ls_gross = _period_metrics(series("long_short_gross"), periods_per_year, risk_free_rate)
    ls_net = _period_metrics(series("long_short_net"), periods_per_year, risk_free_rate)
    return {
        "periods": len(periods),
        "start": periods[0]["signal_date"],
        "end": periods[-1]["exit_date"],
        "ic_mean": round(ic_mean, 4) if ic_mean is not None else None,
        "ic_std": round(ic_std, 4) if ic_std is not None else None,
        "ic_t": round(ic_t, 3) if ic_t is not None else None,
        "ic_positive_ratio": round(ic_positive, 4) if ic_positive is not None else None,
        "top_gross_annualized": top_gross["annualized_return"],
        "top_net_annualized": top_net["annualized_return"],
        "top_net_sharpe": top_net["sharpe"],
        "top_net_max_drawdown": top_net["max_drawdown"],
        "ls_gross_annualized": ls_gross["annualized_return"],
        "ls_net_annualized": ls_net["annualized_return"],
        "ls_gross_sharpe": ls_gross["sharpe"],
        "ls_net_sharpe": ls_net["sharpe"],
        "ls_net_max_drawdown": ls_net["max_drawdown"],
    }


def _selection_score(summary: dict[str, Any] | None) -> float | None:
    """Sample ICIR-like score (mean/std) used only to pick a trial in-sample."""
    if not summary:
        return None
    mean = summary.get("ic_mean")
    std = summary.get("ic_std")
    if mean is None or std is None or std <= 1e-12:
        return None
    return float(mean) / float(std)


def build_validation(
    trial_periods: dict[int, list[dict[str, Any]]],
    dates: list[str],
    lookback: int,
    *,
    risk_free_rate: float = 0.02,
    oos_fraction: float = 0.4,
    folds: int = 3,
) -> dict[str, Any]:
    """Build holdout + walk-forward OOS validation from per-trial period lists.

    All trial period lists come from the same leak-resistant analysis. "Best"
    parameters are selected using in-sample data only; out-of-sample periods
    are then evaluated for that selection. Multiple testing is disclosed via
    the attempt counter and warnings.
    """
    grid = sorted(trial_periods.keys())
    n_dates = len(dates)
    start_idx = max(int(lookback), 20) + 1
    warnings: list[str] = []

    cut_idx = int(round(n_dates * (1.0 - oos_fraction)))
    cut_idx = max(start_idx + 5, min(cut_idx, n_dates - 5))
    cutoff_date = dates[cut_idx] if 0 <= cut_idx < n_dates else dates[-1]

    trials: list[dict[str, Any]] = []
    for rebalance in grid:
        periods = trial_periods.get(rebalance) or []
        periods_per_year = 252.0 / rebalance
        if not periods:
            trials.append(
                {
                    "rebalance_days": rebalance,
                    "status": "skipped",
                    "reason": "该调仓周期下有效调仓期不足",
                    "total_periods": 0,
                    "score": None,
                    "is_summary": None,
                    "oos_summary": None,
                }
            )
            continue
        is_periods = [p for p in periods if p["signal_date"] < cutoff_date]
        oos_periods = [p for p in periods if p["signal_date"] >= cutoff_date]
        is_summary = _subset_summary(is_periods, periods_per_year, risk_free_rate)
        oos_summary = _subset_summary(oos_periods, periods_per_year, risk_free_rate)
        score = _selection_score(is_summary)
        trials.append(
            {
                "rebalance_days": rebalance,
                "status": "ok",
                "reason": None,
                "total_periods": len(periods),
                "score": round(score, 4) if score is not None else None,
                "is_summary": is_summary,
                "oos_summary": oos_summary,
            }
        )

    eligible = [
        row
        for row in trials
        if row["status"] == "ok" and row["score"] is not None and row["is_summary"]["periods"] >= 2
    ]
    best_row = max(eligible, key=lambda row: row["score"]) if eligible else None
    holdout_available = best_row is not None and best_row["oos_summary"] is not None
    if best_row is not None and best_row["oos_summary"] is None:
        warnings.append("表现最好的样本内参数在样本外区间没有有效调仓期，无法评估其样本外表现。")
    elif best_row is None:
        warnings.append("各调仓周期的样本内有效调仓期均不足（或因子值无横截面差异），无法完成样本内外对比。")
    else:
        is_sum = best_row["is_summary"]
        oos_sum = best_row["oos_summary"]
        if oos_sum["periods"] < 3:
            warnings.append(f"样本外仅 {oos_sum['periods']} 期，结果高度不稳定，不能据此判断因子有效或失效。")
        if is_sum["ic_mean"] is not None and is_sum["ic_mean"] > 0 and (
            oos_sum["ic_mean"] is None or oos_sum["ic_mean"] <= 0
        ):
            warnings.append("样本内 IC 为正、样本外 IC 转负或无法计算：信号方向在样本外没有延续，警惕过拟合或风格切换。")
        if (
            is_sum["ls_net_annualized"] is not None
            and is_sum["ls_net_annualized"] > 0
            and (oos_sum["ls_net_annualized"] is None or oos_sum["ls_net_annualized"] <= 0)
        ):
            warnings.append("样本内多空（成本后）为正、样本外转负：典型的不稳定/过拟合信号，不应据此下注。")
        if is_sum["ls_net_annualized"] is not None and oos_sum["ls_net_annualized"] is not None:
            gap = abs(is_sum["ls_net_annualized"] - oos_sum["ls_net_annualized"])
            if gap > max(0.15, 0.5 * abs(is_sum["ls_net_annualized"])):
                warnings.append(
                    f"样本内外多空年化差异较大（样本内 {is_sum['ls_net_annualized'] * 100:.1f}% vs 样本外 {oos_sum['ls_net_annualized'] * 100:.1f}%），结果不稳健。"
                )
    warnings.insert(
        0,
        f"参数台账：在同一数据集上尝试了 {len(trials)} 组调仓周期（{', '.join(str(x) for x in grid)} 日），"
        "“最佳”由样本内 ICIR 选出；样本内最优不等于未来有效。",
    )

    holdout = {
        "available": holdout_available,
        "split_date": cutoff_date,
        "oos_fraction": oos_fraction,
        "selection_metric": "样本内 ICIR（RankIC 均值 / 标准差，带方向）",
        "grid": grid,
        "trial_count": len(trials),
        "trials": trials,
        "best_rebalance_days": best_row["rebalance_days"] if best_row else None,
        "is_summary": best_row["is_summary"] if best_row else None,
        "oos_summary": best_row["oos_summary"] if best_row else None,
        "warnings": list(warnings),
    }

    # Expanding-window walk-forward: initial train chunk + `folds` sequential test chunks.
    usable = dates[start_idx:]
    wf_warnings: list[str] = []
    wf_payload: dict[str, Any] = {
        "available": False,
        "folds": folds,
        "grid": grid,
        "fold_details": [],
        "oos_aggregate": None,
        "total_attempts": 0,
        "message": None,
        "warnings": [],
    }
    if len(usable) < (folds + 1) * 10:
        wf_payload["message"] = "有效交易日过少（需至少约 40 个交易日以上并分折），无法做滚动前推；请拉长数据集年限。"
        wf_warnings.append(wf_payload["message"])
    else:
        chunk_indices = np.array_split(np.arange(len(usable)), folds + 1)
        chunk_dates = [[usable[int(i)] for i in chunk] for chunk in chunk_indices]
        fold_details: list[dict[str, Any]] = []
        aggregate_periods: list[dict[str, Any]] = []
        aggregate_horizons: list[int] = []
        total_attempts = 0
        for fold_no in range(1, folds + 1):
            test_start = chunk_dates[fold_no][0]
            test_end = chunk_dates[fold_no][-1]
            train_end = chunk_dates[fold_no - 1][-1]
            total_attempts += len(grid)
            candidates: list[dict[str, Any]] = []
            for rebalance in grid:
                periods = trial_periods.get(rebalance) or []
                periods_per_year = 252.0 / rebalance
                train_periods = [p for p in periods if p["signal_date"] < test_start]
                test_periods = [
                    p for p in periods if test_start <= p["signal_date"] <= test_end
                ]
                if len(train_periods) < 2 or not test_periods:
                    continue
                train_summary = _subset_summary(train_periods, periods_per_year, risk_free_rate)
                score = _selection_score(train_summary)
                if score is None or train_summary is None:
                    continue
                candidates.append(
                    {
                        "rebalance_days": rebalance,
                        "score": score,
                        "train_summary": train_summary,
                        "test_periods": test_periods,
                        "periods_per_year": periods_per_year,
                    }
                )
            if not candidates:
                fold_details.append(
                    {
                        "fold": fold_no,
                        "train_end": train_end,
                        "test_start": test_start,
                        "test_end": test_end,
                        "evaluated_params": len(grid),
                        "chosen_rebalance_days": None,
                        "train_score": None,
                        "train_summary": None,
                        "oos_summary": None,
                        "note": "该折内没有可用参数（训练/测试期数不足或因子值无差异）",
                    }
                )
                continue
            chosen = max(candidates, key=lambda item: item["score"])
            oos_summary = _subset_summary(
                chosen["test_periods"], chosen["periods_per_year"], risk_free_rate
            )
            aggregate_periods.extend(chosen["test_periods"])
            aggregate_horizons.extend([chosen["rebalance_days"]] * len(chosen["test_periods"]))
            fold_details.append(
                {
                    "fold": fold_no,
                    "train_end": train_end,
                    "test_start": test_start,
                    "test_end": test_end,
                    "evaluated_params": len(grid),
                    "chosen_rebalance_days": chosen["rebalance_days"],
                    "train_score": round(chosen["score"], 4),
                    "train_summary": chosen["train_summary"],
                    "oos_summary": oos_summary,
                    "note": None,
                }
            )
        if aggregate_periods:
            avg_rebalance = float(np.mean(aggregate_horizons)) if aggregate_horizons else 20.0
            aggregate_summary = _subset_summary(
                aggregate_periods, 252.0 / avg_rebalance, risk_free_rate
            )
            wf_payload = {
                "available": True,
                "folds": folds,
                "grid": grid,
                "fold_details": fold_details,
                "oos_aggregate": {
                    **(aggregate_summary or {}),
                    "chosen_horizons": aggregate_horizons,
                    "average_rebalance_days": round(avg_rebalance, 2),
                    "note": "滚动样本外由各折选中的测试期拼接；不同折可能选中不同调仓周期，年化按平均调仓周期近似。",
                },
                "total_attempts": total_attempts,
                "message": None,
                "warnings": [],
            }
            wf_warnings.append(
                f"滚动前推：初始训练段为前 1/{folds + 1} 个有效交易日，其后 {folds} 折依次作为样本外；"
                f"每折仅用该折开始前的数据选参数，共评估 {total_attempts} 次（{len(grid)} 组参数 × {folds} 折）。"
            )
            if aggregate_summary:
                if aggregate_summary["ic_mean"] is not None and aggregate_summary["ic_mean"] > 0 and (
                    aggregate_summary["ic_t"] is None or abs(aggregate_summary["ic_t"]) < 1.96
                ):
                    wf_warnings.append("滚动样本外 IC 均值为正但 |t| < 1.96，仍与 0 无法区分。")
                if (
                    aggregate_summary["ls_net_annualized"] is not None
                    and aggregate_summary["ls_net_annualized"] <= 0
                ):
                    wf_warnings.append("滚动样本外多空（成本后）年化为负或不佳：参数选择没有带来稳定的样本外收益。")
        else:
            wf_payload["message"] = "各折均无法选出有效参数（训练/测试期数不足），滚动前推不可用。"
            wf_warnings.append(wf_payload["message"])
    wf_payload["warnings"] = wf_warnings

    return {
        "enabled": True,
        "grid": grid,
        "oos_fraction": oos_fraction,
        "walk_forward_folds": folds,
        "holdout": holdout,
        "walk_forward": wf_payload,
        "warnings": list(warnings) + list(wf_warnings),
        "notes": [
            "样本外验证不能消除过拟合，只是让“在同一份历史上反复挑参数”的偏差暴露出来。",
            "样本内外切分与滚动前推共用同一面板与交易假设：T+1 开盘成交、涨停/停牌剔除、换手计成本仅用于多空 net；分组收益为成本前。",
            "参数台账中的“最佳参数”仅按样本内 ICIR 选择，样本外结果才是更接近真实研究流程的检验；仍不代表未来收益。",
        ],
    }


def run_factor_validation(
    panel: pd.DataFrame,
    meta: dict[str, Any],
    factor_id: str,
    *,
    groups: int = 5,
    cost_bps: float = 10.0,
    risk_free_rate: float = 0.02,
    oos_fraction: float = 0.4,
    folds: int = 3,
    financial_rows: pd.DataFrame | None = None,
    neutralize: list[str] | None = None,
    industry_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    factor = FACTOR_BY_ID.get(factor_id)
    if factor is None:
        raise ServiceError(f"未知因子：{factor_id}（可选：{', '.join(FACTOR_BY_ID)}）")
    if not (0.2 <= float(oos_fraction) <= 0.5):
        raise ServiceError("oos_fraction（样本外占比）应在 0.2 到 0.5 之间")
    try:
        fold_count = int(folds)
    except (TypeError, ValueError) as exc:
        raise ServiceError("滚动折数应为 2 到 4 的整数") from exc
    if fold_count < 2 or fold_count > 4:
        raise ServiceError("滚动折数应在 2 到 4 之间")
    dims = normalize_neutralize_dims(neutralize)
    matrices = prepare_matrices(panel)
    factor_frame = compute_factor_frame(factor_id, matrices, financial_rows)
    effective_factor = factor
    if dims:
        factor_frame = neutralize_factor_frame(
            factor_frame,
            dims,
            size_exposure=build_size_exposure(matrices) if "size" in dims else None,
            industry_labels=industry_map if "industry" in dims else None,
        )
        effective_factor = decorate_factor_for_neutralization(factor, dims)
    trial_periods: dict[int, list[dict[str, Any]]] = {}
    for rebalance in ALLOWED_REBALANCE_DAYS:
        validate_params(rebalance, groups, cost_bps, risk_free_rate)
        try:
            trial = analyse_factor_values(
                factor_frame,
                matrices,
                meta,
                effective_factor,
                rebalance_days=rebalance,
                groups=groups,
                cost_bps=cost_bps,
                risk_free_rate=risk_free_rate,
            )
            trial_periods[rebalance] = list(trial["periods"])
        except ServiceError:
            trial_periods[rebalance] = []
    return build_validation(
        trial_periods,
        matrices["dates"],
        int(factor.get("lookback") or 20),
        risk_free_rate=risk_free_rate,
        oos_fraction=float(oos_fraction),
        folds=fold_count,
    )


def normalize_factor_frame(frame: pd.DataFrame) -> pd.DataFrame:
    """Cross-sectional rank normalization per date → z-score (NaN preserved)."""
    ranks = frame.rank(axis=1, pct=True)
    row_mean = ranks.mean(axis=1)
    row_std = ranks.std(axis=1, ddof=0)
    return ranks.sub(row_mean, axis=0).div(row_std.where(row_std > 1e-12), axis=0)


def orthogonalize_factor_frames(
    frames: list[pd.DataFrame], *, min_stocks: int = NEUTRALIZE_MIN_STOCKS
) -> list[pd.DataFrame]:
    """Sequential cross-sectional orthogonalisation (Gram-Schmidt via OLS).

    Frames are in the intended exposure order: the first normalized factor is
    kept as-is; each later factor is, per date, regressed (with intercept) on
    the already orthogonalised non-empty prior factors over stocks where the
    factor and all those priors are finite, and the standardized residual is
    kept. Dates with too few usable stocks become NaN for that factor.
    """
    if not frames:
        return []
    z_frames = [normalize_factor_frame(frame) for frame in frames]
    orth: list[pd.DataFrame] = []
    for idx, z in enumerate(z_frames):
        if idx == 0:
            orth.append(z.copy())
            continue
        n_rows, n_cols = z.shape
        out_values = np.full((n_rows, n_cols), np.nan, dtype=float)
        for row_pos in range(n_rows):
            y = z.iloc[row_pos].to_numpy(dtype=float)
            valid = np.isfinite(y)
            bases: list[np.ndarray] = []
            for prev in orth:
                base = prev.iloc[row_pos].to_numpy(dtype=float)
                if not np.isfinite(base).any():
                    continue  # prior factor unavailable on this date -> skip it
                bases.append(base)
                valid &= np.isfinite(base)
            if int(valid.sum()) < max(int(min_stocks), len(bases) + 3):
                continue
            pos = np.where(valid)[0]
            yv = y[pos]
            y_std = float(yv.std(ddof=0))
            if y_std <= 1e-12:
                continue
            cols = [np.ones(len(pos), dtype=float)]
            for base in bases:
                cols.append(base[pos])
            design = np.column_stack(cols)
            beta, *_ = np.linalg.lstsq(design, yv, rcond=None)
            resid = yv - design @ beta
            r_std = float(resid.std(ddof=0))
            if not np.isfinite(r_std) or r_std <= 1e-12:
                continue
            out_values[row_pos, pos] = (resid - resid.mean()) / r_std
        orth.append(pd.DataFrame(out_values, index=z.index, columns=z.columns))
    return orth


def combine_factor_frames(
    frames: list[pd.DataFrame], weights: list[float], min_periods: int
) -> pd.DataFrame:
    """Weighted average of rank-normalized factor frames.

    Weights are renormalized over the factors available on each (date, symbol);
    rows/columns with fewer than ``min_periods`` valid factors are NaN.
    """
    weighted_sum: pd.DataFrame | None = None
    weight_sum: pd.DataFrame | None = None
    valid_count: pd.DataFrame | None = None
    for frame, weight in zip(frames, weights):
        z = normalize_factor_frame(frame)
        valid = z.notna()
        term = z.fillna(0.0) * float(weight)
        weight_term = valid.astype(float) * float(weight)
        count_term = valid.astype(int)
        weighted_sum = term if weighted_sum is None else weighted_sum.add(term, fill_value=0.0)
        weight_sum = (
            weight_term if weight_sum is None else weight_sum.add(weight_term, fill_value=0.0)
        )
        valid_count = (
            count_term if valid_count is None else valid_count.add(count_term, fill_value=0)
        )
    if weighted_sum is None or weight_sum is None or valid_count is None:
        raise ServiceError("没有可合成的因子")
    composite = weighted_sum.div(weight_sum.where(weight_sum > 1e-12))
    composite = composite.where(valid_count >= int(min_periods))
    return composite


IC_LOOKBACK_DEFAULT = 6
IC_MIN_PERIODS = 3


def _component_ic_periods(
    frame: pd.DataFrame,
    matrices: dict[str, Any],
    meta: dict[str, Any],
    factor_def: dict[str, Any],
    *,
    rebalance_days: int,
    groups: int,
    cost_bps: float,
    risk_free_rate: float,
    common_lookback: int,
) -> list[dict[str, Any]]:
    """Per-period RankIC of one component with a common start index."""
    definition = dict(factor_def)
    definition["lookback"] = int(common_lookback)
    try:
        result = analyse_factor_values(
            frame,
            matrices,
            meta,
            definition,
            rebalance_days=rebalance_days,
            groups=groups,
            cost_bps=cost_bps,
            risk_free_rate=risk_free_rate,
        )
    except ServiceError:
        return []
    return [
        {
            "signal_date": period.get("signal_date"),
            "exit_date": period.get("exit_date"),
            "rank_ic": period.get("rank_ic"),
        }
        for period in result["periods"]
    ]


def build_ic_weighted_composite(
    cleaned: list[str],
    frames_by_id: dict[str, pd.DataFrame],
    matrices: dict[str, Any],
    meta: dict[str, Any],
    *,
    rebalance_days: int,
    groups: int,
    cost_bps: float,
    risk_free_rate: float,
    ic_lookback_periods: int = IC_LOOKBACK_DEFAULT,
) -> tuple[pd.DataFrame, list[dict[str, Any]], dict[str, Any]]:
    """Composite frame with rolling past-RankIC weights (strictly realised ICs).

    For each signal date T, each component weight = mean of its last N realised
    RankIC values whose period exit_date <= T, clipped at 0 and normalised. If
    any component has fewer than IC_MIN_PERIODS realised values (warm-up) or the
    clipped sum is non-positive, fall back to equal weights for that date.
    """
    dates: list[str] = list(matrices["dates"])
    symbols: list[str] = list(matrices["symbols"])
    common_lookback = max(int(FACTOR_BY_ID[fid].get("lookback") or 20) for fid in cleaned)
    z_frames = {fid: normalize_factor_frame(frames_by_id[fid]) for fid in cleaned}
    ic_series: dict[str, list[dict[str, Any]]] = {}
    for fid in cleaned:
        ic_series[fid] = _component_ic_periods(
            frames_by_id[fid],
            matrices,
            meta,
            FACTOR_BY_ID[fid],
            rebalance_days=rebalance_days,
            groups=groups,
            cost_bps=cost_bps,
            risk_free_rate=risk_free_rate,
            common_lookback=common_lookback,
        )
    factor_count = len(cleaned)
    equal_weights = {fid: 1.0 / factor_count for fid in cleaned}
    min_periods = max(1, factor_count - factor_count // 3)
    window = max(IC_MIN_PERIODS, int(ic_lookback_periods))

    def weights_as_of(as_of_date: str) -> tuple[dict[str, float], dict[str, Any]]:
        raw: dict[str, float] = {}
        counts: dict[str, int] = {}
        for fid in cleaned:
            realized = [
                float(period["rank_ic"])
                for period in ic_series[fid]
                if period.get("rank_ic") is not None
                and period.get("exit_date")
                and str(period["exit_date"]) <= as_of_date
            ]
            tail = realized[-window:]
            counts[fid] = len(tail)
            raw[fid] = max(0.0, float(np.mean(tail))) if len(tail) >= IC_MIN_PERIODS else 0.0
        warmup = any(counts[fid] < IC_MIN_PERIODS for fid in cleaned)
        total = sum(raw.values())
        if warmup or total <= 1e-12:
            fallback = "warmup" if warmup else "nonpositive"
            weights = dict(equal_weights)
        else:
            fallback = None
            weights = {fid: raw[fid] / total for fid in cleaned}
        return weights, {"weights": weights, "ic_counts": counts, "fallback": fallback}

    composite = pd.DataFrame(np.nan, index=dates, columns=symbols, dtype=float)
    weight_cache: dict[str, tuple[dict[str, float], dict[str, Any]]] = {}
    for row_pos, date_str in enumerate(dates):
        state = weight_cache.get(date_str)
        if state is None:
            state = weights_as_of(date_str)
            weight_cache[date_str] = state
        weights, _info = state
        weighted_sum: pd.Series | None = None
        weight_sum: pd.Series | None = None
        valid_count: pd.Series | None = None
        for fid in cleaned:
            z = z_frames[fid].loc[date_str]
            valid = z.notna()
            term = z.fillna(0.0) * weights[fid]
            weight_term = valid.astype(float) * weights[fid]
            count_term = valid.astype(int)
            weighted_sum = term if weighted_sum is None else weighted_sum.add(term, fill_value=0.0)
            weight_sum = (
                weight_term
                if weight_sum is None
                else weight_sum.add(weight_term, fill_value=0.0)
            )
            valid_count = (
                count_term
                if valid_count is None
                else valid_count.add(count_term, fill_value=0)
            )
        score = weighted_sum / weight_sum.where(weight_sum > 1e-12)
        score = score.where(valid_count >= min_periods)
        composite.loc[date_str] = score.reindex(symbols).to_numpy(dtype=float)

    start_idx = max(common_lookback, 20) + 1
    signal_indices = list(range(start_idx, len(dates) - 1, rebalance_days))
    history: list[dict[str, Any]] = []
    for signal_idx in signal_indices:
        signal_date = dates[signal_idx]
        state = weight_cache.get(signal_date)
        if state is None:
            state = weights_as_of(signal_date)
            weight_cache[signal_date] = state
        weights, info = state
        history.append(
            {
                "signal_date": signal_date,
                "weights": [
                    {"id": fid, "weight": round(float(weights[fid]), 4)} for fid in cleaned
                ],
                "ic_counts": {fid: int(info["ic_counts"].get(fid, 0)) for fid in cleaned},
                "fallback": info["fallback"],
            }
        )
    meta_info: dict[str, Any] = {
        "ic_lookback_periods": window,
        "min_ic_periods": IC_MIN_PERIODS,
        "common_lookback": int(common_lookback),
        "weight_rule": "trailing mean RankIC over last N realised periods (exit_date <= signal date), clipped at 0 and normalised; equal-weight fallback during warm-up or when all <= 0",
        "history": history,
    }
    return composite, history, meta_info


def run_composite_analysis(
    panel: pd.DataFrame,
    meta: dict[str, Any],
    factor_ids: list[str],
    *,
    weights: list[float] | None = None,
    orthogonalize: bool = False,
    weight_mode: str | None = None,
    ic_lookback_periods: int = IC_LOOKBACK_DEFAULT,
    rebalance_days: int = 20,
    groups: int = 5,
    cost_bps: float = 10.0,
    risk_free_rate: float = 0.02,
    include_validation: bool = True,
    oos_fraction: float = 0.4,
    folds: int = 3,
    financial_rows: pd.DataFrame | None = None,
    neutralize: list[str] | None = None,
    industry_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Equal/custom-weight composite of 2–6 factors + full factor test + validation."""
    cleaned: list[str] = []
    for raw in factor_ids:
        fid = str(raw or "").strip()
        if fid not in FACTOR_BY_ID:
            raise ServiceError(f"未知因子：{fid}（可选：{', '.join(FACTOR_BY_ID)}）")
        if fid in cleaned:
            raise ServiceError(f"多因子合成中包含重复因子：{fid}")
        cleaned.append(fid)
    if len(cleaned) < 2:
        raise ServiceError("多因子合成至少需要选择 2 个因子")
    if len(cleaned) > 6:
        raise ServiceError("多因子合成最多选择 6 个因子，避免权重过度分散与解释困难")
    requested_mode = str(weight_mode).strip().lower() if weight_mode else None
    if requested_mode not in (None, "equal", "custom", "ic"):
        raise ServiceError("weight_mode 仅支持 equal、custom 或 ic")
    try:
        ic_window = int(ic_lookback_periods)
    except (TypeError, ValueError) as exc:
        raise ServiceError("ic_lookback_periods 应为 3 到 12 的整数") from exc
    if not (3 <= ic_window <= 12):
        raise ServiceError("ic_lookback_periods 应为 3 到 12 的整数")
    if requested_mode == "ic":
        if weights is not None:
            raise ServiceError("IC 加权模式不需要 weights")
        raw_weights = [1.0] * len(cleaned)
        weights_mode = "ic"
    elif requested_mode == "equal":
        if weights is not None:
            raise ServiceError("等权模式不需要 weights")
        raw_weights = [1.0] * len(cleaned)
        weights_mode = "equal"
    elif requested_mode == "custom" and weights is None:
        raise ServiceError("自定义权重模式需要 weights")
    elif weights is None:
        raw_weights = [1.0] * len(cleaned)
        weights_mode = "equal"
    else:
        if len(weights) != len(cleaned):
            raise ServiceError("weights 长度必须与 factors 一致")
        raw_weights = [float(item) for item in weights]
        if any((not math.isfinite(item)) or item <= 0 for item in raw_weights):
            raise ServiceError("weights 必须全部为正数")
        weights_mode = "custom"
    total_weight = sum(raw_weights)
    norm_weights = [item / total_weight for item in raw_weights]
    validate_params(rebalance_days, groups, cost_bps, risk_free_rate)

    matrices = prepare_matrices(panel)
    dates: list[str] = list(matrices["dates"])
    symbols: list[str] = list(matrices["symbols"])
    frames: list[pd.DataFrame] = []
    for fid in cleaned:
        frame = compute_factor_frame(fid, matrices, financial_rows)
        frames.append(frame.reindex(index=dates, columns=symbols))
    factor_count = len(cleaned)
    min_periods = max(1, factor_count - factor_count // 3)
    if orthogonalize:
        frames = orthogonalize_factor_frames(frames, min_stocks=NEUTRALIZE_MIN_STOCKS)
    frames_by_id = {fid: frame for fid, frame in zip(cleaned, frames)}
    ic_history: list[dict[str, Any]] = []
    ic_meta_info: dict[str, Any] = {}
    if weights_mode == "ic":
        composite, ic_history, ic_meta_info = build_ic_weighted_composite(
            cleaned,
            frames_by_id,
            matrices,
            meta,
            rebalance_days=int(rebalance_days),
            groups=int(groups),
            cost_bps=float(cost_bps),
            risk_free_rate=float(risk_free_rate),
            ic_lookback_periods=ic_window,
        )
        average: dict[str, float] = {fid: 0.0 for fid in cleaned}
        if ic_history:
            for entry in ic_history:
                for item in entry["weights"]:
                    average[str(item["id"])] += float(item["weight"])
            for fid in cleaned:
                average[fid] = average[fid] / len(ic_history)
        else:
            average = {fid: 1.0 / factor_count for fid in cleaned}
        effective_weights = [average[fid] for fid in cleaned]
    else:
        composite = combine_factor_frames(frames, norm_weights, min_periods)
        effective_weights = list(norm_weights)
    if not np.isfinite(composite.to_numpy(dtype=float)).any():
        raise ServiceError("合成因子没有有效值：所选因子在该股票池/区间内缺失，或缺少 PIT 财务数据")

    max_lookback = max(int(FACTOR_BY_ID[fid].get("lookback") or 20) for fid in cleaned)
    component_names = " + ".join(FACTOR_BY_ID[fid]["name"] for fid in cleaned)
    requires_financials = any(bool(FACTOR_BY_ID[fid].get("requires_financials")) for fid in cleaned)
    component_caveats: list[str] = []
    for fid in cleaned:
        for item in FACTOR_BY_ID[fid].get("caveats") or []:
            text = str(item)
            if text not in component_caveats:
                component_caveats.append(text)
    base_formula = "z_i = 各成分因子当日横截面 rank 标准化；合成值 = Σ w_i·z_i / Σ w_i（仅计当日有效因子）"
    if orthogonalize:
        base_formula = (
            "各成分按当日横截面 rank→z 标准化；按顺序对前序已正交成分做横截面 OLS 取残差并重新标准化；"
            "合成值 = Σ w_i·z_i / Σ w_i（仅计当日有效因子）"
        )
    if weights_mode == "ic":
        base_formula = (
            f"w_i(t) = 截至信号日 T 已实现的前 {ic_window} 期成分 RankIC 均值（≥{IC_MIN_PERIODS} 期；负值截断为 0 后归一；"
            "预热期或全 ≤0 时等权）；z_i 为成分当日横截面 rank→z"
            + ("（按选择顺序先正交化取残差）" if orthogonalize else "")
            + "；合成值 = Σ w_i(t)·z_i / Σ w_i(t)（仅计当日有效因子）"
        )
    if weights_mode == "equal":
        composite_name = f"多因子合成（{factor_count} 因子等权）"
    elif weights_mode == "custom":
        composite_name = f"多因子合成（{factor_count} 因子自定义权重）"
    else:
        composite_name = f"多因子合成（{factor_count} 因子 IC 加权）"
    orth_caveat = (
        "已做顺序正交化：按成分选择顺序，后面的因子对前面已正交化成分做每日横截面 OLS 取残差（含截距，"
        f"至少 {NEUTRALIZE_MIN_STOCKS} 只共同有效股票，否则当日置空）；顺序不同结果可能略有差异，"
        "正交化只去除线性相关部分，不保证经济含义独立或提升样本外表现。"
    )
    composite_def: dict[str, Any] = {
        "id": "composite",
        "name": composite_name,
        "category": "多因子",
        "lookback": max_lookback,
        "requires_financials": requires_financials,
        "orthogonalize": bool(orthogonalize),
        "formula": base_formula,
        "summary": f"把 {factor_count} 个因子先做横截面 rank 标准化"
        + ("并按选择顺序依次正交化" if orthogonalize else "")
        + (
            f"，再按滚动已实现 RankIC（近 {ic_window} 期）动态加权合成一个得分：{component_names}。"
            if weights_mode == "ic"
            else f"，再按权重合成一个得分：{component_names}。"
        ),
        "caveats": [
            *([orth_caveat] if orthogonalize else []),
            (
                f"IC 加权口径：每个信号日 T 只用 exit_date ≤ T 的已实现成分 RankIC（与主引擎同调仓周期、共同起点），"
                f"取最近 {ic_window} 期均值并把负值截断为 0 后归一；任一成分已实现期数 < {IC_MIN_PERIODS}（预热期）"
                "或截断后合计 ≤0 时退回等权。权重随期漂移，历史 IC 不预示未来，IC 加权同样可能过拟合或失效；"
                "未做权重优化求解，同向高相关因子仍会重叠暴露。"
                if weights_mode == "ic"
                else "合成权重为等权或给定固定权重，未做优化求解；同向高相关因子等权合成会变相提高该类暴露。"
            ),
            f"缺失处理：按当日可用因子权重重归一，至少需 {min_periods} 个因子有效，否则该股票当日因子值置空；缺失可能来自停牌、回看不足或财务未公告。",
            "合成因子继承各成分因子的全部数据/样本局限；未做行业、市值中性化。",
            *component_caveats[:6],
        ],
        "data_needed": "所选成分因子的数据（量价日线；若含 EP/BP/ROE/净利增速则需 PIT 财务面板）",
    }
    dims = normalize_neutralize_dims(neutralize)
    size_exposure = build_size_exposure(matrices) if "size" in dims else None
    analysis_frame = composite
    if dims:
        analysis_frame = neutralize_factor_frame(
            composite,
            dims,
            size_exposure=size_exposure,
            industry_labels=industry_map if "industry" in dims else None,
        )
        if not np.isfinite(analysis_frame.to_numpy(dtype=float)).any():
            raise ServiceError("中性化后没有有效因子值：可用股票数不足或暴露数据缺失")
        composite_def = decorate_factor_for_neutralization(composite_def, dims)
    else:
        composite_def["neutralize"] = []
        composite_def["neutralize_label"] = None
    result = analyse_factor_values(
        analysis_frame,
        matrices,
        meta,
        composite_def,
        rebalance_days=rebalance_days,
        groups=groups,
        cost_bps=cost_bps,
        risk_free_rate=risk_free_rate,
    )
    result["params"]["neutralize"] = dims
    result["composite"] = {
        "components": [
            {
                "id": fid,
                "name": FACTOR_BY_ID[fid]["name"],
                "weight": round(weight, 6),
            }
            for fid, weight in zip(cleaned, effective_weights)
        ],
        # Unrounded inputs so an archive replay reproduces identical floats
        # (rank-based scores can tie; tiny weight drift would break ties differently).
        "raw_weights": [float(item) for item in raw_weights],
        "weights_mode": weights_mode,
        "normalization": "cross-sectional rank → z-score per date",
        "orthogonalize": bool(orthogonalize),
        "orthogonalize_order": list(cleaned) if orthogonalize else [],
        "weights_history": ic_history if weights_mode == "ic" else [],
        "ic_lookback_periods": ic_window if weights_mode == "ic" else None,
        "min_ic_periods": IC_MIN_PERIODS if weights_mode == "ic" else None,
        "weight_note": (
            "各成分权重为各调仓信号日本身权重的平均值；权重随期变化见 weights_history"
            if weights_mode == "ic"
            else None
        ),
        "min_factors": min_periods,
        "missing_policy": "按当日可用因子权重重归一；有效因子数不足时因子值置空",
    }
    if include_validation:
        trial_periods: dict[int, list[dict[str, Any]]] = {}
        for rebalance in ALLOWED_REBALANCE_DAYS:
            try:
                trial_frame = analysis_frame
                if weights_mode == "ic" and int(rebalance) != int(rebalance_days):
                    trial_frame, _trial_history, _trial_meta = build_ic_weighted_composite(
                        cleaned,
                        frames_by_id,
                        matrices,
                        meta,
                        rebalance_days=int(rebalance),
                        groups=int(groups),
                        cost_bps=float(cost_bps),
                        risk_free_rate=float(risk_free_rate),
                        ic_lookback_periods=ic_window,
                    )
                    if dims:
                        trial_frame = neutralize_factor_frame(
                            trial_frame,
                            dims,
                            size_exposure=size_exposure,
                            industry_labels=industry_map if "industry" in dims else None,
                        )
                trial = analyse_factor_values(
                    trial_frame,
                    matrices,
                    meta,
                    composite_def,
                    rebalance_days=rebalance,
                    groups=groups,
                    cost_bps=cost_bps,
                    risk_free_rate=risk_free_rate,
                )
                trial_periods[rebalance] = list(trial["periods"])
            except ServiceError:
                trial_periods[rebalance] = []
        result["validation"] = build_validation(
            trial_periods,
            dates,
            max_lookback,
            risk_free_rate=risk_free_rate,
            oos_fraction=oos_fraction,
            folds=folds,
        )
    else:
        result["validation"] = None
    return result


def compute_factor_correlation(
    panel: pd.DataFrame,
    meta: dict[str, Any],
    factor_ids: list[str],
    *,
    financial_rows: pd.DataFrame | None = None,
) -> dict[str, Any]:
    """Average cross-sectional Spearman rank correlation between factors over dates."""
    cleaned: list[str] = []
    for raw in factor_ids:
        fid = str(raw or "").strip()
        if fid not in FACTOR_BY_ID:
            raise ServiceError(f"未知因子：{fid}（可选：{', '.join(FACTOR_BY_ID)}）")
        if fid in cleaned:
            raise ServiceError(f"因子列表包含重复项：{fid}")
        cleaned.append(fid)
    if len(cleaned) < 2:
        raise ServiceError("因子相关性矩阵至少需要选择 2 个因子")
    if len(cleaned) > 10:
        raise ServiceError("因子相关性矩阵最多同时比较 10 个因子")
    matrices = prepare_matrices(panel)
    dates: list[str] = list(matrices["dates"])
    symbols: list[str] = list(matrices["symbols"])
    arrays: list[np.ndarray] = []
    for fid in cleaned:
        frame = compute_factor_frame(fid, matrices, financial_rows).reindex(
            index=dates, columns=symbols
        )
        arrays.append(frame.to_numpy(dtype=float))
    k = len(cleaned)
    corr_sum = np.zeros((k, k), dtype=float)
    corr_days = np.zeros((k, k), dtype=int)
    for row_idx in range(len(dates)):
        row_values = [arrays[i][row_idx] for i in range(k)]
        for a in range(k):
            for b in range(a + 1, k):
                va = row_values[a]
                vb = row_values[b]
                mask = np.isfinite(va) & np.isfinite(vb)
                if int(mask.sum()) < 5:
                    continue
                x = va[mask]
                y = vb[mask]
                x_rank = pd.Series(x).rank().to_numpy(dtype=float)
                y_rank = pd.Series(y).rank().to_numpy(dtype=float)
                if np.std(x_rank) <= 1e-12 or np.std(y_rank) <= 1e-12:
                    continue
                corr = float(np.corrcoef(x_rank, y_rank)[0, 1])
                if not math.isfinite(corr):
                    continue
                corr_sum[a, b] += corr
                corr_sum[b, a] += corr
                corr_days[a, b] += 1
                corr_days[b, a] += 1
    matrix: list[list[float | None]] = [[None] * k for _ in range(k)]
    pairs: list[dict[str, Any]] = []
    for a in range(k):
        matrix[a][a] = 1.0
        for b in range(k):
            if a == b:
                continue
            days = int(corr_days[a, b])
            matrix[a][b] = round(float(corr_sum[a, b] / days), 3) if days > 0 else None
            if a < b:
                pairs.append(
                    {
                        "a": cleaned[a],
                        "a_name": FACTOR_BY_ID[cleaned[a]]["name"],
                        "b": cleaned[b],
                        "b_name": FACTOR_BY_ID[cleaned[b]]["name"],
                        "corr": matrix[a][b],
                        "days": days,
                    }
                )
    valid_pairs = [item["corr"] for item in pairs if item["corr"] is not None]
    max_abs = max((abs(float(value)) for value in valid_pairs), default=None)
    high_pairs = [
        item
        for item in pairs
        if item["corr"] is not None and abs(float(item["corr"])) >= 0.7
    ]
    is_demo = bool(meta.get("is_demo"))
    caveats = [
        "相关性为每个交易日横截面 Spearman 秩相关的平均值（仅统计双方均有值且至少 5 只股票的交易日）；不是时间序列收益相关。",
        "|ρ| ≥ 0.7 的因子对存在明显暴露重叠：等权合成会被重复暴露主导，建议剔除或降低权重；负相关可能来自因子方向定义相反，而非天然对冲。",
        "秩相关只描述单调关系；相关性随股票池、区间与市场状态漂移，历史低相关不保证未来低相关；未做行业/市值中性化。",
        "矩阵是样本内描述统计，不构成投资建议；演示或抽样股票池结果仅用于流程教学。",
    ]
    if is_demo:
        caveats.insert(
            0,
            "当前为演示数据（合成行情/合成财务）：因子相关性仅用于走通界面流程，不代表任何真实市场规律。",
        )
    elif str(meta.get("size_basis", "")).startswith("sample_"):
        caveats.append("当前为抽样股票池，相关性可能与小样本噪声混杂，不代表指数整体。")
    return {
        "universe": meta.get("universe"),
        "factors": [
            {
                "id": fid,
                "name": FACTOR_BY_ID[fid]["name"],
                "category": FACTOR_BY_ID[fid]["category"],
                "requires_financials": bool(FACTOR_BY_ID[fid].get("requires_financials")),
            }
            for fid in cleaned
        ],
        "matrix": matrix,
        "pairs": pairs,
        "max_abs_corr": round(max_abs, 3) if max_abs is not None else None,
        "high_corr_pairs": high_pairs,
        "dates_count": len(dates),
        "start": dates[0] if dates else None,
        "end": dates[-1] if dates else None,
        "dataset": {
            key: meta.get(key)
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
        "caveats": caveats,
        "notes": [
            "先看对角线以外最大的 |ρ|：若 ≥ 0.7，等权合成的基本是同一类暴露；若接近 0 或为负，合成能带来增量信息。",
            "相关性高不等于因子无效，只说明它们在此股票池/区间内排序相似；可结合各因子单独的 IC 与样本外结果决定是否保留。",
        ],
        "is_demo": is_demo,
        "generated_at": iso_now(),
    }


def run_factor_analysis(
    panel: pd.DataFrame,
    meta: dict[str, Any],
    factor_id: str,
    *,
    rebalance_days: int = 20,
    groups: int = 5,
    cost_bps: float = 10.0,
    risk_free_rate: float = 0.02,
    financial_rows: pd.DataFrame | None = None,
    neutralize: list[str] | None = None,
    industry_map: dict[str, str] | None = None,
) -> dict[str, Any]:
    """Compute one factor on the panel and run the cross-sectional analysis."""
    factor = FACTOR_BY_ID.get(factor_id)
    if factor is None:
        raise ServiceError(f"未知因子：{factor_id}（可选：{', '.join(FACTOR_BY_ID)}）")
    validate_params(rebalance_days, groups, cost_bps, risk_free_rate)
    dims = normalize_neutralize_dims(neutralize)
    matrices = prepare_matrices(panel)
    factor_frame = compute_factor_frame(factor_id, matrices, financial_rows)
    effective_factor = factor
    if dims:
        factor_frame = neutralize_factor_frame(
            factor_frame,
            dims,
            size_exposure=build_size_exposure(matrices) if "size" in dims else None,
            industry_labels=industry_map if "industry" in dims else None,
        )
        effective_factor = decorate_factor_for_neutralization(factor, dims)
    result = analyse_factor_values(
        factor_frame,
        matrices,
        meta,
        effective_factor,
        rebalance_days=rebalance_days,
        groups=groups,
        cost_bps=cost_bps,
        risk_free_rate=risk_free_rate,
    )
    result["params"]["neutralize"] = dims
    return result


class FactorLabService:
    """AppServices facade: dataset loading + factor testing + endpoint metadata."""

    def __init__(self, dataset_service) -> None:
        self.datasets = dataset_service

    def overview(self) -> dict[str, Any]:
        return {
            "factors": public_factor_defs(),
            "universes": self.datasets.catalog(),
            "demo_mode": bool(self.datasets.settings.force_demo),
            "rebalance_options": list(ALLOWED_REBALANCE_DAYS),
            "methodology": [
                "信号日 T 计算因子（仅用 T 及之前数据）；T+1 开盘买入；持有 rebalance_days 个交易日后开盘卖出。",
                "股票池使用历史指数成分快照（每约 60 个交易日），在快照之间不逐日调整。",
                "每期对因子做 MAD 去极值后等权分为 G 组；RankIC 为因子秩与前向收益秩的相关系数。",
                "可选中性化：每日横截面把因子转为秩标准分后，对 log 流通市值（20 日均值）和/或证监会行业大类做 OLS 回归取残差并重新标准化；行业分类为查询日静态快照。",
                "多空 = 最高组 − 最低组；同时给出成本前（gross）与按换手计成本后（net，单边 cost_bps，买卖双边）的结果。",
            ],
            "neutralize_options": [
                {"value": [], "label": "不中性化"},
                {"value": ["size"], "label": "市值"},
                {"value": ["industry"], "label": "行业"},
                {"value": ["size", "industry"], "label": "市值+行业"},
            ],
            "notes": [
                "因子检验只描述历史样本内的横截面关系，不预测股价，也不构成投资建议。",
                "样本期短、股票少、参数多都会放大噪声；请同时看 IC 的 t 值、分组单调性、分年度、成本后与样本外验证。",
                "样本外验证会固定参数网格（调仓周期 5/10/20/60 日）并记录尝试次数：先看样本内外对比与滚动前推，再决定是否继续研究该因子。",
            ],
        }

    def _industry_map_if_needed(self, universe: str, dims: list[str]) -> dict[str, str] | None:
        if "industry" not in dims:
            return None
        try:
            industries, _record = self.datasets.ensure_industry(universe)
        except NotFoundError as exc:
            raise ServiceError(str(exc)) from exc
        return industries

    def run(
        self,
        universe: str,
        factor_id: str,
        rebalance_days: int = 20,
        groups: int = 5,
        cost_bps: float = 10.0,
        risk_free_rate: float = 0.02,
        include_validation: bool = True,
        oos_fraction: float = 0.4,
        walk_forward_folds: int = 3,
        neutralize: list[str] | None = None,
    ) -> dict[str, Any]:
        panel, meta = self.datasets.load(universe)
        factor_def = FACTOR_BY_ID.get(factor_id)
        if factor_def is None:
            raise ServiceError(f"未知因子：{factor_id}（可选：{', '.join(FACTOR_BY_ID)}）")
        dims = normalize_neutralize_dims(neutralize)
        industry_map = self._industry_map_if_needed(universe, dims)
        financial_rows = None
        financial_meta = None
        if factor_def.get("requires_financials"):
            try:
                financial_rows, financial_meta = self.datasets.load_financials(universe)
            except NotFoundError as exc:
                raise ServiceError(str(exc)) from exc
        result = run_factor_analysis(
            panel,
            meta,
            factor_id,
            rebalance_days=rebalance_days,
            groups=groups,
            cost_bps=cost_bps,
            risk_free_rate=risk_free_rate,
            financial_rows=financial_rows,
            neutralize=dims,
            industry_map=industry_map,
        )
        if financial_meta is not None:
            result["financials"] = {
                key: financial_meta.get(key)
                for key in (
                    "dataset_id",
                    "source_label",
                    "is_demo",
                    "symbols_covered",
                    "rows",
                    "built_at",
                    "caveats",
                )
            }
            result["dataset"]["financial_dataset_id"] = financial_meta.get("dataset_id")
            result["caveats"] = [
                *[str(item) for item in (financial_meta.get("caveats") or [])[:3]],
                *result["caveats"],
            ]
        if include_validation:
            result["validation"] = run_factor_validation(
                panel,
                meta,
                factor_id,
                groups=groups,
                cost_bps=cost_bps,
                risk_free_rate=risk_free_rate,
                oos_fraction=oos_fraction,
                folds=walk_forward_folds,
                financial_rows=financial_rows,
                neutralize=dims,
                industry_map=industry_map,
            )
        else:
            result["validation"] = None
        return result

    @staticmethod
    def _attach_financials(result: dict[str, Any], financial_meta: dict[str, Any] | None):
        if financial_meta is None:
            return result
        result["financials"] = {
            key: financial_meta.get(key)
            for key in (
                "dataset_id",
                "source_label",
                "is_demo",
                "symbols_covered",
                "rows",
                "built_at",
                "caveats",
            )
        }
        result["dataset"]["financial_dataset_id"] = financial_meta.get("dataset_id")
        result["caveats"] = [
            *[str(item) for item in (financial_meta.get("caveats") or [])[:3]],
            *result["caveats"],
        ]
        return result

    def _load_financials_if_needed(self, universe: str, factor_ids: list[str]):
        requires = any(
            bool(FACTOR_BY_ID[fid].get("requires_financials"))
            for fid in factor_ids
            if fid in FACTOR_BY_ID
        )
        if not requires:
            return None, None
        try:
            return self.datasets.load_financials(universe)
        except NotFoundError as exc:
            raise ServiceError(str(exc)) from exc

    def run_composite(
        self,
        universe: str,
        factor_ids: list[str],
        rebalance_days: int = 20,
        groups: int = 5,
        cost_bps: float = 10.0,
        risk_free_rate: float = 0.02,
        include_validation: bool = True,
        oos_fraction: float = 0.4,
        walk_forward_folds: int = 3,
        neutralize: list[str] | None = None,
        weights: list[float] | None = None,
        orthogonalize: bool = False,
        weight_mode: str | None = None,
        ic_lookback_periods: int = IC_LOOKBACK_DEFAULT,
    ) -> dict[str, Any]:
        panel, meta = self.datasets.load(universe)
        for fid in factor_ids:
            if fid not in FACTOR_BY_ID:
                raise ServiceError(f"未知因子：{fid}（可选：{', '.join(FACTOR_BY_ID)}）")
        dims = normalize_neutralize_dims(neutralize)
        industry_map = self._industry_map_if_needed(universe, dims)
        financial_rows, financial_meta = self._load_financials_if_needed(universe, factor_ids)
        result = run_composite_analysis(
            panel,
            meta,
            factor_ids,
            weights=weights,
            orthogonalize=bool(orthogonalize),
            weight_mode=weight_mode,
            ic_lookback_periods=int(ic_lookback_periods),
            rebalance_days=rebalance_days,
            groups=groups,
            cost_bps=cost_bps,
            risk_free_rate=risk_free_rate,
            include_validation=include_validation,
            oos_fraction=oos_fraction,
            folds=walk_forward_folds,
            financial_rows=financial_rows,
            neutralize=dims,
            industry_map=industry_map,
        )
        return self._attach_financials(result, financial_meta)

    def correlation(self, universe: str, factor_ids: list[str]) -> dict[str, Any]:
        panel, meta = self.datasets.load(universe)
        for fid in factor_ids:
            if fid not in FACTOR_BY_ID:
                raise ServiceError(f"未知因子：{fid}（可选：{', '.join(FACTOR_BY_ID)}）")
        financial_rows, financial_meta = self._load_financials_if_needed(universe, factor_ids)
        result = compute_factor_correlation(panel, meta, factor_ids, financial_rows=financial_rows)
        if financial_meta is not None:
            result["financials"] = {
                key: financial_meta.get(key)
                for key in ("dataset_id", "source_label", "is_demo", "symbols_covered", "rows", "built_at")
            }
            result["dataset"]["financial_dataset_id"] = financial_meta.get("dataset_id")
            result["caveats"] = [
                *[str(item) for item in (financial_meta.get("caveats") or [])[:2]],
                *result["caveats"],
            ]
        return result
