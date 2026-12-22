"""ETF research service (S5-002): premium/discount, tracking error, fees, holdings.

Combines:
- Eastmoney fund profile / fees / holdings / NAV history (``EastmoneyEtfProvider``)
- Tencent quote IOPV and premium/discount fields (``TencentProvider.get_quotes``)
- Eastmoney index close history for simplified tracking-error statistics

Every payload carries provenance (``source`` / ``source_label`` / ``is_demo`` /
``stale``) and per-block notes. Force-demo mode never touches the network and
returns deterministic synthetic values clearly marked as demo.
"""

from __future__ import annotations

import random
import threading
import time
import zlib
from datetime import date, timedelta
from typing import Any

from .catalog import get_raw_fund, get_raw_instrument
from .errors import NotFoundError, ServiceError
from .etf_data import (
    INDEX_MAP,
    TRACKING_CAVEATS,
    TRACKING_CAVEATS_COMMODITY,
    TRACKING_METHOD,
    TRACKING_SKIP_REASONS,
    EastmoneyEtfProvider,
    compute_tracking_window,
)
from .providers import ProviderError, ProviderRegistry, iso_now
from .realtime import TencentProvider, get_market_status

ETF_CAVEATS = [
    "IOPV 为行情源估算的基金份额参考净值，并非基金公司官方净值；折溢价率 = 最新价 ÷ IOPV − 1，收盘后为最后快照，盘中会随价格与估算净值变化。",
    "高折溢价可能由流动性、申赎限制、QDII 额度与时差等因素造成，不代表无风险套利机会；ETF 价格仍可能大幅波动。",
    "前十大持仓来自基金定期报告（季报），披露滞后，不代表当前实时持仓；权重为占基金资产净值比例。",
    "跟踪误差为简化历史统计（基金累计净值 vs 跟踪指数/黄金现货收盘价），未计股息再投资、汇率、费用细节，不代表未来；债券/QDII 等未覆盖同口径序列的标的暂不计算并显示原因。",
    "管理费/托管费/销售服务费等以基金合同与最新公告为准；本页仅用于学习研究，不构成投资建议。",
]

ETF_DISCLAIMER = (
    "本页 ETF 折溢价、跟踪误差、费率与前十大持仓仅用于学习研究，不构成投资建议；"
    "IOPV 为行情源估算、净值为基金公司披露、持仓来自定期报告，均有时效与口径局限。"
)


def _last_value(mapping: dict[str, float] | None) -> tuple[float | None, str | None]:
    if not mapping:
        return None, None
    days = sorted(mapping)
    if not days:
        return None, None
    last = days[-1]
    value = mapping.get(last)
    return (float(value), last) if value is not None else (None, None)


class EtfService:
    PROFILE_TTL_TRADING = 6 * 3600.0
    PROFILE_TTL_CLOSED = 24 * 3600.0
    QUOTE_TTL_TRADING = 30.0
    QUOTE_TTL_CLOSED = 1800.0
    INDEX_TTL = 12 * 3600.0

    def __init__(
        self,
        settings,
        registry: ProviderRegistry | None,
        provider: EastmoneyEtfProvider | None = None,
        tencent: TencentProvider | None = None,
    ) -> None:
        self.settings = settings
        self.registry = registry
        self.provider = provider or EastmoneyEtfProvider()
        self.tencent = tencent or TencentProvider()
        self._profile_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._quote_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._index_cache: dict[str, tuple[float, dict[str, Any]]] = {}
        self._lock = threading.Lock()

    @staticmethod
    def _ttl(trading: float, closed: float) -> float:
        try:
            trading_now = bool(get_market_status().get("is_trading"))
        except Exception:  # noqa: BLE001
            trading_now = False
        return trading if trading_now else closed

    # ------------------------------------------------------------- data caches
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
                self.registry.mark_ok("eastmoney_fund", elapsed, note=f"ETF {code} 档案")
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

    def _quote_for(self, symbol: str) -> tuple[dict[str, Any] | None, bool]:
        if bool(getattr(self.settings, "force_demo", False)):
            return None, False
        now = time.time()
        with self._lock:
            cached = self._quote_cache.get(symbol)
        ttl = self._ttl(self.QUOTE_TTL_TRADING, self.QUOTE_TTL_CLOSED)
        if cached is not None and now - cached[0] <= ttl:
            return cached[1], False
        if self.registry is not None and not self.registry.available("tencent"):
            return (cached[1], True) if cached is not None else (None, False)
        started = time.perf_counter()
        try:
            quotes = self.tencent.get_quotes([symbol])
            quote = quotes.get(symbol)
            if not quote:
                raise ProviderError("腾讯行情未返回 ETF 报价")
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_ok("tencent", elapsed, note="ETF IOPV/折溢价")
            with self._lock:
                self._quote_cache[symbol] = (time.time(), quote)
            return quote, False
        except Exception as exc:
            elapsed = (time.perf_counter() - started) * 1000.0
            if self.registry is not None:
                self.registry.mark_error("tencent", str(exc), elapsed)
            if cached is not None:
                return cached[1], True
            return None, False

    def _index_for(self, index_symbol: str) -> tuple[dict[str, Any], bool]:
        now = time.time()
        with self._lock:
            cached = self._index_cache.get(index_symbol)
        if cached is not None and now - cached[0] <= self.INDEX_TTL:
            return cached[1], False
        try:
            raw = self.provider.fetch_index_kline(index_symbol)
            with self._lock:
                self._index_cache[index_symbol] = (time.time(), raw)
            return raw, False
        except Exception:
            if cached is not None:
                return cached[1], True
            raise

    # ------------------------------------------------------------- builders
    @staticmethod
    def _premium_block(
        dataset: dict[str, Any],
        quote: dict[str, Any] | None,
        quote_stale: bool,
    ) -> dict[str, Any]:
        nav_latest, nav_date = _last_value(dataset.get("unit_nav") or {})
        price = quote.get("price") if quote else None
        iopv = quote.get("iopv") if quote else None
        if iopv is not None and iopv <= 0:
            iopv = None
        premium_rate: float | None = None
        basis: str | None = None
        basis_label: str | None = None
        frequency: str | None = None
        as_of: str | None = None
        source: str | None = None
        source_label: str | None = None
        note = "暂无可用的实时价格或净值，无法计算折溢价。"
        if price is not None and iopv is not None:
            premium_rate = round(float(price) / float(iopv) - 1.0, 6)
            basis = "iopv"
            basis_label = "IOPV 实时估值"
            frequency = "盘中估算 / 收盘快照"
            as_of = quote.get("timestamp") if quote else None
            source = "tencent"
            source_label = "腾讯行情（IOPV 估值）"
            note = (
                "IOPV 为行情源估算的基金份额参考净值，并非基金公司官方净值；"
                "折溢价率 = 最新价 ÷ IOPV − 1，收盘后为最后快照。"
            )
        elif price is not None and nav_latest is not None:
            premium_rate = round(float(price) / nav_latest - 1.0, 6)
            basis = "nav"
            basis_label = "最新披露单位净值"
            frequency = "日频（净值披露滞后）"
            as_of = nav_date
            source = "eastmoney_fund"
            source_label = "东方财富（基金净值）"
            note = (
                "IOPV 暂不可用，改用最新披露单位净值估算；净值披露通常滞后 1 个交易日以上，"
                "折溢价结果仅供参考。"
            )
        return {
            "price": price,
            "iopv": iopv,
            "premium_rate": premium_rate,
            "latest_nav": nav_latest,
            "nav_date": nav_date,
            "basis": basis,
            "basis_label": basis_label,
            "frequency": frequency,
            "as_of": as_of,
            "source": source,
            "source_label": source_label,
            "stale": bool(quote_stale),
            "note": note,
        }

    def _tracking_block(self, dataset: dict[str, Any], code: str) -> dict[str, Any]:
        basic = dataset.get("basic") or {}
        mapping = INDEX_MAP.get(code)
        target = basic.get("tracking_target") or (mapping[1] if mapping else None)
        base = {
            "available": False,
            "index_symbol": mapping[0] if mapping else None,
            "index_name": mapping[1] if mapping else None,
            "target": target,
            "windows": [],
            "reason": None,
            "method": TRACKING_METHOD,
            "caveats": list(TRACKING_CAVEATS),
            "source": None,
            "source_label": None,
            "is_demo": False,
            "stale": False,
        }
        if mapping is None:
            base["reason"] = TRACKING_SKIP_REASONS.get(
                code,
                f"跟踪标的为 {target or '未知'}，暂未接入对应指数日线，未计算跟踪误差。",
            )
            return base
        index_symbol, index_short, _ = mapping
        commodity = index_symbol.startswith("118.")
        if commodity:
            base["caveats"] = list(TRACKING_CAVEATS_COMMODITY)
        try:
            raw_index, index_stale = self._index_for(index_symbol)
        except Exception as exc:  # noqa: BLE001 - optional statistic
            base["reason"] = f"指数日线源暂不可用（{str(exc)[:100]}），暂无法计算跟踪误差。"
            return base
        fund_series = dataset.get("cumulative_nav") or dataset.get("unit_nav") or {}
        index_closes = raw_index.get("closes") or {}
        windows: list[dict[str, Any]] = []
        for key, label, days, min_periods in (
            ("1y", "近 1 年", 365, 120),
            ("3y", "近 3 年", 3 * 365 + 7, 500),
        ):
            window = compute_tracking_window(fund_series, index_closes, days, min_periods)
            if window is not None:
                window["key"] = key
                window["label"] = label
                windows.append(window)
        available = any(window.get("tracking_error") is not None for window in windows)
        base.update(
            {
                "available": available,
                "index_symbol": index_symbol,
                "index_name": raw_index.get("name") or index_short,
                "windows": windows,
                "reason": None if available else "共同交易日不足，暂无法计算跟踪误差。",
                "source": "eastmoney_index",
                "source_label": (
                    "东方财富（黄金现货 Au9999 日线）"
                    if commodity
                    else "东方财富（指数日线）"
                ),
                "stale": bool(index_stale),
            }
        )
        return base

    def _build_real(
        self,
        inst: dict[str, Any],
        dataset: dict[str, Any],
        profile_stale: bool,
        quote: dict[str, Any] | None,
        quote_stale: bool,
        today: date,
    ) -> dict[str, Any]:
        code = inst["code"]
        basic = dataset.get("basic") or {}
        mapping = INDEX_MAP.get(code)
        name = dataset.get("name") or inst["name"]
        target = basic.get("tracking_target") or (mapping[1] if mapping else None)
        aum = basic.get("aum") if basic.get("aum") is not None else dataset.get("aum")
        aum_date = basic.get("aum_date") or dataset.get("aum_date")
        managers = dataset.get("managers") or basic.get("managers") or []
        profile = {
            "full_name": basic.get("full_name") or name,
            "short_name": basic.get("short_name") or name,
            "fund_type": basic.get("fund_type"),
            "issue_date": basic.get("issue_date"),
            "inception_date": basic.get("inception_date"),
            "inception_scale": basic.get("inception_scale"),
            "aum": aum,
            "aum_date": aum_date,
            "shares": basic.get("shares"),
            "shares_date": basic.get("shares_date"),
            "company": basic.get("company"),
            "custodian": basic.get("custodian"),
            "managers": managers,
            "dividend": basic.get("dividend"),
            "tracking_target": target,
            "benchmark": basic.get("benchmark"),
            "objective": basic.get("objective"),
            "index_symbol": mapping[0] if mapping else None,
            "index_name": mapping[1] if mapping else None,
        }
        fees_raw = dataset.get("fees") or {}
        management_fee = basic.get("management_fee")
        if management_fee is None:
            management_fee = fees_raw.get("management_fee")
        custody_fee = basic.get("custody_fee")
        if custody_fee is None:
            custody_fee = fees_raw.get("custody_fee")
        sales_fee = basic.get("sales_service_fee")
        if sales_fee is None:
            sales_fee = fees_raw.get("sales_service_fee")
        has_fee = any(value is not None for value in (management_fee, custody_fee, sales_fee))
        fees = {
            "management_fee": management_fee,
            "custody_fee": custody_fee,
            "sales_service_fee": sales_fee,
            "subscription_fee_max": basic.get("subscription_fee_max"),
            "redemption_fee_max": basic.get("redemption_fee_max"),
            "source": "eastmoney_fund" if has_fee else None,
            "source_label": "东方财富基金档案" if has_fee else None,
            "note": (
                "管理费/托管费/销售服务费从基金资产中每日计提，通常已反映在净值中；"
                "认购/申购/赎回费率为最高档参考，实际以销售渠道与基金合同为准。"
            ),
        }
        premium = self._premium_block(dataset, quote, quote_stale)
        tracking = self._tracking_block(dataset, code)
        notes = list(dataset.get("notes") or [])
        raw_holdings = dataset.get("holdings")
        if raw_holdings and raw_holdings.get("items"):
            items = list(raw_holdings["items"])[:10]
            weights = [item.get("weight_pct") for item in items if item.get("weight_pct") is not None]
            holdings = {
                "kind": raw_holdings.get("kind"),
                "report_date": raw_holdings.get("report_date"),
                "period_label": raw_holdings.get("period_label"),
                "items": items,
                "top10_weight_pct": round(sum(weights), 2) if weights else None,
                "source": "eastmoney_fund",
                "source_label": "东方财富基金档案（定期报告）",
                "is_demo": False,
                "note": "前十大重仓来自基金定期报告（季报），披露滞后；权重为占基金资产净值比例，不代表当前实时持仓。",
            }
        else:
            holding_note = next(
                (note for note in notes if "持仓" in note or "披露" in note),
                "该基金未披露股票/债券前十大持仓（可能为黄金等商品 ETF，或最新报告期尚未披露）。",
            )
            holdings = {
                "kind": None,
                "report_date": None,
                "period_label": None,
                "items": [],
                "top10_weight_pct": None,
                "source": "eastmoney_fund",
                "source_label": "东方财富基金档案（定期报告）",
                "is_demo": False,
                "note": holding_note,
            }

        data_notes: list[str] = []
        if profile_stale:
            data_notes.append("基金档案数据源暂不可用，显示上次成功缓存（可能滞后）。")
        if quote_stale and quote is not None:
            data_notes.append("实时行情/IOPV 为上次缓存快照，折溢价可能滞后。")
        elif quote is None:
            data_notes.append("实时行情/IOPV 暂不可用，折溢价改用最新披露单位净值估算（日频，可能滞后）。")
        # Non-fatal section notes (e.g. commodity ETF without stock holdings)
        # live in holdings.note / notes; only surface actual failures here.
        data_notes.extend(note for note in notes if "暂不可用" in note)
        quote_ok = bool(quote and premium.get("basis") == "iopv")
        return {
            "symbol": inst["symbol"],
            "code": code,
            "name": name,
            "exchange": inst.get("exchange"),
            "asset_class": inst.get("asset_class"),
            "source": "eastmoney_fund",
            "source_label": "东方财富（基金）+ 腾讯行情" if quote_ok else "东方财富（基金）",
            "is_demo": False,
            "stale": bool(profile_stale or quote_stale),
            "data_note": " ".join(data_notes) if data_notes else None,
            "notes": data_notes,
            "updated_at": iso_now(),
            "trade_date": today.isoformat(),
            "profile": profile,
            "fees": fees,
            "premium": premium,
            "tracking": tracking,
            "holdings": holdings,
            "caveats": list(ETF_CAVEATS),
            "disclaimer": ETF_DISCLAIMER,
        }

    def _build_demo(
        self, inst: dict[str, Any], today: date, reason: str | None = None
    ) -> dict[str, Any]:
        code = inst["code"]
        seed = zlib.crc32(inst["symbol"].encode("utf-8")) & 0xFFFFFFFF
        rng = random.Random(seed)
        mapping = INDEX_MAP.get(code)
        base_price = float(inst.get("_base_price") or 1.0)
        price = round(base_price * (1.0 + rng.uniform(-0.04, 0.06)), 3)
        premium_rate = round(rng.uniform(-0.003, 0.004), 4)
        iopv = round(price / (1.0 + premium_rate), 4)
        nav = round(iopv * 0.997, 4)
        report_date = f"{today.year}-09-30"
        aum = round(rng.uniform(30.0, 600.0), 2)
        shares = round(rng.uniform(20.0, 300.0), 2)
        target = mapping[1] if mapping else "演示跟踪标的"
        profile = {
            "full_name": f"{inst['name']}（演示样本）",
            "short_name": inst["name"],
            "fund_type": "演示-ETF",
            "issue_date": "2018-01-01",
            "inception_date": "2018-01-01",
            "inception_scale": "100.000亿份",
            "aum": aum,
            "aum_date": f"{today.year}-09-30",
            "shares": shares,
            "shares_date": f"{today.year}-09-30",
            "company": "演示基金公司",
            "custodian": "演示托管银行",
            "managers": ["演示经理"],
            "dividend": "每份累计0.00元（0次）",
            "tracking_target": target,
            "benchmark": f"{target}（演示）",
            "objective": "演示数据：仅用于展示 ETF 资料页面的结构、指标计算与交互流程。",
            "index_symbol": mapping[0] if mapping else None,
            "index_name": mapping[1] if mapping else None,
        }
        fees = {
            "management_fee": 0.005,
            "custody_fee": 0.001,
            "sales_service_fee": None,
            "subscription_fee_max": 0.005,
            "redemption_fee_max": 0.005,
            "source": "demo",
            "source_label": "演示数据",
            "note": "演示费率（模拟数据，不代表真实基金费率）；实际以基金合同为准。",
        }
        premium = {
            "price": price,
            "iopv": iopv,
            "premium_rate": premium_rate,
            "latest_nav": nav,
            "nav_date": today.isoformat(),
            "basis": "iopv",
            "basis_label": "IOPV（演示模拟）",
            "frequency": "演示数据",
            "as_of": f"{today.isoformat()} 15:00:00",
            "source": "demo",
            "source_label": "演示数据",
            "stale": False,
            "note": "演示折溢价（程序模拟，不代表真实行情）；折溢价率 = 最新价 ÷ IOPV − 1。",
        }

        if code == "518880":
            holdings = {
                "kind": None,
                "report_date": None,
                "period_label": None,
                "items": [],
                "top10_weight_pct": None,
                "source": "demo",
                "source_label": "演示数据",
                "is_demo": True,
                "note": "演示：黄金 ETF 主要持有黄金现货/合约，不披露股票/债券前十大持仓。",
            }
        else:
            bond_like = code == "511010"
            kind = "bond" if bond_like else "stock"
            count = 8 if bond_like else 10
            items = []
            for index in range(1, count + 1):
                weight = round(max(0.8, 5.6 - 0.5 * (index - 1)) + rng.uniform(-0.12, 0.12), 2)
                item: dict[str, Any] = {
                    "rank": index,
                    "code": f"D{seed % 900000 + index:06d}",
                    "name": f"演示{'债券' if bond_like else '成分股'} {index:02d}",
                    "weight_pct": weight,
                    "shares_wan": None if bond_like else round(rng.uniform(80.0, 3500.0), 2),
                    "market_value_wan": round(rng.uniform(8000.0, 260000.0), 2),
                }
                items.append(item)
            holdings = {
                "kind": kind,
                "report_date": report_date,
                "period_label": "演示前十大持仓（非真实披露）",
                "items": items,
                "top10_weight_pct": round(sum(item["weight_pct"] for item in items), 2),
                "source": "demo",
                "source_label": "演示数据",
                "is_demo": True,
                "note": "演示持仓（模拟数据，不代表真实基金持仓）；权重为占基金资产净值比例。",
            }

        if mapping:
            windows = []
            for key, label, days, min_days in (
                ("1y", "近 1 年", 365, 244),
                ("3y", "近 3 年", 3 * 365 + 7, 730),
            ):
                tracking_error = round(rng.uniform(0.006, 0.03), 4)
                fund_return = round(rng.uniform(-0.15, 0.32), 4)
                diff = round(rng.uniform(-0.02, 0.03), 4)
                start = (today - timedelta(days=days)).isoformat()
                windows.append(
                    {
                        "key": key,
                        "label": label,
                        "start": start,
                        "end": today.isoformat(),
                        "trading_days": min_days,
                        "tracking_error": tracking_error,
                        "tracking_difference": diff,
                        "fund_return": fund_return,
                        "index_return": round(fund_return - diff, 4),
                        "daily_diff_mean": round(diff / min_days, 6),
                    }
                )
            tracking = {
                "available": True,
                "index_symbol": mapping[0],
                "index_name": mapping[1],
                "target": target,
                "windows": windows,
                "reason": None,
                "method": TRACKING_METHOD,
                "caveats": (
                    TRACKING_CAVEATS_COMMODITY
                    if mapping[0].startswith("118.")
                    else TRACKING_CAVEATS
                )
                + ["当前为演示数据：跟踪误差为程序模拟，仅用于界面演示。"],
                "source": "demo",
                "source_label": "演示数据",
                "is_demo": True,
                "stale": False,
            }
        else:
            tracking = {
                "available": False,
                "index_symbol": None,
                "index_name": None,
                "target": target,
                "windows": [],
                "reason": TRACKING_SKIP_REASONS.get(
                    code, f"跟踪标的为 {target}，暂未接入对应指数日线，未计算跟踪误差。"
                ),
                "method": TRACKING_METHOD,
                "caveats": TRACKING_CAVEATS + ["当前为演示数据：跟踪误差未计算。"],
                "source": None,
                "source_label": None,
                "is_demo": True,
                "stale": False,
            }

        data_note = reason or (
            "演示数据：基金档案、折溢价、跟踪误差、费率与持仓均为程序模拟，不代表真实基金。"
        )
        return {
            "symbol": inst["symbol"],
            "code": code,
            "name": inst["name"],
            "exchange": inst.get("exchange"),
            "asset_class": inst.get("asset_class"),
            "source": "demo",
            "source_label": "演示数据",
            "is_demo": True,
            "stale": False,
            "data_note": data_note,
            "notes": [data_note],
            "updated_at": iso_now(),
            "trade_date": today.isoformat(),
            "profile": profile,
            "fees": fees,
            "premium": premium,
            "tracking": tracking,
            "holdings": holdings,
            "caveats": list(ETF_CAVEATS) + ["当前为演示数据，所有数字均为程序模拟，不代表任何真实基金。"],
            "disclaimer": "当前为演示数据，仅用于界面演示与流程验证，不代表任何真实基金；不构成投资建议。",
        }

    # ----------------------------------------------------------------- public
    def get_etf(self, symbol: str) -> dict[str, Any]:
        inst = get_raw_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金请在「基金」页查看净值与指标，ETF 资料仅支持沪深场内 ETF")
            raise NotFoundError(f"未找到标的：{symbol}")
        if (
            inst.get("type") != "etf"
            or symbol.startswith(("hk.", "bj."))
            or inst.get("currency") == "HKD"
        ):
            raise ServiceError("ETF 资料目前仅支持沪深场内 ETF（指数 / 股票 / 场外基金 / 港股 / 北交所暂不支持）")
        today = date.today()
        if bool(getattr(self.settings, "force_demo", False)):
            return self._build_demo(inst, today)
        try:
            dataset, profile_stale = self._profile_for(inst["code"])
        except Exception as exc:  # noqa: BLE001 - per-symbol fallback
            return self._build_demo(
                inst,
                today,
                reason=f"ETF 档案真实源获取失败，已回退演示数据（{str(exc)[:160]}）",
            )
        quote, quote_stale = self._quote_for(symbol)
        return self._build_real(inst, dataset, profile_stale, quote, quote_stale, today)
