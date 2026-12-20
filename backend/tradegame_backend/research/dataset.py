"""Research dataset builder (S3-001 MVP).

Builds a daily panel of A-share stocks for a stock-pool definition:

    universe ∈ {hs300, zz500, hs300_sample, demo}

* universe membership comes from BaoStock historical index-constituent queries
  at rolling snapshots (every ``SNAPSHOT_STEP`` trading days), so a stock only
  enters the panel while it is (approximately) a member;
* prices are 后复权 (hfq) daily bars + turnover/amount/status/isST, with
  suspended days kept/reindexed so tradability can be checked explicitly;
* ``limit_up`` / ``limit_down`` are approximations from raw pctChg and board
  rules (main 10%, ChiNext/STAR 20%, ST 5%; new-listing no-limit days ignored);
* force_demo mode builds a clearly labelled synthetic panel from local stocks
  (no network) so tests and the UI can walk the whole flow offline.

Bulk financial (PIT) ingestion is intentionally NOT part of this MVP build:
the BaoStock quarterly fields were probed and look viable, but downloading
four statements × quarters × hundreds of symbols is too slow to run inside a
dataset build. Price/volume factors are supported first; fundamentals-based
factors wait for a dedicated PIT snapshot job.
"""

from __future__ import annotations

import json
import math
import threading
import time
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Callable

import numpy as np
import pandas as pd

from ..catalog import list_instruments
from ..errors import NotFoundError, ServiceError
from ..providers import BaostockProvider, NoDataError, iso_now

SNAPSHOT_STEP = 60
PRICE_ADJUST = "hfq"
PANEL_COLUMNS = [
    "date",
    "symbol",
    "code",
    "name",
    "open",
    "high",
    "low",
    "close",
    "preclose",
    "volume",
    "amount",
    "turn",
    "pct_chg",
    "trade_status",
    "is_st",
    "limit_up",
    "limit_down",
]
BASE_COLUMNS = [column for column in PANEL_COLUMNS if column not in {"limit_up", "limit_down"}]

UNIVERSES: dict[str, dict[str, Any]] = {
    "hs300": {
        "id": "hs300",
        "label": "沪深300（历史成分）",
        "index": "hs300",
        "sample_size": None,
        "description": "按沪深300历史成分快照（每约60个交易日）构建；覆盖区间内曾入选的成分股。",
        "estimated_stocks": 300,
    },
    "zz500": {
        "id": "zz500",
        "label": "中证500（历史成分）",
        "index": "zz500",
        "sample_size": None,
        "description": "按中证500历史成分快照构建；首次下载约 500 只，耗时较长。",
        "estimated_stocks": 500,
    },
    "hs300_sample": {
        "id": "hs300_sample",
        "label": "沪深300抽样30只（快速体验）",
        "index": "hs300",
        "sample_size": 30,
        "description": "从沪深300历史成分并集中等距抽取 30 只，用于快速体验因子检验流程；不代表指数整体。",
        "estimated_stocks": 30,
    },
    "demo": {
        "id": "demo",
        "label": "演示股票池（合成数据）",
        "index": None,
        "sample_size": None,
        "description": "由本地目录中的 A 股代码合成随机行情，仅用于离线走通流程，不代表真实股票或规律。",
        "estimated_stocks": 12,
    },
}


def _limit_threshold(code: str, is_st: int) -> float:
    if is_st:
        return 5.0
    if str(code).startswith(("300", "301", "688", "689")):
        return 20.0
    return 10.0


def _flag_limits(frame: pd.DataFrame) -> pd.DataFrame:
    """Add approximate limit-up/down flags from raw pct_chg + board rules."""
    out = frame.copy()
    thresholds = [
        _limit_threshold(str(code), int(st or 0))
        for code, st in zip(out.get("code", []), out.get("is_st", []))
    ]
    threshold = pd.Series(thresholds, index=out.index, dtype=float)
    pct = pd.to_numeric(out["pct_chg"], errors="coerce").fillna(0.0)
    suspended = (
        (pd.to_numeric(out["trade_status"], errors="coerce").fillna(0) != 1)
        | (pd.to_numeric(out["volume"], errors="coerce").fillna(0) <= 0)
        | out["close"].isna()
    )
    out["limit_up"] = (~suspended) & (pct >= threshold - 0.25)
    out["limit_down"] = (~suspended) & (pct <= -threshold + 0.25)
    return out


class ResearchDatasetService:
    def __init__(self, settings, baostock: BaostockProvider) -> None:
        self.settings = settings
        self.baostock = baostock
        self.root = Path(settings.data_dir) / "research"
        self.panels_dir = self.root / "panels"
        self.constituents_dir = self.root / "constituents"
        self.financials_dir = self.root / "financials"
        self.panels_dir.mkdir(parents=True, exist_ok=True)
        self.constituents_dir.mkdir(parents=True, exist_ok=True)
        self.financials_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._status: dict[str, dict[str, Any]] = {}
        self._builders: dict[str, threading.Thread] = {}
        self._cache: dict[str, tuple[str, pd.DataFrame, dict[str, Any]]] = {}
        self._fin_status: dict[str, dict[str, Any]] = {}
        self._fin_builders: dict[str, threading.Thread] = {}
        self._fin_cache: dict[str, tuple[str, pd.DataFrame, dict[str, Any]]] = {}

    # ------------------------------------------------------------------ paths
    def _meta_path(self, universe: str) -> Path:
        return self.root / f"meta_{universe}.json"

    def _panel_path(self, universe: str) -> Path:
        return self.panels_dir / f"panel_{universe}.parquet"

    @staticmethod
    def _validate_universe(universe: str) -> dict[str, Any]:
        key = (universe or "").strip()
        if key not in UNIVERSES:
            raise ServiceError(
                "未知股票池：" + key + "（可选：" + " / ".join(UNIVERSES) + "）"
            )
        return UNIVERSES[key]

    # ---------------------------------------------------------------- catalog
    def catalog(self) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for spec in UNIVERSES.values():
            meta = self.get_meta(spec["id"])
            items.append(
                {
                    **spec,
                    "demo_only": spec["id"] == "demo",
                    "built": meta is not None,
                    "meta": meta,
                }
            )
        return items

    def get_meta(self, universe: str) -> dict[str, Any] | None:
        path = self._meta_path(universe)
        if not path.exists():
            return None
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            return meta if isinstance(meta, dict) else None
        except Exception:  # noqa: BLE001
            return None

    # ----------------------------------------------------------------- status
    def status(self, universe: str) -> dict[str, Any]:
        key = (universe or "").strip()
        self._validate_universe(key)
        with self._lock:
            current = self._status.get(key)
            if current is not None and current.get("state") == "building":
                return dict(current)
        meta = self.get_meta(key)
        if meta is not None and self._panel_path(key).exists():
            return {
                "universe": key,
                "state": "ready",
                "progress": int(meta.get("actual_size") or 0),
                "total": int(meta.get("actual_size") or 0),
                "message": "数据集已就绪",
                "meta": meta,
            }
        if current is not None:
            return dict(current)
        return {
            "universe": key,
            "state": "idle",
            "progress": 0,
            "total": 0,
            "message": "尚未构建数据集",
            "meta": None,
        }

    def start_build(self, universe: str, years: int = 2) -> dict[str, Any]:
        key = (universe or "").strip()
        spec = self._validate_universe(key)
        years = max(1, min(int(years or 2), 5))
        with self._lock:
            current = self._status.get(key)
            if current is not None and current.get("state") == "building":
                return dict(current)
            self._status[key] = {
                "universe": key,
                "state": "building",
                "progress": 0,
                "total": 0,
                "message": "准备构建…",
                "started_at": iso_now(),
                "meta": None,
            }
            if self.settings.force_demo:
                # Demo build is instant (synthetic); run inline for deterministic tests.
                try:
                    panel, meta = self._build_demo(key, spec, years, lambda *_: None)
                    self._save(key, panel, meta)
                    ready = {
                        "universe": key,
                        "state": "ready",
                        "progress": len(panel),
                        "total": len(panel),
                        "message": "演示数据集已生成（合成行情）",
                        "meta": meta,
                    }
                    self._status[key] = ready
                    return dict(ready)
                except Exception as exc:  # noqa: BLE001
                    failed = {
                        "universe": key,
                        "state": "error",
                        "progress": 0,
                        "total": 0,
                        "message": str(exc),
                        "meta": None,
                    }
                    self._status[key] = failed
                    return dict(failed)
            thread = threading.Thread(
                target=self._build_job, args=(key, spec, years), daemon=True, name=f"research-{key}"
            )
            self._builders[key] = thread
            thread.start()
            return dict(self._status[key])

    def _build_job(self, key: str, spec: dict[str, Any], years: int) -> None:
        def report(done: int, total: int, message: str) -> None:
            with self._lock:
                self._status[key] = {
                    **self._status.get(key, {}),
                    "universe": key,
                    "state": "building",
                    "progress": int(done),
                    "total": int(total),
                    "message": message,
                }

        try:
            panel, meta = self._build_real(key, spec, years, report)
            self._save(key, panel, meta)
            with self._lock:
                self._status[key] = {
                    "universe": key,
                    "state": "ready",
                    "progress": int(meta["actual_size"]),
                    "total": int(meta["actual_size"]),
                    "message": "数据集已构建",
                    "meta": meta,
                }
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._status[key] = {
                    "universe": key,
                    "state": "error",
                    "progress": 0,
                    "total": 0,
                    "message": str(exc),
                    "meta": None,
                }

    # ------------------------------------------------------------------ build
    def _save(self, key: str, panel: pd.DataFrame, meta: dict[str, Any]) -> None:
        panel_path = self._panel_path(key)
        tmp_panel = panel_path.with_suffix(".parquet.tmp")
        panel.reset_index(drop=True).to_parquet(tmp_panel, index=False)
        tmp_panel.replace(panel_path)
        meta_path = self._meta_path(key)
        tmp_meta = meta_path.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_meta.replace(meta_path)
        with self._lock:
            self._cache.pop(key, None)

    def _snapshot_cache_path(self, index: str, day: str) -> Path:
        return self.constituents_dir / f"{index}_{day}.json"

    def _get_constituents(self, index: str, day: str) -> list[dict[str, str]]:
        path = self._snapshot_cache_path(index, day)
        if path.exists():
            try:
                cached = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(cached, list):
                    return cached
            except Exception:  # noqa: BLE001
                pass
        rows = self.baostock.query_index_constituents(index, day)
        clean = [
            {"code": str(row["code"]), "name": str(row.get("name") or row["code"])}
            for row in rows
            if str(row.get("code") or "").startswith(("sh.", "sz."))
            and len(str(row.get("code"))) == 9
            and str(row.get("code"))[3:].isdigit()
        ]
        path.write_text(json.dumps(clean, ensure_ascii=False), encoding="utf-8")
        return clean

    def _build_real(
        self,
        key: str,
        spec: dict[str, Any],
        years: int,
        report: Callable[[int, int, str], None],
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        index = spec.get("index")
        if not index:
            raise ServiceError("演示股票池仅在演示模式（force_demo）下可用，请选择 hs300 / zz500 / hs300_sample")
        end_day = date.today()
        start_day = end_day - timedelta(days=int(years * 365 + 15))
        report(0, 0, "读取交易日历…")
        trade_dates = self.baostock.query_trade_dates(start_day.isoformat(), end_day.isoformat())
        if len(trade_dates) < 150:
            raise ServiceError(f"区间内交易日不足（{len(trade_dates)} 天），请增大 years 或检查交易日历")
        # Keep about `years` of trading days ending at the latest trading date.
        target_days = min(len(trade_dates), int(years * 252) + 5)
        trade_dates = trade_dates[-target_days:]
        start, end = trade_dates[0], trade_dates[-1]
        snapshot_indices = list(range(0, len(trade_dates), SNAPSHOT_STEP))
        if snapshot_indices[-1] != len(trade_dates) - 1:
            snapshot_indices.append(len(trade_dates) - 1)
        snapshot_dates = [trade_dates[i] for i in snapshot_indices]

        membership_all: dict[str, list[str]] = {}
        name_map: dict[str, str] = {}
        for snap_day in snapshot_dates:
            report(0, 0, f"读取 {spec['label']} 成分快照 {snap_day}…")
            members = self._get_constituents(index, snap_day)
            syms = [row["code"] for row in members]
            membership_all[snap_day] = syms
            for row in members:
                name_map[row["code"]] = row["name"]

        union = sorted({sym for members in membership_all.values() for sym in members})
        if not union:
            raise ServiceError("未获取到任何指数成分，可能是 BaoStock 接口不可用或所选区间无成分快照")
        full_union_size = len(union)
        size_basis = "full"
        if spec.get("sample_size"):
            size_basis = f"sample_{int(spec['sample_size'])}"
            count = min(int(spec["sample_size"]), len(union))
            picks = np.unique(np.round(np.linspace(0, len(union) - 1, count)).astype(int))
            chosen = {union[int(i)] for i in picks}
            union = sorted(chosen)
            membership_all = {
                day: [sym for sym in members if sym in chosen]
                for day, members in membership_all.items()
            }

        selected_count = len(union)
        report(0, selected_count, f"下载 {selected_count} 只成分股后复权日线（约需 1–3 分钟，可离开页面稍后回来）…")
        frames: list[pd.DataFrame] = []
        skipped: list[dict[str, str]] = []
        for idx, symbol in enumerate(union, start=1):
            try:
                raw = self.baostock.get_research_daily(symbol, start, end)
                if raw.empty:
                    raise NoDataError("无数据")
            except Exception as exc:  # noqa: BLE001 - one bad symbol must not kill the pool
                skipped.append({"symbol": symbol, "reason": str(exc)[:100]})
                if idx % 5 == 0 or idx == selected_count:
                    report(idx, selected_count, f"下载日线 {idx}/{selected_count}…")
                continue
            raw = raw.copy()
            raw["date"] = raw["date"].astype(str)
            raw["symbol"] = symbol
            raw["code"] = symbol.split(".")[-1]
            raw["name"] = name_map.get(symbol, raw["code"])
            raw = raw.set_index("date").reindex(trade_dates)
            raw["symbol"] = symbol
            raw["code"] = symbol.split(".")[-1]
            raw["name"] = name_map.get(symbol, raw["code"])
            raw["volume"] = pd.to_numeric(raw["volume"], errors="coerce").fillna(0.0)
            raw["amount"] = pd.to_numeric(raw["amount"], errors="coerce").fillna(0.0)
            raw["pct_chg"] = pd.to_numeric(raw["pct_chg"], errors="coerce").fillna(0.0)
            raw["trade_status"] = (
                pd.to_numeric(raw["trade_status"], errors="coerce").fillna(0).astype(int)
            )
            raw["is_st"] = pd.to_numeric(raw["is_st"], errors="coerce").ffill().fillna(0).astype(int)
            for col in ("open", "high", "low", "close", "preclose", "turn"):
                raw[col] = pd.to_numeric(raw[col], errors="coerce")
            # If the vendor did not return suspended rows, trade_status is 0 and prices NaN above.
            raw = raw.reset_index().rename(columns={"index": "date"})
            frames.append(raw[BASE_COLUMNS])
            if idx % 5 == 0 or idx == selected_count:
                report(idx, selected_count, f"下载日线 {idx}/{selected_count}…")

        if not frames:
            raise ServiceError("所有成分股日线下载均失败，无法构建研究面板")
        panel = pd.concat(frames, ignore_index=True)
        panel = _flag_limits(panel)
        panel = panel[PANEL_COLUMNS]
        panel = panel.sort_values(["date", "symbol"]).reset_index(drop=True)

        actual_symbols = sorted(panel["symbol"].unique())
        membership_sorted = {
            day: sorted(sym for sym in members if sym in set(actual_symbols))
            for day, members in membership_all.items()
        }
        membership_sorted = {day: members for day, members in membership_sorted.items() if members}
        meta: dict[str, Any] = {
            "dataset_id": f"{key}:{index}:{years}y:{start}~{end}:{len(actual_symbols)}",
            "universe": key,
            "universe_label": spec["label"],
            "index": index,
            "years": years,
            "start": start,
            "end": end,
            "trade_days": len(trade_dates),
            "requested_size": selected_count,
            "actual_size": len(actual_symbols),
            "full_union_size": full_union_size,
            "size_basis": size_basis,
            "skipped": skipped[:50],
            "skipped_count": len(skipped),
            "snapshots": [
                {"date": day, "count": len(members)} for day, members in membership_sorted.items()
            ],
            "membership": membership_sorted,
            "snapshot_step_days": SNAPSHOT_STEP,
            "price_adjust": PRICE_ADJUST,
            "source": "baostock",
            "source_label": "BaoStock（后复权日线 + 历史指数成分快照）",
            "is_demo": False,
            "built_at": iso_now(),
            "caveats": [
                "股票池按历史指数成分快照（每约60个交易日）近似；两次快照之间的调整未逐日反映。",
                "价格为后复权日线（含分红送转再投近似）；停牌日由交易日历补齐并标记为不可交易。",
                "涨跌停为近似标记：按原始涨跌幅与板块规则（主板10%、创业板/科创板20%、ST 5%）；未识别新股上市初期无涨跌幅限制等特殊情形。",
                "未纳入退市/暂停上市后完全消失的极端样本，仍可能存在残余幸存者偏差。",
                "历史财务（PIT）与行业分类按需单独构建并缓存（行业为查询日快照，非历史时点分类）；不含交易成本以外的冲击成本与容量约束。",
            ],
        }
        return panel, meta

    def _build_demo(
        self,
        key: str,
        spec: dict[str, Any],
        years: int,
        report: Callable[[int, int, str], None],
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        stocks = [item for item in list_instruments() if item["type"] == "stock"]
        if not stocks:
            stocks = [
                {"symbol": "sh.600519", "code": "600519", "name": "贵州茅台"},
                {"symbol": "sz.000858", "code": "000858", "name": "五粮液"},
                {"symbol": "sz.300750", "code": "300750", "name": "宁德时代"},
            ]
        years = max(1, min(int(years or 2), 3))
        dates = pd.bdate_range(end=pd.Timestamp(date.today()), periods=int(252 * years) + 1)
        date_list = [d.strftime("%Y-%m-%d") for d in dates]
        n_days = len(date_list)
        market_rng = np.random.default_rng(20261220)
        market_returns = market_rng.normal(0.0002, 0.011, n_days)
        frames: list[pd.DataFrame] = []
        for idx, inst in enumerate(stocks):
            sym = inst["symbol"]
            code = inst["code"]
            name = inst["name"]
            rng = np.random.default_rng(7000 + idx * 97)
            beta = float(rng.uniform(0.55, 1.35))
            idio_vol = float(rng.uniform(0.010, 0.022))
            drift = float(rng.normal(0.0, 0.0002))
            returns = drift + beta * market_returns + rng.normal(0.0, idio_vol, n_days)
            start_price = float(rng.uniform(8.0, 90.0))
            closes = start_price * np.cumprod(1.0 + returns)
            gaps = rng.normal(0.0, 0.0035, n_days)
            opens = np.concatenate([[closes[0]], closes[:-1]]) * (1.0 + gaps)
            highs = np.maximum(opens, closes) * (1.0 + rng.uniform(0.0, 0.012, n_days))
            lows = np.minimum(opens, closes) * (1.0 - rng.uniform(0.0, 0.012, n_days))
            vol_base = float(rng.uniform(8e6, 8e7))
            volume = vol_base * rng.uniform(0.5, 1.8, n_days)
            amounts = volume * closes
            turns = rng.uniform(0.3, 6.0, n_days)
            frame = pd.DataFrame(
                {
                    "date": date_list,
                    "symbol": sym,
                    "code": code,
                    "name": name,
                    "open": np.round(opens, 3),
                    "high": np.round(highs, 3),
                    "low": np.round(lows, 3),
                    "close": np.round(closes, 3),
                    "preclose": np.round(np.concatenate([[closes[0] / (1.0 + returns[0])], closes[:-1]]), 3),
                    "volume": np.round(volume, 0),
                    "amount": np.round(amounts, 2),
                    "turn": np.round(turns, 3),
                    "pct_chg": np.round(returns * 100.0, 3),
                    "trade_status": 1,
                    "is_st": 0,
                }
            )
            frames.append(frame)
            report(idx + 1, len(stocks), f"生成演示面板 {idx + 1}/{len(stocks)}…")
        panel = pd.concat(frames, ignore_index=True)
        panel = _flag_limits(panel)[PANEL_COLUMNS]
        panel = panel.sort_values(["date", "symbol"]).reset_index(drop=True)
        snapshot_dates = [date_list[i] for i in list(range(0, n_days, SNAPSHOT_STEP))]
        if snapshot_dates[-1] != date_list[-1]:
            snapshot_dates.append(date_list[-1])
        symbols = [item["symbol"] for item in stocks]
        membership = {day: list(symbols) for day in snapshot_dates}
        meta: dict[str, Any] = {
            "dataset_id": f"demo:{key}:{years}y:{date_list[0]}~{date_list[-1]}:{len(symbols)}",
            "universe": key,
            "universe_label": "演示股票池（合成数据）" if key == "demo" else f"演示模式：{spec['label']}",
            "index": None,
            "years": years,
            "start": date_list[0],
            "end": date_list[-1],
            "trade_days": n_days,
            "requested_size": len(symbols),
            "actual_size": len(symbols),
            "full_union_size": len(symbols),
            "size_basis": "demo",
            "skipped": [],
            "skipped_count": 0,
            "snapshots": [{"date": day, "count": len(symbols)} for day in snapshot_dates],
            "membership": membership,
            "snapshot_step_days": SNAPSHOT_STEP,
            "price_adjust": PRICE_ADJUST,
            "source": "demo",
            "source_label": "演示数据（合成研究面板）",
            "is_demo": True,
            "built_at": iso_now(),
            "caveats": [
                "演示面板由程序按市场因子 + 个股噪声合成，仅用于走通界面与流程，不代表任何真实股票或收益规律。",
                "演示数据下因子 IC 接近 0 属正常现象；不得据此判断任何因子有效或无效。",
                "价格、换手、成交额与指数成分均为合成值，不是真实历史数据。",
                "行业中性化使用演示合成行业标签；PIT 财务为合成演示数据。",
            ],
        }
        return panel, meta

    # ------------------------------------------------------------------- load
    def load(self, universe: str) -> tuple[pd.DataFrame, dict[str, Any]]:
        key = (universe or "").strip()
        self._validate_universe(key)
        meta = self.get_meta(key)
        panel_path = self._panel_path(key)
        if meta is None or not panel_path.exists():
            raise NotFoundError(f"研究数据集尚未构建：{key}，请先点击「构建数据集」")
        version = str(meta.get("built_at") or "")
        cached = self._cache.get(key)
        if cached is not None and cached[0] == version:
            return cached[1], cached[2]
        panel = pd.read_parquet(panel_path)
        self._cache[key] = (version, panel, meta)
        return panel, meta

    # ---------------------------------------------------- industry snapshot
    def _industry_path(self, universe: str) -> Path:
        return self.root / f"industry_{universe}.json"

    def get_industry_record(self, universe: str) -> dict[str, Any] | None:
        path = self._industry_path(universe)
        if not path.exists():
            return None
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
        return record if isinstance(record, dict) else None

    def ensure_industry(self, universe: str) -> tuple[dict[str, str], dict[str, Any]]:
        """Industry classification per panel symbol (cached JSON; built lazily).

        Real universes query BaoStock ``query_stock_industry`` (证监会行业分类,
        snapshot at query date — not a historical point-in-time classification).
        Demo universes assign deterministic synthetic industries.
        """
        key = (universe or "").strip()
        self._validate_universe(key)
        meta = self.get_meta(key)
        panel_path = self._panel_path(key)
        if meta is None or not panel_path.exists():
            raise NotFoundError(f"研究数据集尚未构建：{key}，请先点击「构建数据集」")
        record = self.get_industry_record(key)
        if record and isinstance(record.get("industries"), dict) and record["industries"]:
            return {str(k): str(v) for k, v in record["industries"].items()}, record
        symbols = sorted(
            pd.read_parquet(panel_path, columns=["symbol"])["symbol"].astype(str).unique()
        )
        is_demo = bool(meta.get("is_demo")) or bool(self.settings.force_demo)
        if is_demo:
            names = [
                "演示行业-金融",
                "演示行业-电子",
                "演示行业-医药",
                "演示行业-食品饮料",
                "演示行业-电力设备",
                "演示行业-计算机",
            ]
            industries = {sym: names[idx % len(names)] for idx, sym in enumerate(symbols)}
            record: dict[str, Any] = {
                "universe": key,
                "source": "demo",
                "source_label": "演示数据（合成行业分类）",
                "classification": "合成行业（演示）",
                "is_demo": True,
                "fetched_at": iso_now(),
                "industries": industries,
                "missing": [],
                "caveats": [
                    "行业分类为演示数据合成的类别标签，仅用于走通行业中性化流程，不代表真实行业归属。"
                ],
            }
        else:
            industries = {}
            details: dict[str, dict[str, Any]] = {}
            missing: list[str] = []
            for sym in symbols:
                try:
                    row = self.baostock.query_stock_industry(sym)
                except Exception:  # noqa: BLE001 - one failed symbol should not kill the map
                    row = None
                industry = str((row or {}).get("industry") or "").strip()
                if industry:
                    industries[sym] = industry
                    details[sym] = {
                        "name": str((row or {}).get("code_name") or ""),
                        "classification": str((row or {}).get("industryClassification") or ""),
                        "update_date": str((row or {}).get("updateDate") or ""),
                    }
                else:
                    missing.append(sym)
            if not industries:
                raise ServiceError("未能获取行业分类数据（BaoStock query_stock_industry 无返回），请稍后重试")
            record = {
                "universe": key,
                "source": "baostock",
                "source_label": "BaoStock（证监会行业分类，查询日快照）",
                "classification": "证监会行业分类",
                "is_demo": False,
                "fetched_at": iso_now(),
                "industries": industries,
                "details": details,
                "missing": missing,
                "caveats": [
                    "行业分类来自 BaoStock query_stock_industry 的当前快照（证监会行业大类），并非历史时点分类；样本期内行业变更未被反映。",
                    "行业中性化回归中，当日少于 2 只股票的行业类别会并入“其他”；至少 10 只股票才做回归。",
                ],
            }
        path = self._industry_path(key)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(path)
        return industries, record

    # ------------------------------------------------------- PIT financials
    def _fin_meta_path(self, universe: str) -> Path:
        return self.root / f"fin_meta_{universe}.json"

    def _fin_panel_path(self, universe: str) -> Path:
        return self.financials_dir / f"financials_{universe}.parquet"

    def get_financial_meta(self, universe: str) -> dict[str, Any] | None:
        path = self._fin_meta_path(universe)
        if not path.exists():
            return None
        try:
            meta = json.loads(path.read_text(encoding="utf-8"))
            return meta if isinstance(meta, dict) else None
        except Exception:  # noqa: BLE001
            return None

    def financial_status(self, universe: str) -> dict[str, Any]:
        key = (universe or "").strip()
        self._validate_universe(key)
        with self._lock:
            current = self._fin_status.get(key)
            if current is not None and current.get("state") == "building":
                return dict(current)
        meta = self.get_financial_meta(key)
        if meta is not None and self._fin_panel_path(key).exists():
            return {
                "universe": key,
                "state": "ready",
                "progress": int(meta.get("symbols_covered") or 0),
                "total": int(meta.get("symbols_total") or 0),
                "message": "PIT 财务数据已就绪",
                "meta": meta,
            }
        if current is not None:
            return dict(current)
        return {
            "universe": key,
            "state": "idle",
            "progress": 0,
            "total": 0,
            "message": "尚未构建 PIT 财务数据",
            "meta": None,
        }

    def start_financial_build(self, universe: str) -> dict[str, Any]:
        key = (universe or "").strip()
        self._validate_universe(key)
        panel_meta = self.get_meta(key)
        if panel_meta is None or not self._panel_path(key).exists():
            raise ServiceError("请先构建研究数据集（价格面板），再构建 PIT 财务数据")
        with self._lock:
            current = self._fin_status.get(key)
            if current is not None and current.get("state") == "building":
                return dict(current)
            self._fin_status[key] = {
                "universe": key,
                "state": "building",
                "progress": 0,
                "total": 0,
                "message": "准备构建 PIT 财务数据…",
                "started_at": iso_now(),
                "meta": None,
            }
            if self.settings.force_demo:
                try:
                    frame, meta = self._build_financials_demo(key, panel_meta)
                    self._save_financials(key, frame, meta)
                    ready = {
                        "universe": key,
                        "state": "ready",
                        "progress": int(meta["symbols_covered"]),
                        "total": int(meta["symbols_total"]),
                        "message": "演示 PIT 财务数据已生成",
                        "meta": meta,
                    }
                    self._fin_status[key] = ready
                    return dict(ready)
                except Exception as exc:  # noqa: BLE001
                    failed = {
                        "universe": key,
                        "state": "error",
                        "progress": 0,
                        "total": 0,
                        "message": str(exc),
                        "meta": None,
                    }
                    self._fin_status[key] = failed
                    return dict(failed)
            thread = threading.Thread(
                target=self._financial_job, args=(key,), daemon=True, name=f"financial-{key}"
            )
            self._fin_builders[key] = thread
            thread.start()
            return dict(self._fin_status[key])

    def _financial_job(self, key: str) -> None:
        def report(done: int, total: int, message: str) -> None:
            with self._lock:
                self._fin_status[key] = {
                    **self._fin_status.get(key, {}),
                    "universe": key,
                    "state": "building",
                    "progress": int(done),
                    "total": int(total),
                    "message": message,
                }

        try:
            panel_meta = self.get_meta(key)
            if panel_meta is None:
                raise ServiceError("研究数据集不存在")
            frame, meta = self._build_financial_real(key, panel_meta, report)
            self._save_financials(key, frame, meta)
            with self._lock:
                self._fin_status[key] = {
                    "universe": key,
                    "state": "ready",
                    "progress": int(meta["symbols_covered"]),
                    "total": int(meta["symbols_total"]),
                    "message": "PIT 财务数据已构建",
                    "meta": meta,
                }
        except Exception as exc:  # noqa: BLE001
            with self._lock:
                self._fin_status[key] = {
                    "universe": key,
                    "state": "error",
                    "progress": 0,
                    "total": 0,
                    "message": str(exc),
                    "meta": None,
                }

    def _save_financials(self, key: str, frame: pd.DataFrame, meta: dict[str, Any]) -> None:
        panel_path = self._fin_panel_path(key)
        tmp_panel = panel_path.with_suffix(".parquet.tmp")
        frame.reset_index(drop=True).to_parquet(tmp_panel, index=False)
        tmp_panel.replace(panel_path)
        meta_path = self._fin_meta_path(key)
        tmp_meta = meta_path.with_suffix(".json.tmp")
        tmp_meta.write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp_meta.replace(meta_path)
        with self._lock:
            self._fin_cache.pop(key, None)

    @staticmethod
    def _quarters_for_meta(meta: dict[str, Any]) -> list[tuple[int, int]]:
        start_year = int(str(meta["start"])[:4])
        end_year = int(str(meta["end"])[:4])
        end_month = int(str(meta["end"])[5:7])
        end_q = min(4, max(1, (end_month - 1) // 3 + 1))
        quarters: list[tuple[int, int]] = [(start_year - 1, 4)]
        for year in range(start_year, end_year + 1):
            max_q = end_q if year == end_year else 4
            for quarter in range(1, max_q + 1):
                item = (year, quarter)
                if item not in quarters:
                    quarters.append(item)
        return quarters

    @staticmethod
    def _quarter_end(year: int, quarter: int) -> str:
        ends = {1: "03-31", 2: "06-30", 3: "09-30", 4: "12-31"}
        return f"{year}-{ends[quarter]}"

    _FIN_COLUMNS = [
        "symbol",
        "pub_date",
        "stat_date",
        "eps_ttm",
        "net_profit",
        "roe_avg",
        "total_share",
        "np_margin",
        "gp_margin",
        "yoy_ni",
        "yoy_equity",
        "yoy_eps",
        "is_annual",
    ]

    @staticmethod
    def _num_or_none(value: Any) -> float | None:
        if value is None:
            return None
        try:
            number = float(str(value).replace(",", ""))
        except (TypeError, ValueError):
            return None
        return number if math.isfinite(number) else None

    def _build_financial_real(
        self,
        key: str,
        panel_meta: dict[str, Any],
        report: Callable[[int, int, str], None],
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        symbols = sorted(
            {symbol for members in (panel_meta.get("membership") or {}).values() for symbol in members}
        )
        if not symbols:
            raise ServiceError("研究数据集没有可用成分股，无法构建 PIT 财务数据")
        quarters = self._quarters_for_meta(panel_meta)
        cache_dir = self.financials_dir
        cache_dir.mkdir(parents=True, exist_ok=True)
        rows: list[dict[str, Any]] = []
        skipped: list[dict[str, str]] = []
        total_symbols = len(symbols)
        report(0, total_symbols, f"读取 {total_symbols} 只股票的季度/年度财务（按公告日）…")
        for idx, symbol in enumerate(symbols, start=1):
            cache_path = cache_dir / f"{symbol}.json"
            cached: dict[str, Any] = {}
            if cache_path.exists():
                try:
                    loaded = json.loads(cache_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        cached = loaded
                except Exception:  # noqa: BLE001
                    cached = {}
            changed = False
            valid_rows = 0
            for year, quarter in quarters:
                cache_key = f"{year}Q{quarter}"
                entry = cached.get(cache_key)
                if not isinstance(entry, dict) or "profit" not in entry:
                    try:
                        profit = self.baostock.query_profit_data(symbol, year, quarter)
                    except Exception as exc:  # noqa: BLE001
                        profit = {"__error__": str(exc)[:120]}
                    try:
                        growth = self.baostock.query_growth_data(symbol, year, quarter)
                    except Exception as exc:  # noqa: BLE001
                        growth = {"__error__": str(exc)[:120]}
                    entry = {"profit": profit, "growth": growth}
                    cached[cache_key] = entry
                    changed = True
                profit = entry.get("profit") or {}
                growth = entry.get("growth") or {}
                if not isinstance(profit, dict) or profit.get("__error__"):
                    continue
                pub_date = str(profit.get("pubDate") or "")[:10]
                stat_date = str(profit.get("statDate") or "")[:10]
                if not pub_date or not stat_date:
                    continue
                rows.append(
                    {
                        "symbol": symbol,
                        "pub_date": pub_date,
                        "stat_date": stat_date,
                        "eps_ttm": self._num_or_none(profit.get("epsTTM")),
                        "net_profit": self._num_or_none(profit.get("netProfit")),
                        "roe_avg": self._num_or_none(profit.get("roeAvg")),
                        "total_share": self._num_or_none(profit.get("totalShare")),
                        "np_margin": self._num_or_none(profit.get("npMargin")),
                        "gp_margin": self._num_or_none(profit.get("gpMargin")),
                        "yoy_ni": self._num_or_none(growth.get("YOYNI")) if isinstance(growth, dict) else None,
                        "yoy_equity": self._num_or_none(growth.get("YOYEquity")) if isinstance(growth, dict) else None,
                        "yoy_eps": self._num_or_none(growth.get("YOYEPSBasic")) if isinstance(growth, dict) else None,
                        "is_annual": stat_date.endswith("-12-31"),
                    }
                )
                valid_rows += 1
            if changed:
                try:
                    tmp = cache_path.with_suffix(".json.tmp")
                    tmp.write_text(json.dumps(cached, ensure_ascii=False), encoding="utf-8")
                    tmp.replace(cache_path)
                except Exception:  # noqa: BLE001 - cache write failure must not kill build
                    pass
            if valid_rows == 0:
                skipped.append({"symbol": symbol, "reason": "未获取到带公告日的财务记录"})
            if idx % 2 == 0 or idx == total_symbols:
                report(idx, total_symbols, f"读取财务数据 {idx}/{total_symbols}…")
        if not rows:
            raise ServiceError("所有成分股的财务查询均未返回有效记录，请检查网络或稍后重试")
        frame = pd.DataFrame(rows, columns=self._FIN_COLUMNS)
        frame = frame.sort_values(["symbol", "pub_date", "stat_date"]).drop_duplicates(
            ["symbol", "pub_date", "stat_date"], keep="last"
        ).reset_index(drop=True)
        meta: dict[str, Any] = {
            "dataset_id": f"fin:{panel_meta['dataset_id']}",
            "panel_dataset_id": panel_meta["dataset_id"],
            "universe": key,
            "universe_label": panel_meta.get("universe_label"),
            "data_start": panel_meta["start"],
            "data_end": panel_meta["end"],
            "quarters": [f"{year}Q{quarter}" for year, quarter in quarters],
            "symbols_total": total_symbols,
            "symbols_covered": int(frame["symbol"].nunique()),
            "rows": int(len(frame)),
            "skipped": skipped[:50],
            "skipped_count": len(skipped),
            "source": "baostock",
            "source_label": "BaoStock（季度/年度财务指标，按公告日 pubDate 对齐）",
            "is_demo": False,
            "built_at": iso_now(),
            "caveats": [
                "财务数据按 BaoStock 的公告日 pub_date 对齐：信号日 T 只使用 pub_date ≤ T 的最近一期报告，避免用报告期提前使用未公开数据。",
                "profit/growth 指标为报告期累计口径（如一季报、中报、三季报为年初至期末累计），不同季度不可直接横比；同比增速来自源方 YOYNI。",
                "账面市值比 BP 使用 (netProfit ÷ roeAvg ÷ totalShare) 推导每股净资产，再除以信号日收盘价；并非直接披露的 BPS，亏损或 roeAvg≤0 时置空。",
                "年度 ROE 仅使用最近一期已公告年报（stat_date 为 12-31），滞后最多约 11 个月，无法反映最新季度变化。",
                "财务指标可能被源方重述/调整或存在字段口径差异，本面板未做追溯 PIT 修正；未完整覆盖退市样本；抽样/演示池不代表指数整体。",
            ],
        }
        return frame, meta

    def _build_financials_demo(
        self, key: str, panel_meta: dict[str, Any]
    ) -> tuple[pd.DataFrame, dict[str, Any]]:
        symbols = sorted(
            {symbol for members in (panel_meta.get("membership") or {}).values() for symbol in members}
        )
        if not symbols:
            raise ServiceError("演示面板没有股票代码，无法生成演示财务数据")
        quarters = self._quarters_for_meta(panel_meta)
        rows: list[dict[str, Any]] = []
        for idx, symbol in enumerate(symbols):
            rng = np.random.default_rng(9000 + idx * 37)
            base_eps = float(rng.uniform(0.4, 9.0))
            base_roe = float(rng.uniform(0.06, 0.30))
            shares = float(rng.uniform(5e8, 2e10))
            for year, quarter in quarters:
                stat_date = self._quarter_end(year, quarter)
                if quarter == 4:
                    pub_offset = int(rng.integers(85, 115))
                else:
                    pub_offset = int(rng.integers(25, 50))
                pub_date = (
                    date.fromisoformat(stat_date) + timedelta(days=pub_offset)
                ).isoformat()
                roe = max(0.015, base_roe * (quarter / 4.0) + float(rng.normal(0.0, 0.01)))
                eps_ttm = base_eps * (1.0 + float(rng.normal(0.0, 0.08)))
                net_profit = eps_ttm * shares
                rows.append(
                    {
                        "symbol": symbol,
                        "pub_date": pub_date,
                        "stat_date": stat_date,
                        "eps_ttm": round(eps_ttm, 4),
                        "net_profit": round(net_profit, 2),
                        "roe_avg": round(roe, 5),
                        "total_share": round(shares, 0),
                        "np_margin": round(float(rng.uniform(0.03, 0.35)), 4),
                        "gp_margin": round(float(rng.uniform(0.12, 0.75)), 4),
                        "yoy_ni": round(float(rng.normal(0.08, 0.25)), 4),
                        "yoy_equity": round(float(rng.normal(0.05, 0.12)), 4),
                        "yoy_eps": round(float(rng.normal(0.08, 0.25)), 4),
                        "is_annual": quarter == 4,
                    }
                )
        frame = pd.DataFrame(rows, columns=self._FIN_COLUMNS)
        frame = frame.sort_values(["symbol", "pub_date", "stat_date"]).reset_index(drop=True)
        meta: dict[str, Any] = {
            "dataset_id": f"fin_demo:{panel_meta['dataset_id']}",
            "panel_dataset_id": panel_meta["dataset_id"],
            "universe": key,
            "universe_label": panel_meta.get("universe_label"),
            "data_start": panel_meta["start"],
            "data_end": panel_meta["end"],
            "quarters": [f"{year}Q{quarter}" for year, quarter in quarters],
            "symbols_total": len(symbols),
            "symbols_covered": len(symbols),
            "rows": int(len(frame)),
            "skipped": [],
            "skipped_count": 0,
            "source": "demo",
            "source_label": "演示数据（合成 PIT 财务）",
            "is_demo": True,
            "built_at": iso_now(),
            "caveats": [
                "演示财务同样按 pub_date（公告日）做 PIT 对齐：信号日 T 只使用公告日 ≤ T 的最近一期报告；数据本身为合成值。",
                "演示财务数据由程序合成（EPS、ROE、净利润、股本、同比增速均为模拟值），仅用于走通价值/质量因子流程。",
                "演示数据下的 EP/BP/ROE/增速与股价没有真实经济关系，因子结果不具备任何参考价值。",
            ],
        }
        return frame, meta

    def load_financials(self, universe: str) -> tuple[pd.DataFrame, dict[str, Any]]:
        key = (universe or "").strip()
        self._validate_universe(key)
        meta = self.get_financial_meta(key)
        path = self._fin_panel_path(key)
        if meta is None or not path.exists():
            raise NotFoundError(
                f"PIT 财务数据尚未构建：{key}，请在「因子检验」页选择价值/质量因子后点击「构建 PIT 财务数据」"
            )
        version = str(meta.get("built_at") or "")
        cached = self._fin_cache.get(key)
        if cached is not None and cached[0] == version:
            return cached[1], cached[2]
        frame = pd.read_parquet(path)
        self._fin_cache[key] = (version, frame, meta)
        return frame, meta
