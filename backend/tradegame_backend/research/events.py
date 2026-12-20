"""Event study (S3-007 MVP).

Event types
- ``earnings``: PIT financial report publication dates (``pub_date`` from the
  financial panel). Event day = first trading day strictly after ``pub_date``
  (conservative assumption: reports are published after market close).
- ``limit_up`` / ``limit_down``: approximate limit-up / limit-down days from
  the research panel flags.

Method (transparent, deliberately simple):
- daily stock return from 后复权 close (forward-filled across suspensions);
- market return proxy = equal-weight average of the panel's stocks that day;
- abnormal return AR = stock return − market return;
- CAR over a window = sum of AR over relative trading days [start, end];
- events must have at least 5 trading days before and 10 after in the panel.

This is a descriptive statistic (not causal, not a trading strategy): other
news, industry moves and market-model beta are not controlled; limit-up days
are usually impossible to buy at close, so results only describe subsequent
price paths. Not investment advice.
"""

from __future__ import annotations

import bisect
import math
from typing import Any

import numpy as np
import pandas as pd

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from .factors import prepare_matrices

MAX_PRE = 5
MAX_POST = 10
RELATIVE_DAYS = list(range(-MAX_PRE, MAX_POST + 1))
WINDOWS: list[tuple[int, int]] = [(-1, 0), (0, 1), (-2, 2), (0, 5), (1, 5)]


def window_label(start: int, end: int) -> str:
    left = f"{start:+d}" if start != 0 else "0"
    right = f"{end:+d}" if end != 0 else "0"
    return f"[{left}, {right}]"


WINDOW_LABELS = [window_label(start, end) for start, end in WINDOWS]

EVENT_DEFS: list[dict[str, Any]] = [
    {
        "id": "earnings",
        "name": "财报公告（按公告日）",
        "requires_financials": True,
        "description": "事件日 = 公告日 pub_date 之后的第一个交易日（保守假设公告在收盘后披露）；仅使用数据集内 PIT 财务（profit_data 的公告日）。",
    },
    {
        "id": "limit_up",
        "name": "涨停（近似标记）",
        "requires_financials": False,
        "description": "事件日 = 日线近似涨停日（按原始涨跌幅与板块规则估算）。涨停当日往往无法买入，只统计事件后的价格路径。",
    },
    {
        "id": "limit_down",
        "name": "跌停（近似标记）",
        "requires_financials": False,
        "description": "事件日 = 日线近似跌停日。跌停当日往往无法卖出，只统计事件后的价格路径。",
    },
]
EVENT_BY_ID = {item["id"]: item for item in EVENT_DEFS}


def _stats(values: list[float]) -> dict[str, Any]:
    if not values:
        return {"n": 0, "mean": None, "median": None, "std": None, "t_stat": None, "win_rate": None}
    arr = np.asarray(values, dtype=float)
    n = len(arr)
    mean = float(arr.mean())
    median = float(np.median(arr))
    std = float(arr.std(ddof=1)) if n > 1 else 0.0
    t_stat = mean / std * math.sqrt(n) if std > 1e-12 else None
    win_rate = float(np.mean(arr > 0))
    return {
        "n": n,
        "mean": round(mean, 4),
        "median": round(median, 4),
        "std": round(std, 4),
        "t_stat": round(t_stat, 3) if t_stat is not None else None,
        "win_rate": round(win_rate, 4),
    }


def compute_event_study(
    panel: pd.DataFrame,
    meta: dict[str, Any],
    event_type: str,
    *,
    financial_rows: pd.DataFrame | None = None,
    financial_meta: dict[str, Any] | None = None,
) -> dict[str, Any]:
    definition = EVENT_BY_ID.get(event_type)
    if definition is None:
        raise ServiceError(
            "未知事件类型：" + str(event_type) + "（可选：" + " / ".join(EVENT_BY_ID) + "）"
        )
    if definition.get("requires_financials") and financial_rows is None:
        raise ServiceError("财报公告事件研究需要 PIT 财务数据；请先构建 PIT 财务数据")
    matrices = prepare_matrices(panel)
    dates: list[str] = list(matrices["dates"])
    symbols: list[str] = list(matrices["symbols"])
    n_dates = len(dates)
    col_index = {symbol: idx for idx, symbol in enumerate(symbols)}
    name_map: dict[str, str] = {}
    if "name" in panel.columns:
        try:
            name_map = (
                panel.drop_duplicates("symbol").set_index("symbol")["name"].astype(str).to_dict()
            )
        except Exception:  # noqa: BLE001
            name_map = {}

    returns = matrices["close"].pct_change().iloc[1:]
    ar_frame = returns.sub(returns.mean(axis=1), axis=0)
    ar_full = pd.DataFrame(0.0, index=matrices["close"].index, columns=symbols)
    ar_full.loc[ar_frame.index, :] = ar_frame
    ar_values = ar_full.to_numpy(dtype=float)

    events: list[dict[str, Any]] = []
    skipped_boundary = 0
    skipped_missing = 0
    if event_type == "earnings":
        assert financial_rows is not None
        work = financial_rows.copy()
        work["pub_date"] = work["pub_date"].astype(str).str.slice(0, 10)
        work["stat_date"] = work.get("stat_date", pd.Series([""] * len(work))).astype(str).str.slice(0, 10)
        work = work[work["pub_date"].str.len() == 10]
        work = work.sort_values(["symbol", "pub_date", "stat_date"]).drop_duplicates(
            ["symbol", "pub_date"], keep="last"
        )
        for row in work.itertuples(index=False):
            symbol = str(getattr(row, "symbol"))
            if symbol not in col_index:
                continue
            pub_date = str(getattr(row, "pub_date"))
            idx = bisect.bisect_right(dates, pub_date)
            if idx >= n_dates:
                skipped_boundary += 1
                continue
            is_annual = bool(getattr(row, "is_annual", False))
            yoy = getattr(row, "yoy_ni", None)
            events.append(
                {
                    "symbol": symbol,
                    "name": name_map.get(symbol, symbol),
                    "event_idx": idx,
                    "event_date": dates[idx],
                    "pub_date": pub_date,
                    "report_type": "年报" if is_annual else "季报/中报",
                    "yoy_ni": float(yoy) if yoy is not None and np.isfinite(float(yoy)) else None,
                }
            )
    else:
        flag_key = "limit_up" if event_type == "limit_up" else "limit_down"
        flag_frame = matrices[flag_key]
        for symbol in symbols:
            column = flag_frame[symbol].to_numpy(dtype=bool)
            for idx in np.flatnonzero(column):
                events.append(
                    {
                        "symbol": symbol,
                        "name": name_map.get(symbol, symbol),
                        "event_idx": int(idx),
                        "event_date": dates[int(idx)],
                        "pub_date": None,
                        "report_type": None,
                        "yoy_ni": None,
                    }
                )

    valid: list[dict[str, Any]] = []
    for event in events:
        idx = int(event["event_idx"])
        symbol = event["symbol"]
        if idx < MAX_PRE or idx + MAX_POST >= n_dates:
            skipped_boundary += 1
            continue
        col = col_index[symbol]
        ar_slice = ar_values[idx - MAX_PRE : idx + MAX_POST + 1, col]
        if not np.all(np.isfinite(ar_slice)):
            skipped_missing += 1
            continue
        cars: dict[str, float] = {}
        for (start, end), label in zip(WINDOWS, WINDOW_LABELS):
            cars[label] = float(ar_values[idx + start : idx + end + 1, col].sum())
        valid.append(
            {
                **event,
                "cars": cars,
                "timeline": [float(value) for value in ar_slice],
            }
        )

    windows_out: list[dict[str, Any]] = []
    window_stats_map: dict[str, Any] = {}
    for (start, end), label in zip(WINDOWS, WINDOW_LABELS):
        stats = _stats([item["cars"][label] for item in valid])
        window_stats_map[label] = stats
        windows_out.append(
            {
                "label": label,
                "start": start,
                "end": end,
                **stats,
                "mean_car_bps": round(stats["mean"] * 10000.0, 1) if stats["mean"] is not None else None,
            }
        )

    timeline_payload: dict[str, Any]
    if valid:
        timeline_matrix = np.asarray([item["timeline"] for item in valid], dtype=float)
        mean_ar = timeline_matrix.mean(axis=0)
        timeline_payload = {
            "relative_days": RELATIVE_DAYS,
            "mean_ar": [round(float(value), 4) for value in mean_ar],
            "mean_ar_bps": [round(float(value) * 10000.0, 1) for value in mean_ar],
            "cumulative_mean_ar": [
                round(float(value), 4) for value in np.cumsum(mean_ar)
            ],
            "counts": [len(valid)] * len(RELATIVE_DAYS),
        }
    else:
        timeline_payload = {
            "relative_days": RELATIVE_DAYS,
            "mean_ar": [],
            "mean_ar_bps": [],
            "cumulative_mean_ar": [],
            "counts": [],
        }

    by_year: list[dict[str, Any]] = []
    if valid:
        years = sorted({item["event_date"][:4] for item in valid})
        for year in years:
            subset = [item for item in valid if item["event_date"][:4] == year]
            by_year.append(
                {
                    "year": year,
                    "events": len(subset),
                    "windows": {
                        label: _stats([item["cars"][label] for item in subset])
                        for label in WINDOW_LABELS
                    },
                }
            )

    by_group: list[dict[str, Any]] = []
    if event_type == "earnings" and valid:
        for group in ("年报", "季报/中报"):
            subset = [item for item in valid if item["report_type"] == group]
            if not subset:
                continue
            by_group.append(
                {
                    "group": group,
                    "events": len(subset),
                    "windows": {
                        label: _stats([item["cars"][label] for item in subset])
                        for label in WINDOW_LABELS
                    },
                }
            )

    sample_events = [
        {
            "symbol": item["symbol"],
            "name": item["name"],
            "event_date": item["event_date"],
            "pub_date": item["pub_date"],
            "report_type": item["report_type"],
            "yoy_ni": item["yoy_ni"],
            "cars": {key: round(value, 4) for key, value in item["cars"].items()},
        }
        for item in sorted(valid, key=lambda entry: entry["event_date"], reverse=True)[:30]
    ]

    is_demo = bool(meta.get("is_demo")) or bool((financial_meta or {}).get("is_demo"))
    caveats: list[str] = [
        "事件研究是历史描述性统计，不是因果推断，也不是交易策略；同期大盘波动、行业事件与其他公告都会混入异常收益。",
        "异常收益 AR = 个股日收益（后复权收盘价，停牌日按前值填充收益 0）− 股票池当日等权平均收益；这是简化的市场调整，未用估计窗估计 Beta/多因子模型。",
        "事件日必须位于数据集区间内且前后至少各 5 / 10 个交易日，边界外事件已跳过（见 skipped_boundary）；样本期较短时事件数有限。",
        "同一交易日多只股票可能同时发生事件（尤其财报季/涨停潮），事件间横截面相关会使 t 值偏乐观；t 值仅为大样本近似，|t| < 1.96 时与 0 无法区分。",
        "事件研究只用于学习与研究，不构成投资建议；不预测股价，也不能单独作为买卖依据。",
    ]
    if event_type == "earnings":
        caveats.append(
            "财报公告日来自 BaoStock pubDate（只有日期无披露时刻）：事件日取 pub_date 之后第一个交易日（保守假设盘后披露）；若实际在盘前/盘中披露，价格反应可能发生在 pub_date 当日，CAR 会被错位。"
        )
        caveats.append(
            "仅使用已构建 PIT 财务中的数据；同一公司同一公告日的多条报告记录只保留一条；业绩预告/快讯不在事件集中。"
        )
    else:
        caveats.append(
            "涨停/跌停为近似标记（按原始涨跌幅与板块规则：主板 10%、创业板/科创板 20%、ST 5%），未识别新股无涨跌幅限制等特殊情形；涨停当日通常买不到、跌停当日卖不出，因此统计只描述后续价格路径，不代表可实现的交易收益。"
        )
        caveats.append(
            "重要：包含事件日 0 的窗口（[-1, 0]、[0, +1]、[-2, +2]、[0, +5]）会机械地包含涨跌停当天的涨跌幅（涨停约 +10%/20%、跌停约 −10%/−20%），其均值主要反映事件日幅度与短期延续，不能当作可交易超额收益；判断事件后走势应看 [+1, +5] 窗口与时间线上 +1 及以后的相对日。"
        )
    if is_demo:
        caveats.insert(
            0,
            "当前为演示数据（合成行情与合成财务公告日）：事件研究结果仅用于走通流程，不代表任何真实市场规律。",
        )
    if meta.get("size_basis", "").startswith("sample_"):
        caveats.append("当前股票池为抽样股票池，不代表指数整体；事件数量少时均值极易受个别样本影响。")

    notes = [
        "读法：先看事件数与窗口均值/中位数是否同号、胜率是否明显偏离 50%、t 值是否 |t| ≥ 1.96，再看时间线（相对日 −5 到 +10 的平均异常收益）是否有提前反应或衰减。",
        "若 CAR 在事件日前已大幅漂移，要怀疑信息提前泄露、事件日错位或同期趋势；若仅事件日跳升后回落，则需谨慎解读为“反应过度/不足”。",
        "单区间单事件类型的结果不能作为买卖依据；可切换事件类型、年报/季报分组、分年度结果做稳健性对照。",
    ]

    dataset_summary = {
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
    }
    financials_summary = None
    if financial_meta is not None:
        financials_summary = {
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
        if financial_meta.get("dataset_id"):
            dataset_summary["financial_dataset_id"] = financial_meta.get("dataset_id")

    return {
        "event": dict(definition),
        "params": {
            "universe": meta.get("universe"),
            "event_type": event_type,
            "max_pre": MAX_PRE,
            "max_post": MAX_POST,
            "windows": WINDOW_LABELS,
        },
        "dataset": dataset_summary,
        "financials": financials_summary,
        "n_events": len(valid),
        "n_candidates": len(events),
        "skipped_boundary": skipped_boundary,
        "skipped_missing": skipped_missing,
        "relative_days": RELATIVE_DAYS,
        "windows": windows_out,
        "window_map": window_stats_map,
        "timeline": timeline_payload,
        "by_year": by_year,
        "by_group": by_group,
        "events_sample": sample_events,
        "caveats": caveats,
        "notes": notes,
        "is_demo": is_demo,
        "generated_at": iso_now(),
    }


class EventStudyService:
    def __init__(self, datasets) -> None:
        self.datasets = datasets

    def catalog(self) -> dict[str, Any]:
        demo_mode = bool(self.datasets.settings.force_demo)
        return {
            "event_types": [dict(item) for item in EVENT_DEFS],
            "windows": [window_label(start, end) for start, end in WINDOWS],
            "max_pre": MAX_PRE,
            "max_post": MAX_POST,
            "datasets": self.datasets.catalog(),
            "demo_mode": demo_mode,
            "notes": [
                "事件研究统计事件窗内的平均异常收益（AR）与累计异常收益（CAR），用于检验“某类事件前后价格是否有系统性反应”。",
                "财报公告使用 PIT 财务的公告日（pub_date），事件日取公告日之后第一个交易日；涨停/跌停使用日线近似标记。",
                "这是历史描述性统计，不构成因果推断或投资建议；样本少、事件重叠、事件日错位都会让结论不可靠。",
            ],
        }

    def run(self, universe: str, event_type: str = "earnings") -> dict[str, Any]:
        key = (universe or "").strip()
        definition = EVENT_BY_ID.get((event_type or "").strip())
        if definition is None:
            raise ServiceError(
                "未知事件类型：" + str(event_type) + "（可选：" + " / ".join(EVENT_BY_ID) + "）"
            )
        panel, meta = self.datasets.load(key)
        financial_rows = None
        financial_meta = None
        if definition.get("requires_financials"):
            try:
                financial_rows, financial_meta = self.datasets.load_financials(key)
            except NotFoundError as exc:
                raise ServiceError(str(exc)) from exc
        return compute_event_study(
            panel,
            meta,
            event_type,
            financial_rows=financial_rows,
            financial_meta=financial_meta,
        )
