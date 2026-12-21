from __future__ import annotations

import copy
import math
import re
import statistics
import time
import zlib
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Callable

from .catalog import (
    get_raw_fund,
    get_raw_instrument,
    guess_instrument,
    public_instrument,
    search_instruments as catalog_search,
)
from .config import Settings
from .errors import NotFoundError, ServiceError
from .providers import NoDataError, ProviderError, ProviderRegistry, iso_now
from .realtime import (
    BOARD_FS,
    INDEX_STRIP_SYMBOLS,
    SOURCE_LABELS,
    TTLCache,
    DemoRealtimeProvider,
    EastmoneyRealtimeProvider,
    SinaAltProvider,
    SinaNewsProvider,
    TencentProvider,
    get_market_status,
    latest_trade_date,
)


def compute_temperature(
    *,
    up: int,
    down: int,
    flat: int,
    limit_up: int,
    limit_down: int,
    index_pct_avg: float,
) -> dict[str, Any]:
    """A transparent, teaching-only market temperature built from real data.

    Deliberately does NOT include any community/social sentiment input.
    """
    total = max(up + down + flat, 1)
    advance_ratio = up / total
    denominator = limit_up + limit_down
    limit_score = (limit_up / denominator) if denominator > 0 else 0.5
    index_score = max(0.0, min(1.0, 0.5 + float(index_pct_avg) / 4.0))
    score = int(round(100.0 * (0.45 * advance_ratio + 0.30 * limit_score + 0.25 * index_score)))
    if score < 25:
        label = "冰点"
    elif score < 45:
        label = "偏冷"
    elif score < 60:
        label = "中性"
    elif score < 80:
        label = "偏暖"
    else:
        label = "火热"
    return {
        "score": score,
        "label": label,
        "components": {
            "advance_ratio": round(advance_ratio, 3),
            "limit_score": round(limit_score, 3),
            "index_score": round(index_score, 3),
            "index_pct_avg": round(float(index_pct_avg), 2),
        },
        "formula": "0.45×上涨家数占比 + 0.30×涨停/(涨停+跌停) + 0.25×指数平均涨跌幅映射",
        "note": "仅由真实行情统计计算，不含社区/股吧舆情；为教学指标，不是投资建议。",
    }


def _limit(limit: int, default: int, maximum: int) -> int:
    try:
        value = int(limit)
    except (TypeError, ValueError):
        value = default
    return max(1, min(value, maximum))


class SituationService:
    """Situation-room data service: index strip, intraday, breadth, boards,
    movers, money flow, news and announcements. All methods return payloads
    with provenance fields (source / is_demo / stale / as_of / trade_date) and
    fall back to a clearly-labelled deterministic demo when data is unavailable.
    """

    def __init__(self, settings: Settings, registry: ProviderRegistry) -> None:
        self.settings = settings
        self.registry = registry
        self.cache = TTLCache()
        self._meta_cache = TTLCache()
        self._search_cache = TTLCache()
        self.tencent = TencentProvider()
        self.eastmoney = EastmoneyRealtimeProvider()
        self.sina = SinaNewsProvider()
        self.sina_alt = SinaAltProvider()
        self.demo = DemoRealtimeProvider()

    # ------------------------------------------------------------------ utils

    @staticmethod
    def _ttl(trading: float, closed: float) -> float:
        return trading if get_market_status()["is_trading"] else closed

    def _cached(
        self,
        key: str,
        ttl: float,
        provider_name: str,
        fetcher: Callable[[], dict[str, Any]],
        demo: Callable[[], dict[str, Any]],
        *,
        always_try: bool = False,
    ) -> dict[str, Any]:
        now = time.time()
        cached = self.cache.get(key)
        if cached is not None and now - cached[1] <= ttl:
            return cached[0]

        if not self.settings.force_demo and (
            always_try or self.registry.available(provider_name)
        ):
            started = time.perf_counter()
            try:
                raw_payload = fetcher()
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                payload = dict(raw_payload)
                actual_source = str(payload.pop("_source", provider_name))
                actual_label = str(
                    payload.pop("_source_label", SOURCE_LABELS.get(actual_source, actual_source))
                )
                primary_error = payload.pop("_primary_error", None)
                primary_latency = payload.pop("_primary_latency_ms", None)
                if primary_error:
                    latency = float(primary_latency) if primary_latency is not None else elapsed_ms
                    self.registry.mark_error(
                        provider_name, str(primary_error), latency, cooldown_seconds=120.0
                    )
                if actual_source == provider_name:
                    self.registry.mark_ok(provider_name, elapsed_ms)
                else:
                    self.registry.mark_ok(actual_source, elapsed_ms)
                enriched = {
                    **payload,
                    "source": actual_source,
                    "source_label": actual_label,
                    "is_demo": False,
                    "stale": False,
                    "as_of": iso_now(),
                }
                self.cache.set(key, enriched, now)
                return enriched
            except Exception as exc:  # noqa: BLE001
                elapsed_ms = (time.perf_counter() - started) * 1000.0
                message = str(exc)
                cooldown = 300.0 if any(
                    token in message for token in ("限流", "RateLimit", "429", "too many")
                ) else 90.0
                self.registry.mark_error(provider_name, message, elapsed_ms, cooldown_seconds=cooldown)

        if cached is not None and not self.settings.force_demo:
            payload = copy.deepcopy(cached[0])
            payload["stale"] = True
            return payload

        payload = demo()
        return {
            **payload,
            "source": "demo",
            "source_label": SOURCE_LABELS["demo"],
            "is_demo": True,
            "stale": False,
            "as_of": iso_now(),
        }

    # ------------------------------------------------------------- instrument

    def search_instruments(
        self,
        query: str,
        instrument_type: str | None = None,
        limit: int = 50,
    ) -> list[dict[str, Any]]:
        """Search by code, name or pinyin initials across the whole A-share
        market (Tencent smartbox) merged with the local catalog.

        Offline/demo mode falls back to the local catalog (which includes
        pinyin initials for the built-in universe).
        """
        capped = max(1, min(int(limit), 200))
        term = (query or "").strip()
        if not term:
            return catalog_search("", instrument_type, capped)
        local = catalog_search(term, instrument_type, capped)
        if self.settings.force_demo or instrument_type == "fund":
            return local[:capped]

        local_by_symbol = {item["symbol"]: item for item in local}
        normalized = term.lower()
        cached = self._search_cache.get(normalized)
        remote: list[dict[str, Any]] = []
        if cached is not None and time.time() - cached[1] <= 300:
            remote = cached[0]
        else:
            try:
                remote = self.tencent.search(term)
                self._search_cache.set(normalized, remote, time.time())
            except Exception:  # noqa: BLE001 - search must never break on provider errors
                remote = []

        merged: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in remote:
            symbol = str(item.get("symbol") or "")
            if not symbol or symbol in seen:
                continue
            if instrument_type and item.get("type") != instrument_type:
                continue
            local_item = local_by_symbol.get(symbol)
            if local_item is not None:
                merged.append(local_item)
            else:
                public = {
                    key: item.get(key)
                    for key in (
                        "symbol",
                        "code",
                        "name",
                        "type",
                        "exchange",
                        "asset_class",
                        "currency",
                        "description",
                        "pinyin",
                    )
                }
                merged.append(public)
                self._meta_cache.set(
                    symbol,
                    {
                        "name": item.get("name"),
                        "type": item.get("type"),
                        "asset_class": item.get("asset_class"),
                        "currency": item.get("currency") or "CNY",
                        "price": None,
                    },
                )
            seen.add(symbol)
            if len(merged) >= capped:
                break
        for item in local:
            if len(merged) >= capped:
                break
            if item["symbol"] in seen:
                continue
            merged.append(item)
            seen.add(item["symbol"])
        return merged

    def resolve_instrument(self, symbol: str) -> dict[str, Any] | None:
        """Resolve catalog instruments plus symbols discovered in live lists."""
        inst = get_raw_instrument(symbol)
        if inst is not None:
            return inst
        guess = guess_instrument(symbol)
        if guess is None:
            return None
        cached = self._meta_cache.get(symbol)
        meta: dict[str, Any]
        if cached is not None and time.time() - cached[1] <= 300:
            meta = cached[0] if isinstance(cached[0], dict) else {"name": cached[0][0], "price": cached[0][1]}
        else:
            meta = {}
            if not self.settings.force_demo and self.registry.available("tencent"):
                try:
                    quote = self.tencent.get_quotes([symbol]).get(symbol)
                    if quote:
                        is_hk_fund = quote.get("hk_type") == "GP-FUND"
                        meta = {
                            "name": quote.get("name") or None,
                            "price": quote.get("price"),
                            "type": "etf" if is_hk_fund else None,
                            "asset_class": "港股基金" if is_hk_fund else None,
                            "currency": quote.get("currency"),
                        }
                except Exception:  # noqa: BLE001
                    meta = {}
            if meta:
                self._meta_cache.set(symbol, meta)
        if meta.get("name"):
            guess["name"] = str(meta["name"])
        if meta.get("price"):
            guess["_base_price"] = float(meta["price"])
        if meta.get("type"):
            guess["type"] = str(meta["type"])
        if meta.get("asset_class"):
            guess["asset_class"] = str(meta["asset_class"])
        if meta.get("currency"):
            guess["currency"] = str(meta["currency"])
        if guess.get("type") == "etf" and symbol.startswith("hk."):
            guess["description"] = "港股基金 / ETF / REIT（腾讯行情分类 GP-FUND，动态识别，不在本地预设目录内）。"
        return guess

    # ------------------------------------------------------------- endpoints

    def refresh(self) -> dict[str, Any]:
        self.cache.clear()
        self._meta_cache.clear()
        return {"status": "ok", "cleared_at": iso_now()}

    def status(self) -> dict[str, Any]:
        return get_market_status()

    def get_index_strip(self) -> dict[str, Any]:
        ttl = self._ttl(5, 300)
        symbols = [symbol for symbol, _ in INDEX_STRIP_SYMBOLS]
        display_names = dict(INDEX_STRIP_SYMBOLS)

        def fetch() -> dict[str, Any]:
            quotes = self.tencent.get_quotes(symbols)
            items: list[dict[str, Any]] = []
            trade_dates: list[str] = []
            for symbol in symbols:
                quote = quotes.get(symbol)
                if not quote:
                    continue
                timestamp = quote.get("timestamp")
                if timestamp:
                    trade_dates.append(str(timestamp)[:10])
                items.append(
                    {
                        "symbol": symbol,
                        "code": symbol.split(".")[1],
                        "name": display_names[symbol],
                        "price": quote.get("price"),
                        "prev_close": quote.get("prev_close"),
                        "open": quote.get("open"),
                        "high": quote.get("high"),
                        "low": quote.get("low"),
                        "change": quote.get("change"),
                        "pct_chg": quote.get("pct_chg"),
                        "amount": quote.get("amount"),
                        "volume": quote.get("volume"),
                        "turnover": quote.get("turnover"),
                        "pe": quote.get("pe"),
                        "pb": quote.get("pb"),
                        "time": timestamp,
                        "spark": [],
                    }
                )
            if not items:
                raise ProviderError("指数快照为空")
            return {
                "items": items,
                "market_status": get_market_status(),
                "trade_date": max(trade_dates) if trade_dates else get_market_status()["trade_date"],
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return {
                "items": self.demo.index_strip(td),
                "market_status": get_market_status(),
                "trade_date": td,
            }

        return self._cached("index-strip", ttl, "tencent", fetch, demo)

    def get_intraday(self, symbol: str) -> dict[str, Any]:
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金不支持分时行情，请前往「基金」页查看。")
            raise NotFoundError(f"未找到标的：{symbol}")
        if inst["type"] == "fund":
            raise ServiceError("场外基金不支持分时行情，请前往「基金」页查看。")
        ttl = self._ttl(20, 1800)

        def fetch() -> dict[str, Any]:
            raw = self.tencent.get_intraday(symbol)
            return {
                **raw,
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "type": inst["type"],
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            raw = self.demo.intraday(symbol, td, inst)
            return {
                **raw,
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "type": inst["type"],
            }

        return self._cached(f"intraday:{symbol}", ttl, "tencent", fetch, demo)

    def get_tape(self, symbol: str, limit: int = 40) -> dict[str, Any]:
        """Five-level order book (A-share stocks/ETFs) + recent tick trades."""
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金不支持盘口与分时成交，请前往「基金」页查看。")
            raise NotFoundError(f"未找到标的：{symbol}")
        if inst["type"] == "fund":
            raise ServiceError("场外基金不支持盘口与分时成交，请前往「基金」页查看。")
        limit_n = max(5, min(int(limit), 80))
        is_hk = symbol.startswith("hk.")
        book_supported = inst["type"] in {"stock", "etf"} and not is_hk
        base_note = ""
        if inst["type"] == "index":
            base_note = "指数没有五档盘口与逐笔成交，仅提供分时走势。"
        elif is_hk:
            base_note = "港股暂不提供五档盘口与分时成交（仅提供分时走势与快照）。"
        ttl = self._ttl(6, 600)
        trade_date = get_market_status()["trade_date"]

        def fetch() -> dict[str, Any]:
            quote = self.tencent.get_quotes([symbol]).get(symbol)
            if quote is None:
                raise ProviderError("盘口快照为空")
            timestamp = quote.get("timestamp")
            td = str(timestamp)[:10] if timestamp else trade_date
            bids = quote.get("bids") or []
            asks = quote.get("asks") or []
            volume_unit = "股" if quote.get("currency") == "HKD" else "手"
            trades: list[dict[str, Any]] = []
            note = base_note
            if book_supported:
                if not bids and not asks:
                    note = "盘口快照暂未返回五档数据。"
                try:
                    trades = self.tencent.get_recent_trades(symbol, limit_n)
                except NoDataError:
                    trades = []
                    note = (note + " 分时成交明细暂不可用。").strip()
                except Exception:  # noqa: BLE001 - trades are optional; keep the book
                    trades = []
                    note = (note + " 分时成交明细暂不可用。").strip()
            return {
                "symbol": symbol,
                "code": inst["code"],
                "name": quote.get("name") or inst["name"],
                "type": inst["type"],
                "exchange": inst.get("exchange") or "",
                "asset_class": inst.get("asset_class") or "",
                "currency": quote.get("currency") or inst.get("currency") or "CNY",
                "price": quote.get("price"),
                "prev_close": quote.get("prev_close"),
                "change": quote.get("change"),
                "pct_chg": quote.get("pct_chg"),
                "timestamp": timestamp,
                "bids": bids,
                "asks": asks,
                "volume_unit": volume_unit,
                "trades": trades,
                "trade_count": len(trades),
                "book_supported": book_supported,
                "trades_supported": book_supported,
                "note": note,
                "trade_date": td,
            }

        def demo() -> dict[str, Any]:
            td = trade_date
            raw = self.demo.tape(symbol, td, inst)
            return {
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "type": inst["type"],
                "exchange": inst.get("exchange") or "",
                "asset_class": inst.get("asset_class") or "",
                "currency": inst.get("currency") or "CNY",
                "price": raw["price"],
                "prev_close": raw["prev_close"],
                "change": raw["change"],
                "pct_chg": raw["pct_chg"],
                "timestamp": f"{td} 15:00:00",
                "bids": raw["bids"],
                "asks": raw["asks"],
                "volume_unit": raw["volume_unit"],
                "trades": raw["trades"][:limit_n],
                "trade_count": min(len(raw["trades"]), limit_n),
                "book_supported": book_supported,
                "trades_supported": book_supported,
                "note": base_note,
                "trade_date": td,
            }

        return self._cached(f"tape:{symbol}:{limit_n}", ttl, "tencent", fetch, demo)

    def get_breadth(self) -> dict[str, Any]:
        ttl = self._ttl(15, 300)

        def enrich(raw: dict[str, Any]) -> dict[str, Any]:
            return {
                **raw,
                "temperature": compute_temperature(
                    up=int(raw.get("up") or 0),
                    down=int(raw.get("down") or 0),
                    flat=int(raw.get("flat") or 0),
                    limit_up=int(raw.get("limit_up") or 0),
                    limit_down=int(raw.get("limit_down") or 0),
                    index_pct_avg=float(raw.get("index_pct_avg") or 0.0),
                ),
            }

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return enrich(self.eastmoney.get_breadth_raw(td))

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return enrich(self.demo.breadth(td))

        return self._cached("breadth", ttl, "eastmoney", fetch, demo)

    def get_sectors(self, kind: str = "industry", limit: int = 20) -> dict[str, Any]:
        if kind not in BOARD_FS:
            raise ServiceError("kind 仅支持 industry / concept / region")
        limit_n = _limit(limit, 20, 30)
        _fs, label = BOARD_FS[kind]
        ttl = self._ttl(30, 300)

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            primary_error: str | None = None
            primary_latency: float | None = None
            if not self.settings.force_demo and self.registry.available("eastmoney_list"):
                started = time.perf_counter()
                try:
                    items = self.eastmoney.get_boards(kind, limit_n)
                    return {
                        "kind": kind,
                        "label": label,
                        "items": items,
                        "trade_date": td,
                    }
                except Exception as exc:  # noqa: BLE001
                    primary_error = str(exc)
                    primary_latency = (time.perf_counter() - started) * 1000.0
            # All three board kinds have a real Sina fallback:
            # industry -> newSinaHy, concept/region -> newFLJK (class/area).
            try:
                items = self.sina_alt.get_alt_boards(kind, limit_n)
            except Exception as exc:  # noqa: BLE001
                raise ProviderError(
                    f"{primary_error or '东方财富板块接口不可用'}；新浪板块备用源失败：{exc}"
                ) from exc
            fallback_labels = {
                "industry": "行业板块（新浪备用源）",
                "concept": "概念板块（新浪备用源）",
                "region": "地域板块（新浪备用源）",
            }
            return {
                "kind": kind,
                "label": fallback_labels[kind],
                "items": items,
                "trade_date": td,
                "_source": "sina",
                "_source_label": "新浪财经（备用源）",
                "_primary_error": primary_error,
                "_primary_latency_ms": primary_latency,
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return {
                "kind": kind,
                "label": label,
                "items": self.demo.boards(kind, limit_n, td),
                "trade_date": td,
            }

        return self._cached(
            f"sectors:{kind}:{limit_n}",
            ttl,
            "eastmoney_list",
            fetch,
            demo,
            always_try=True,
        )

    @staticmethod
    def sector_stats(members: list[dict[str, Any]], total: int | None = None) -> dict[str, Any]:
        """Breadth-like statistics over the members actually displayed.

        `total` is the full constituent count when known (Sina industry node).
        When total > len(members) the stats cover only the displayed top-N by
        pct change and `partial` is True (shown in the UI as the basis).
        """
        up = sum(1 for item in members if (item.get("pct_chg") or 0) > 0)
        down = sum(1 for item in members if (item.get("pct_chg") or 0) < 0)
        flat = len(members) - up - down
        pcts = [float(item["pct_chg"]) for item in members if item.get("pct_chg") is not None]
        amounts = [float(item["amount"]) for item in members if item.get("amount") is not None]
        if total is not None and total > len(members):
            basis = f"按涨幅排序展示的前 {len(members)} 只（共 {total} 只）"
            partial = True
        elif total is not None:
            basis = f"全部 {len(members)} 只成分股"
            partial = False
        else:
            basis = f"展示的 {len(members)} 只成分股（按涨幅排序的前 {len(members)} 只）"
            partial = True
        return {
            "up": up,
            "down": down,
            "flat": flat,
            "avg_pct": round(sum(pcts) / len(pcts), 2) if pcts else None,
            "amount_total": round(sum(amounts), 2) if amounts else None,
            "basis": basis,
            "partial": partial,
        }

    def get_sector(self, code: str) -> dict[str, Any]:
        board_code = code.strip()
        ttl = self._ttl(30, 300)

        if re.fullmatch(r"(?:new_|gn_|diyu_|hangye_)[A-Za-z0-9_]+", board_code):
            # Sina codes are case-sensitive for some concepts (e.g. gn_CXOgn);
            # preserve the caller's spelling for lookup and canonicalize from info.
            cache_code = board_code.lower()

            def fetch_sina() -> dict[str, Any]:
                td = get_market_status()["trade_date"]
                info = self.sina_alt.get_sector_info(board_code)
                canonical = str(info.get("code") or board_code)
                info["code"] = canonical
                total = self.sina_alt.get_industry_count(canonical)
                members = self.sina_alt.get_industry_members(canonical, 100)
                if total is not None and total < len(members):
                    members = members[:total]
                lead_stock = info.get("lead_stock")
                if not lead_stock and members:
                    first = members[0]
                    lead_stock = {
                        "symbol": first["symbol"],
                        "code": first["code"],
                        "name": first["name"],
                        "pct_chg": first.get("pct_chg"),
                    }
                return {
                    **info,
                    "lead_stock": lead_stock,
                    "members": members,
                    "members_total": total,
                    "members_partial": bool(total is None or total > len(members)),
                    "stats": self.sector_stats(members, total),
                    "trade_date": td,
                    "_source": "sina",
                    "_source_label": "新浪财经（备用源）",
                }

            def demo_sina() -> dict[str, Any]:
                td = get_market_status()["trade_date"]
                members = self.demo.sector_members(td, 20)
                detail = self.demo.sector_detail(board_code, td, members)
                first = members[0] if members else None
                return {
                    **detail,
                    "lead_stock": (
                        {
                            "symbol": first["symbol"],
                            "code": first["code"],
                            "name": first["name"],
                            "pct_chg": first.get("pct_chg"),
                        }
                        if first
                        else None
                    ),
                    "members_total": None,
                    "members_partial": True,
                    "stats": self.sector_stats(members),
                    "trade_date": td,
                }

            return self._cached(f"sector:{cache_code}", ttl, "sina", fetch_sina, demo_sina)

        normalized = board_code.upper()
        if not re.fullmatch(r"BK\d{3,8}", normalized):
            raise ServiceError(
                "板块代码格式应为 BKxxxx、new_xxx（新浪行业）、gn_xxx（新浪概念）、diyu_xxx（新浪地域）或 hangye_xxx"
            )
        board_code = normalized

        def enrich_board(info: dict[str, Any], members: list[dict[str, Any]], td: str) -> dict[str, Any]:
            first = members[0] if members else None
            lead_stock = info.get("lead_stock") or (
                {
                    "symbol": first["symbol"],
                    "code": first["code"],
                    "name": first["name"],
                    "pct_chg": first.get("pct_chg"),
                }
                if first
                else None
            )
            return {
                **info,
                "lead_stock": lead_stock,
                "members": members,
                "members_total": None,
                "members_partial": True,
                "stats": self.sector_stats(members),
                "trade_date": td,
            }

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            members = self.eastmoney.get_board_members(board_code, 20)
            info: dict[str, Any] = {"code": board_code, "name": board_code, "pct_chg": None, "main_inflow": None}
            try:
                info = self.eastmoney.get_board_info(board_code)
            except Exception:  # noqa: BLE001 - name is nice-to-have; members are essential
                pass
            return enrich_board(info, members, td)

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            members = self.demo.sector_members(td, 20)
            return enrich_board(self.demo.sector_detail(board_code, td, members), members, td)

        return self._cached(f"sector:{board_code}", ttl, "eastmoney_list", fetch, demo)

    def get_movers(self, metric: str = "speed", limit: int = 20) -> dict[str, Any]:
        config = {
            "speed": ("f22", "涨速"),
            "change_5m": ("f11", "5分钟涨跌"),
            "amount": ("f6", "成交额"),
        }
        if metric not in config:
            raise ServiceError("metric 仅支持 speed / change_5m / amount")
        fid, label = config[metric]
        limit_n = _limit(limit, 20, 30)
        ttl = self._ttl(15, 300)

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            primary_error: str | None = None
            primary_latency: float | None = None
            if not self.settings.force_demo and self.registry.available("eastmoney_list"):
                started = time.perf_counter()
                try:
                    items = self.eastmoney.get_top(fid, 1, limit_n)
                    return {
                        "metric": metric,
                        "label": label,
                        "items": items,
                        "trade_date": td,
                    }
                except Exception as exc:  # noqa: BLE001
                    primary_error = str(exc)
                    primary_latency = (time.perf_counter() - started) * 1000.0
            try:
                if metric == "amount":
                    items = self.sina_alt.get_rank("amount", limit_n)
                    fallback_label = "成交额（新浪备用源）"
                else:
                    items = self.sina_alt.get_rank("changepercent", limit_n)
                    for item in items:
                        item["speed"] = item.get("pct_chg")
                        item["change_5m"] = item.get("pct_chg")
                    fallback_label = "涨幅榜（新浪备用源）"
            except Exception as exc:  # noqa: BLE001
                raise ProviderError(
                    f"{primary_error or '东方财富异动接口不可用'}；新浪备用源失败：{exc}"
                ) from exc
            return {
                "metric": metric,
                "label": fallback_label,
                "items": items,
                "trade_date": td,
                "_source": "sina",
                "_source_label": "新浪财经（备用源）",
                "_primary_error": primary_error,
                "_primary_latency_ms": primary_latency,
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return {
                "metric": metric,
                "label": label,
                "items": self.demo.movers(metric, limit_n, td),
                "trade_date": td,
            }

        return self._cached(
            f"movers:{metric}:{limit_n}", ttl, "eastmoney_list", fetch, demo, always_try=True
        )

    def get_moneyflow(self, limit: int = 10, period: str = "today") -> dict[str, Any]:
        limit_n = _limit(limit, 10, 20)
        period_n = (period or "today").strip().lower()
        period_labels = {"today": "今日", "3d": "3日", "5d": "5日"}
        if period_n not in period_labels:
            raise ServiceError("period 仅支持 today / 3d / 5d")
        period_label = period_labels[period_n]
        pct_label = "涨跌幅" if period_n == "today" else f"{period_label}涨跌幅"
        ttl = self._ttl(20, 600)

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return {
                "period": period_n,
                "period_label": period_label,
                "pct_label": pct_label,
                "limit": limit_n,
                "inflow": self.eastmoney.get_moneyflow_top(period_n, 1, limit_n),
                "outflow": self.eastmoney.get_moneyflow_top(period_n, 0, limit_n),
                "trade_date": td,
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return {
                "period": period_n,
                "period_label": period_label,
                "pct_label": pct_label,
                "limit": limit_n,
                **self.demo.moneyflow(limit_n, td, period_n),
                "trade_date": td,
            }

        return self._cached(f"moneyflow:{period_n}:{limit_n}", ttl, "eastmoney_list", fetch, demo)

    def get_news(self, limit: int = 30) -> dict[str, Any]:
        limit_n = _limit(limit, 30, 50)
        ttl = self._ttl(30, 300)

        def fetch() -> dict[str, Any]:
            items = self.sina.get_flash(limit_n)
            return {"items": items, "count": len(items)}

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            items = self.demo.news(limit_n, td)
            return {"items": items, "count": len(items)}

        return self._cached(f"news:{limit_n}", ttl, "sina", fetch, demo)

    @staticmethod
    def stock_codes_from_symbols(symbols: list[str]) -> list[str]:
        codes: list[str] = []
        for symbol in symbols:
            inst = get_raw_instrument(symbol) or guess_instrument(symbol)
            if inst is None or inst.get("type") != "stock":
                continue
            code = str(inst.get("code") or "")
            if len(code) == 6 and code.isdigit() and code not in codes:
                codes.append(code)
        return codes[:10]

    ANNOUNCEMENT_IMPORTANCE_RULES: list[tuple[str, tuple[str, ...]]] = [
        (
            "风险与监管",
            (
                "立案", "处罚", "警示函", "监管函", "问询函", "风险提示", "退市", "终止上市",
                "停牌", "复牌", "特别处理", "诉讼", "仲裁", "冻结", "失信", "违规",
            ),
        ),
        ("定期报告", ("年度报告", "半年度报告", "季度报告", "年报", "半年报", "季报")),
        ("业绩预告/快报", ("业绩预告", "业绩快报", "业绩预增", "业绩预亏", "预增", "预亏")),
        ("利润分配/回购", ("利润分配", "权益分派", "分红", "回购")),
        ("股东与股本", ("增持", "减持", "质押", "解除限售", "限售股上市流通")),
        ("资本运作/重组", ("重大资产重组", "资产重组", "收购", "出售资产", "吸收合并", "合并", "分立")),
        ("重大合同/经营", ("重大合同", "中标", "签订", "停产", "复产", "投产", "涨价", "降价")),
        ("再融资", ("向特定对象发行", "非公开发行", "可转换公司债券", "配股", "定增")),
    ]
    NEWS_IMPORTANCE_RULES: list[tuple[str, tuple[str, ...]]] = [
        (
            "公司重大事项",
            (
                "立案", "处罚", "警示函", "问询", "退市", "ST", "停牌", "复牌", "重组", "收购",
                "回购", "分红", "业绩预告", "业绩快报", "预增", "预亏", "减持", "增持", "中标",
                "重大合同", "解禁", "股东大会",
            ),
        ),
        (
            "宏观政策",
            (
                "降准", "降息", "央行", "利率", "关税", "新规", "证监会", "财政部", "发改委",
                "国常会", "MLF", "LPR", "特别国债",
            ),
        ),
        ("市场风险", ("风险提示", "暴跌", "熔断", "暂停交易", "异常波动")),
    ]
    POSITIVE_REPORT_RATINGS: tuple[str, ...] = (
        "买入", "增持", "推荐", "强推", "强烈推荐", "优于大市", "跑赢行业", "审慎增持",
    )

    @staticmethod
    def _classify_by_rules(
        item: dict[str, Any], rules: list[tuple[str, tuple[str, ...]]], fields: tuple[str, ...]
    ) -> dict[str, Any]:
        text = " ".join(str(item.get(field) or "") for field in fields)
        for label, keywords in rules:
            for keyword in keywords:
                if keyword in text:
                    return {
                        **item,
                        "importance": "high",
                        "importance_reason": label,
                        "importance_rule": "keyword",
                    }
        return {**item, "importance": "normal", "importance_reason": None, "importance_rule": "keyword"}

    @classmethod
    def classify_announcement(cls, item: dict[str, Any]) -> dict[str, Any]:
        """Rule-based importance label for announcements (title keyword heuristic).

        This is a transparent keyword rule, not an editorial judgement; callers
        must label it as auto-tagged and never present it as exhaustive.
        """
        return cls._classify_by_rules(item, cls.ANNOUNCEMENT_IMPORTANCE_RULES, ("title",))

    @classmethod
    def classify_news_item(cls, item: dict[str, Any]) -> dict[str, Any]:
        """Rule-based importance label for flash news (title keyword only)."""
        return cls._classify_by_rules(item, cls.NEWS_IMPORTANCE_RULES, ("title",))

    @classmethod
    def classify_report(cls, item: dict[str, Any]) -> dict[str, Any]:
        """Rule-based importance label for research reports (positive rating)."""
        rating = str(item.get("rating") or "")
        if rating and any(token in rating for token in cls.POSITIVE_REPORT_RATINGS):
            return {
                **item,
                "importance": "high",
                "importance_reason": "评级偏积极",
                "importance_rule": "rating",
            }
        return {**item, "importance": "normal", "importance_reason": None, "importance_rule": "rating"}

    def get_announcements(
        self, symbols: list[str] | None = None, page: int = 1, page_size: int = 20
    ) -> dict[str, Any]:
        selected = list(symbols or [])
        page_no = max(1, int(page or 1))
        size = max(1, min(int(page_size or 20), 50))
        codes = self.stock_codes_from_symbols(selected)
        if not codes:
            return {
                "items": [],
                "codes": [],
                "page": page_no,
                "page_size": size,
                "has_more": False,
                "note": "当前没有可查询公告的 A 股股票代码（指数 / ETF / 场外基金 / 港股不查询个股公告）。",
                "trade_date": get_market_status()["trade_date"],
                "source": "eastmoney",
                "source_label": SOURCE_LABELS["eastmoney"],
                "is_demo": False,
                "stale": False,
                "as_of": iso_now(),
            }
        display_symbols = []
        for symbol in selected:
            inst = get_raw_instrument(symbol) or guess_instrument(symbol)
            if inst and inst.get("type") == "stock" and str(inst.get("code")) in codes:
                display_symbols.append(symbol)
        ttl = self._ttl(180, 600)
        key = f"announcements:{','.join(codes)}:p{page_no}:s{size}"

        def fetch() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            raw = self.eastmoney.get_announcements(codes, page=page_no, page_size=size)
            items = [self.classify_announcement(item) for item in raw]
            return {
                "items": items,
                "codes": codes,
                "page": page_no,
                "page_size": size,
                "has_more": len(raw) >= size,
                "trade_date": td,
            }

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            raw = self.demo.announcements(display_symbols, td) if display_symbols else []
            classified = [self.classify_announcement(item) for item in raw]
            start = (page_no - 1) * size
            items = classified[start : start + size]
            return {
                "items": items,
                "codes": codes,
                "page": page_no,
                "page_size": size,
                "has_more": start + size < len(classified),
                "trade_date": td,
            }

        return self._cached(key, ttl, "eastmoney", fetch, demo)

    @staticmethod
    def filter_news_items(
        items: list[dict[str, Any]], keywords: list[str], limit: int = 15
    ) -> list[dict[str, Any]]:
        """Keyword filter over flash-news items (title / summary / tags)."""
        cleaned = [keyword.strip().lower() for keyword in keywords if keyword and keyword.strip()]
        if not cleaned:
            return []
        matched: list[dict[str, Any]] = []
        for item in items:
            text = " ".join(
                [
                    str(item.get("title") or ""),
                    str(item.get("summary") or ""),
                    " ".join(str(tag) for tag in (item.get("tags") or [])),
                ]
            ).lower()
            if any(keyword in text for keyword in cleaned):
                matched.append(item)
                if len(matched) >= limit:
                    break
        return matched

    def get_disclosures(self, symbol: str, limit: int = 15) -> dict[str, Any]:
        """Per-instrument disclosures: announcements (fact) + keyword-matched flash news.

        Announcements are only available for A-share stocks with a 6-digit code
        (Eastmoney). Flash news comes from the cached Sina 7x24 feed and is
        filtered by the instrument name / code only — clearly labelled as a
        keyword match, not a complete news archive.
        """
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金请在「基金」页查看，暂不提供个股公告与快讯聚合。")
            raise NotFoundError(f"未找到标的：{symbol}")
        limit_n = _limit(limit, 15, 30)
        inst_type = inst.get("type")
        name = str(inst.get("name") or inst.get("code") or symbol)
        code = str(inst.get("code") or "")
        td = get_market_status()["trade_date"]

        announcements = self.get_announcements([symbol], page=1, page_size=limit_n)
        announcement_items = list(announcements.get("items") or [])[:limit_n]
        announcement_has_more = bool(announcements.get("has_more"))
        announcement_note = str(announcements.get("note") or "")
        if not announcement_note:
            announcement_note = "公告来自东方财富，仅查询 A 股股票代码；指数、ETF、港股不查询个股公告。"

        scanned_payload = self.get_news(50)
        scanned_items = list(scanned_payload.get("items") or [])
        if inst_type == "index":
            keywords = [name]
            news_note = "指数相关性仅按名称关键词在最近 50 条 7×24 快讯中筛选，可能不完整。"
        elif symbol.startswith("hk."):
            keywords = [kw for kw in dict.fromkeys([name, code]) if kw]
            news_note = "港股公告暂不查询；快讯仅按名称/代码关键词在最近 50 条 7×24 快讯中筛选，可能不完整。"
        elif inst_type != "stock":
            keywords = [kw for kw in dict.fromkeys([name, code]) if kw]
            news_note = "ETF 不查询个股公告；快讯仅按名称/代码关键词在最近 50 条 7×24 快讯中筛选，可能不完整。"
        else:
            keywords = [kw for kw in dict.fromkeys([name, code]) if kw]
            news_note = "快讯仅按名称/代码关键词在最近 50 条 7×24 快讯中筛选，可能不完整；公告以交易所披露原文为准。"
        matched_news = [
            self.classify_news_item(item)
            for item in self.filter_news_items(scanned_items, keywords, limit_n)
        ]

        report_items: list[dict[str, Any]] = []
        report_demo = False
        report_stale = False
        report_has_more = False
        report_page_size = min(limit_n, 20)
        report_source = "eastmoney_report"
        report_label = SOURCE_LABELS["eastmoney_report"]
        if inst_type == "stock" and len(code) == 6 and code.isdigit() and not symbol.startswith("hk."):
            def fetch_reports() -> dict[str, Any]:
                raw = self.eastmoney.get_research_reports(code, report_page_size, page=1)
                items = [self.classify_report(item) for item in raw]
                return {
                    "items": items,
                    "code": code,
                    "has_more": len(raw) >= report_page_size,
                    "page_size": report_page_size,
                }

            def demo_reports() -> dict[str, Any]:
                raw = self.demo.reports(name, code, td, report_page_size, page=1)
                items = [self.classify_report(item) for item in raw]
                return {
                    "items": items,
                    "code": code,
                    "has_more": len(raw) >= report_page_size,
                    "page_size": report_page_size,
                }

            reports_payload = self._cached(
                f"reports:{code}:p1:s{report_page_size}",
                self._ttl(600, 1800),
                "eastmoney_report",
                fetch_reports,
                demo_reports,
            )
            report_items = list(reports_payload.get("items") or [])[:limit_n]
            report_has_more = bool(reports_payload.get("has_more"))
            report_demo = bool(reports_payload.get("is_demo"))
            report_stale = bool(reports_payload.get("stale"))
            report_label = str(reports_payload.get("source_label") or report_label)
            report_note = "研报为机构观点与盈利预测（观点类信息），不构成事实或投资建议；评级、目标价与预测以原报告为准。"
        else:
            report_note = "研报仅支持 A 股股票代码；指数、ETF、港股暂不查询研报。"

        ann_demo = bool(announcements.get("is_demo"))
        news_demo = bool(scanned_payload.get("is_demo"))
        return {
            "symbol": symbol,
            "code": code,
            "name": name,
            "type": inst_type,
            "exchange": inst.get("exchange") or "",
            "asset_class": inst.get("asset_class") or "",
            "currency": inst.get("currency") or ("HKD" if symbol.startswith("hk.") else "CNY"),
            "announcements": {
                "items": announcement_items,
                "count": len(announcement_items),
                "high_count": sum(1 for item in announcement_items if item.get("importance") == "high"),
                "has_more": announcement_has_more,
                "next_offset": len(announcement_items) if announcement_has_more else None,
                "page_size": limit_n,
                "codes": announcements.get("codes") or [],
                "note": announcement_note,
                "importance_note": "重要性为标题关键词规则自动标注（非编辑判断），可能漏标或误标，仅供参考。",
                "source": announcements.get("source") or "eastmoney",
                "source_label": announcements.get("source_label") or SOURCE_LABELS["eastmoney"],
                "is_demo": ann_demo,
                "stale": bool(announcements.get("stale")),
            },
            "news": {
                "items": matched_news,
                "scanned": len(scanned_items),
                "keywords": keywords,
                "matched_count": len(matched_news),
                "high_count": sum(1 for item in matched_news if item.get("importance") == "high"),
                "has_more": False,
                "next_offset": None,
                "page_size": limit_n,
                "note": news_note,
                "importance_note": "快讯重要性为标题关键词规则自动标注（非编辑判断）；仅覆盖最近 50 条快讯中的关键词匹配结果，不提供翻页。",
                "source": scanned_payload.get("source") or "sina",
                "source_label": scanned_payload.get("source_label") or SOURCE_LABELS.get("sina", "新浪财经"),
                "is_demo": news_demo,
                "stale": bool(scanned_payload.get("stale")),
            },
            "reports": {
                "items": report_items,
                "count": len(report_items),
                "high_count": sum(1 for item in report_items if item.get("importance") == "high"),
                "has_more": report_has_more,
                "next_offset": len(report_items) if report_has_more else None,
                "page_size": report_page_size,
                "note": report_note,
                "importance_note": "研报重要性按评级规则自动标注（买入/增持/推荐等偏积极评级视为重要，非编辑判断）。",
                "source": report_source,
                "source_label": report_label,
                "is_demo": report_demo,
                "stale": report_stale,
            },
            "trade_date": td,
            "source": "eastmoney+sina",
            "source_label": "东方财富公告/研报 · 新浪财经快讯",
            "is_demo": ann_demo and news_demo,
            "stale": bool(announcements.get("stale")) or bool(scanned_payload.get("stale")),
            "as_of": iso_now(),
        }

    def get_disclosure_more(
        self, symbol: str, section: str, offset: int = 0, limit: int = 15
    ) -> dict[str, Any]:
        """Load one more page of announcements or research reports.

        Flash news is only a keyword filter over the latest 50 items and is
        intentionally not paginated. Pages are aligned on ``limit`` (offset must
        be a multiple of limit) so the upstream page number is deterministic.
        """
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金请在「基金」页查看，暂不提供个股公告与快讯聚合。")
            raise NotFoundError(f"未找到标的：{symbol}")
        section_name = (section or "").strip().lower()
        if section_name not in {"announcements", "reports"}:
            raise ServiceError("section 仅支持 announcements 或 reports；快讯来自最近 50 条快讯的关键词筛选，不提供翻页")
        limit_n = max(1, min(int(limit or 15), 20))
        offset_n = int(offset or 0)
        if offset_n < 0:
            raise ServiceError("offset 不能为负数")
        if offset_n % limit_n != 0:
            raise ServiceError("offset 必须为 limit 的整数倍（分页按页对齐）")
        page = offset_n // limit_n + 1
        inst_type = inst.get("type")
        code = str(inst.get("code") or "")
        name = str(inst.get("name") or code or symbol)
        td = get_market_status()["trade_date"]

        if section_name == "announcements":
            payload = self.get_announcements([symbol], page=page, page_size=limit_n)
            items = list(payload.get("items") or [])
            has_more = bool(payload.get("has_more")) and len(items) > 0
            note = str(payload.get("note") or "公告来自东方财富，仅查询 A 股股票代码；指数、ETF、港股不查询个股公告。")
            return {
                "symbol": symbol,
                "section": section_name,
                "offset": offset_n,
                "limit": limit_n,
                "page": page,
                "items": items,
                "count": len(items),
                "has_more": has_more,
                "next_offset": offset_n + limit_n if has_more else None,
                "note": note,
                "importance_note": "重要性为标题关键词规则自动标注（非编辑判断），可能漏标或误标，仅供参考。",
                "trade_date": td,
                "source": payload.get("source") or "eastmoney",
                "source_label": payload.get("source_label") or SOURCE_LABELS["eastmoney"],
                "is_demo": bool(payload.get("is_demo")),
                "stale": bool(payload.get("stale")),
                "as_of": iso_now(),
            }

        report_note = "研报为机构观点与盈利预测（观点类信息），不构成事实或投资建议；评级、目标价与预测以原报告为准。"
        if inst_type == "stock" and len(code) == 6 and code.isdigit() and not symbol.startswith("hk."):
            def fetch_reports() -> dict[str, Any]:
                raw = self.eastmoney.get_research_reports(code, limit_n, page=page)
                return {
                    "items": [self.classify_report(item) for item in raw],
                    "code": code,
                    "has_more": len(raw) >= limit_n,
                }

            def demo_reports() -> dict[str, Any]:
                raw = self.demo.reports(name, code, td, limit_n, page=page)
                return {
                    "items": [self.classify_report(item) for item in raw],
                    "code": code,
                    "has_more": len(raw) >= limit_n,
                }

            payload = self._cached(
                f"reports:{code}:p{page}:s{limit_n}",
                self._ttl(600, 1800),
                "eastmoney_report",
                fetch_reports,
                demo_reports,
            )
            items = list(payload.get("items") or [])
            has_more = bool(payload.get("has_more")) and len(items) > 0
            return {
                "symbol": symbol,
                "section": section_name,
                "offset": offset_n,
                "limit": limit_n,
                "page": page,
                "items": items,
                "count": len(items),
                "has_more": has_more,
                "next_offset": offset_n + limit_n if has_more else None,
                "note": report_note,
                "importance_note": "研报重要性按评级规则自动标注（买入/增持/推荐等偏积极评级视为重要，非编辑判断）。",
                "trade_date": td,
                "source": payload.get("source") or "eastmoney_report",
                "source_label": payload.get("source_label") or SOURCE_LABELS["eastmoney_report"],
                "is_demo": bool(payload.get("is_demo")),
                "stale": bool(payload.get("stale")),
                "as_of": iso_now(),
            }

        return {
            "symbol": symbol,
            "section": section_name,
            "offset": offset_n,
            "limit": limit_n,
            "page": page,
            "items": [],
            "count": 0,
            "has_more": False,
            "next_offset": None,
            "note": "研报仅支持 A 股股票代码；指数、ETF、港股暂不查询研报。",
            "importance_note": "研报重要性按评级规则自动标注（非编辑判断）。",
            "trade_date": td,
            "source": "eastmoney_report",
            "source_label": SOURCE_LABELS["eastmoney_report"],
            "is_demo": False,
            "stale": False,
            "as_of": iso_now(),
        }

    @staticmethod
    def flow_windows(rows: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Aggregate daily fund-flow rows into 1 / 3 / 5 / 10 trading-day windows."""
        windows: dict[str, dict[str, Any]] = {}

        def total(selected: list[dict[str, Any]], key: str) -> float | None:
            values = [float(item[key]) for item in selected if item.get(key) is not None]
            return round(sum(values), 2) if values else None

        for n in (1, 3, 5, 10):
            selected = rows[-n:]
            windows[str(n)] = {
                "days": len(selected),
                "start_date": selected[0]["date"] if selected else None,
                "end_date": selected[-1]["date"] if selected else None,
                "main_net": total(selected, "main_net"),
                "super_large_net": total(selected, "super_large_net"),
                "large_net": total(selected, "large_net"),
                "medium_net": total(selected, "medium_net"),
                "small_net": total(selected, "small_net"),
            }
        return windows

    def get_fund_flow(self, symbol: str, days: int = 30) -> dict[str, Any]:
        """Per-stock fund flow: daily rows + 1/3/5/10-day aggregate windows.

        Currently limited to Shanghai/Shenzhen A-share stocks. Primary source is
        Eastmoney fflow/daykline (estimated by order size), with cache/stale and
        clearly-labelled deterministic demo fallback.
        """
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金不提供个股资金流，请前往「基金」页查看。")
            raise NotFoundError(f"未找到标的：{symbol}")
        if inst["type"] != "stock" or symbol.startswith(("hk.", "bj.")):
            raise ServiceError("个股资金流目前仅支持沪深 A 股股票（指数 / ETF / 港股 / 北交所暂不支持）。")
        days_n = max(5, min(int(days), 60))
        ttl = self._ttl(120, 1800)

        def build(rows: list[dict[str, Any]]) -> dict[str, Any]:
            cleaned = sorted(rows, key=lambda item: str(item.get("date") or ""))[-days_n:]
            return {
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "currency": "CNY",
                "days": cleaned,
                "windows": self.flow_windows(cleaned),
                "latest": cleaned[-1] if cleaned else None,
                "note": "主力 = 超大单 + 大单，按成交金额分档估算（东方财富口径），不是真实机构账户；多日窗口为最近 N 个交易日主力净流入之和，占比为当日净流入 ÷ 成交额。",
            }

        def fetch() -> dict[str, Any]:
            return build(self.eastmoney.get_fund_flow(symbol, days_n))

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            return build(self.demo.fund_flow(inst, td, days_n))

        return self._cached(f"fundflow:{symbol}:{days_n}", ttl, "eastmoney_flow", fetch, demo)

    def get_fundamentals(self, symbol: str) -> dict[str, Any]:
        """Company profile + main financial indicators (+ quote valuation) for A shares."""
        inst = self.resolve_instrument(symbol)
        if inst is None:
            if get_raw_fund(symbol) is not None:
                raise ServiceError("场外基金请在「基金」页查看净值与指标，暂不提供 F10 基本面。")
            raise NotFoundError(f"未找到标的：{symbol}")
        if inst["type"] != "stock" or symbol.startswith(("hk.", "bj.")):
            raise ServiceError("基本面摘要目前仅支持沪深 A 股股票（指数 / ETF / 港股 / 北交所暂不支持）。")
        td = get_market_status()["trade_date"]
        ttl = self._ttl(3600, 21600)

        def fetch() -> dict[str, Any]:
            reports = self.eastmoney.get_financial_indicators(symbol, 8)
            try:
                profile = self.eastmoney.get_company_profile(symbol)
            except Exception:  # noqa: BLE001 - profile is optional; financials are essential
                profile = {}
            valuation: dict[str, Any] | None = None
            try:
                quote = self.tencent.get_quotes([symbol]).get(symbol)
                if quote:
                    valuation = {
                        "price": quote.get("price"),
                        "pe": quote.get("pe"),
                        "pb": quote.get("pb"),
                        "total_market_cap": quote.get("total_market_cap"),
                        "float_market_cap": quote.get("float_market_cap"),
                        "timestamp": quote.get("timestamp"),
                    }
            except Exception:  # noqa: BLE001
                valuation = None
            return {
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "currency": "CNY",
                "profile": profile,
                "reports": reports,
                "valuation": valuation,
                "note": "财务数据为报告期累计口径（如三季报为年初至 9 月 30 日累计），按公告日期披露、非实时；估值（PE/PB/市值）来自腾讯行情快照，与财务报告期不同步。数据用于学习研究，不构成投资建议。",
                "trade_date": td,
            }

        def demo() -> dict[str, Any]:
            raw = self.demo.fundamentals(inst, td)
            return {
                "symbol": symbol,
                "code": inst["code"],
                "name": inst["name"],
                "currency": "CNY",
                "profile": raw["profile"],
                "reports": raw["reports"],
                "valuation": None,
                "note": "当前为演示财务数据：仅用于界面演示与流程验证，不代表任何真实公司或真实财务状况。",
                "trade_date": td,
            }

        return self._cached(f"fundamentals:{symbol}", ttl, "eastmoney_f10", fetch, demo)

    @staticmethod
    def financial_medians(items: list[dict[str, Any]]) -> tuple[dict[str, Any], dict[str, int]]:
        """Medians of the latest-report financial metrics over non-null samples.

        Every item may come from a different report period; the caller must
        surface `report_periods`/`period_mixed` so a mixed-period median is not
        mistaken for a like-for-like comparison.
        """
        fields = (
            "revenue_yoy",
            "net_profit_yoy",
            "roe",
            "gross_margin",
            "net_margin",
            "debt_ratio",
        )
        medians: dict[str, Any] = {}
        samples: dict[str, int] = {}
        for field in fields:
            values = [
                float(item[field])
                for item in items
                if item.get(field) is not None and math.isfinite(float(item[field]))
            ]
            samples[field] = len(values)
            medians[field] = round(float(statistics.median(values)), 2) if values else None
        return medians, samples

    def get_sector_fundamentals(self, code: str, limit: int = 10) -> dict[str, Any]:
        """Latest-report F10 snapshot for the top-N displayed A-share members.

        Reuses each member's cached `get_fundamentals` (provider `eastmoney_f10`,
        TTL 1h/6h) so the per-stock cache is shared with the detail tab. Members
        that are not supported (ETF/index/HK/BJ) or fail are returned in
        `skipped` with a reason and excluded from the medians. Selection is the
        displayed top-N by pct change, which is a biased head sample — callers
        must show `basis` and the note.
        """
        sector = self.get_sector(code)
        requested = max(1, min(int(10 if limit is None else limit), 20))
        members = [m for m in (sector.get("members") or []) if m.get("symbol")]
        selected = members[:requested]

        def one(member: dict[str, Any]) -> tuple[dict[str, Any] | None, dict[str, Any] | None]:
            symbol = str(member["symbol"])
            try:
                payload = self.get_fundamentals(symbol)
            except Exception as exc:  # noqa: BLE001 - list keeps other members usable
                return None, {
                    "symbol": symbol,
                    "code": member.get("code"),
                    "name": member.get("name"),
                    "reason": str(exc)[:120],
                }
            reports = payload.get("reports") or []
            latest = reports[0] if reports else {}
            return {
                "symbol": symbol,
                "code": payload.get("code") or member.get("code"),
                "name": payload.get("name") or member.get("name"),
                "pct_chg": member.get("pct_chg"),
                "price": member.get("price"),
                "report_name": latest.get("report_name"),
                "report_date": latest.get("report_date"),
                "notice_date": latest.get("notice_date"),
                "revenue": latest.get("revenue"),
                "revenue_yoy": latest.get("revenue_yoy"),
                "net_profit": latest.get("net_profit"),
                "net_profit_yoy": latest.get("net_profit_yoy"),
                "deducted_profit": latest.get("deducted_profit"),
                "deducted_yoy": latest.get("deducted_yoy"),
                "roe": latest.get("roe"),
                "gross_margin": latest.get("gross_margin"),
                "net_margin": latest.get("net_margin"),
                "debt_ratio": latest.get("debt_ratio"),
                "current_ratio": latest.get("current_ratio"),
                "quick_ratio": latest.get("quick_ratio"),
                "eps": latest.get("eps"),
                "bps": latest.get("bps"),
                "ocf_per_share": latest.get("ocf_per_share"),
                "source": payload.get("source"),
                "source_label": payload.get("source_label"),
                "is_demo": bool(payload.get("is_demo")),
                "stale": bool(payload.get("stale")),
            }, None

        items: list[dict[str, Any]] = []
        skipped: list[dict[str, Any]] = []
        if selected:
            # Per-thread requests serialize on the eastmoney session lock, so a
            # small pool still hides latency without flooding the F10 endpoint.
            workers = min(4, len(selected))
            with ThreadPoolExecutor(max_workers=workers) as pool:
                for item, miss in pool.map(one, selected):
                    if item is not None:
                        items.append(item)
                    if miss is not None:
                        skipped.append(miss)
        order = {str(m["symbol"]): idx for idx, m in enumerate(selected)}
        items.sort(key=lambda item: order.get(str(item["symbol"]), 999))
        skipped.sort(key=lambda item: order.get(str(item.get("symbol")), 999))

        real_count = sum(1 for item in items if not item["is_demo"])
        demo_count = len(items) - real_count
        medians: dict[str, Any] | None = None
        samples: dict[str, int] = {}
        period_list: list[str] = []
        for item in items:
            name = item.get("report_name")
            if name and name not in period_list:
                period_list.append(str(name))
        if items:
            medians, samples = self.financial_medians(items)

        if sector.get("is_demo") or (items and real_count == 0):
            source, source_label = "demo", SOURCE_LABELS["demo"]
            is_demo = True
        elif demo_count > 0:
            source, source_label = "eastmoney_f10", "东方财富（F10） / 部分演示数据"
            is_demo = True
        elif items:
            source, source_label = "eastmoney_f10", SOURCE_LABELS["eastmoney_f10"]
            is_demo = False
        else:
            source, source_label = str(sector.get("source") or "demo"), str(sector.get("source_label") or SOURCE_LABELS["demo"])
            is_demo = bool(sector.get("is_demo"))

        basis = (
            f"按板块展示顺序（涨幅降序）取前 {len(selected)} 只成分股（板块展示 {len(members)} 只"
            + (f"，共 {sector.get('members_total')} 只" if sector.get("members_total") is not None else "")
            + "）"
        )
        periods_note = (
            "各公司取自身最新已披露报告期，混合报告期不能直接横比"
            if len(period_list) > 1
            else "各公司取自身最新已披露报告期（累计口径，如三季报为年初至 9 月末）"
        )
        return {
            "code": sector.get("code") or code,
            "name": sector.get("name") or code,
            "requested": requested,
            "selected": len(selected),
            "items": items,
            "skipped": skipped,
            "medians": medians,
            "median_samples": samples,
            "report_periods": period_list,
            "period_mixed": len(period_list) > 1,
            "basis": basis,
            "partial": True,
            "real_count": real_count,
            "demo_count": demo_count,
            "sector_source": sector.get("source"),
            "sector_source_label": sector.get("source_label"),
            "note": (
                "财务数据为各公司最新已披露报告期的累计口径（如一季报为 1–3 月、三季报为 1–9 月），"
                "按公告日披露、非实时，ROE 未年化；中位数仅统计非空样本（见 median_samples）。"
                "样本为板块展示的涨幅头部成分股，存在选择偏差，不代表全板块；"
                "仅用于学习对比，不构成投资建议。"
            ),
            "trade_date": sector.get("trade_date"),
            "source": source,
            "source_label": source_label,
            "is_demo": is_demo,
            "stale": bool(sector.get("stale")) or any(item["stale"] for item in items),
            "as_of": iso_now(),
        }

    # ---------------------------------------------------------------- watchlist

    def watchlist_payload(
        self, symbols: list[str], meta: dict[str, dict[str, Any]] | None = None
    ) -> dict[str, Any]:
        if not symbols:
            return {
                "items": [],
                "updated_at": iso_now(),
                "market_status": get_market_status(),
                "source": "tencent",
                "source_label": SOURCE_LABELS["tencent"],
                "is_demo": False,
                "stale": False,
                "as_of": iso_now(),
                "trade_date": get_market_status()["trade_date"],
            }
        ttl = self._ttl(10, 300)

        def build_item(symbol: str, inst: dict[str, Any], quote: dict[str, Any], spark: list[float], td: str) -> dict[str, Any]:
            code = inst.get("code") or symbol.split(".")[-1]
            item = {
                "symbol": symbol,
                "code": code,
                "name": inst.get("name") or quote.get("name") or code,
                "type": inst.get("type") or "stock",
                "exchange": inst.get("exchange") or "",
                "asset_class": inst.get("asset_class") or "",
                "currency": quote.get("currency") or inst.get("currency") or "CNY",
                "description": inst.get("description") or "",
                "price": quote.get("price"),
                "change": quote.get("change"),
                "pct_chg": quote.get("pct_chg"),
                "date": td,
                "spark": spark,
                "amount": quote.get("amount"),
                "turnover": quote.get("turnover"),
                "pe": quote.get("pe"),
                "volume": quote.get("volume"),
                "prev_close": quote.get("prev_close"),
                "open": quote.get("open"),
                "high": quote.get("high"),
                "low": quote.get("low"),
                "amplitude": quote.get("amplitude"),
                "volume_ratio": quote.get("volume_ratio"),
                "limit_up": quote.get("limit_up"),
                "limit_down": quote.get("limit_down"),
                "source": "tencent",
                "source_label": SOURCE_LABELS["tencent"],
                "is_demo": False,
            }
            return item

        def fetch() -> dict[str, Any]:
            quotes = self.tencent.get_quotes(symbols)
            items: list[dict[str, Any]] = []
            trade_date = get_market_status()["trade_date"]
            for symbol in symbols:
                inst = self.resolve_instrument(symbol)
                quote = quotes.get(symbol)
                if inst is None or quote is None:
                    continue
                timestamp = quote.get("timestamp")
                td = str(timestamp)[:10] if timestamp else trade_date
                spark: list[float] = []
                try:
                    intraday = self.tencent.get_intraday(symbol)
                    spark = [point["price"] for point in intraday["points"][-30:]]
                except Exception:  # noqa: BLE001
                    pass
                items.append(build_item(symbol, inst, quote, spark, td))
            if not items:
                raise ProviderError("自选实时报价为空")
            return {"items": items, "trade_date": trade_date}

        def demo() -> dict[str, Any]:
            td = get_market_status()["trade_date"]
            items: list[dict[str, Any]] = []
            for symbol in symbols:
                inst = get_raw_instrument(symbol) or guess_instrument(symbol)
                if inst is None:
                    continue
                intraday = self.demo.intraday(symbol, td, inst)
                prev_close = intraday.get("prev_close")
                high = intraday.get("high")
                low = intraday.get("low")
                amplitude = (
                    round((float(high) - float(low)) / float(prev_close) * 100.0, 2)
                    if prev_close and high is not None and low is not None
                    else None
                )
                volume_ratio = round(
                    0.6 + (zlib.crc32(f"{symbol}:{td}:vr".encode("utf-8")) % 250) / 100.0, 2
                )
                quote = {
                    "price": intraday["price"],
                    "change": intraday["change"],
                    "pct_chg": intraday["pct_chg"],
                    "amount": intraday["total_amount"],
                    "turnover": round(
                        0.4 + (zlib.crc32(f"{symbol}:{td}:turn".encode("utf-8")) % 1900) / 100.0, 2
                    ),
                    "pe": (
                        round(8 + (zlib.crc32(f"{symbol}:{td}:pe".encode("utf-8")) % 4200) / 100.0, 2)
                        if inst.get("type") == "stock"
                        else None
                    ),
                    "volume": intraday["total_volume"],
                    "name": inst.get("name"),
                    "prev_close": prev_close,
                    "open": intraday.get("open"),
                    "high": high,
                    "low": low,
                    "amplitude": amplitude,
                    "volume_ratio": volume_ratio,
                    "limit_up": None,
                    "limit_down": None,
                }
                item = build_item(symbol, inst, quote, [point["price"] for point in intraday["points"][-30:]], td)
                item.update({"source": "demo", "source_label": SOURCE_LABELS["demo"], "is_demo": True})
                items.append(item)
            return {"items": items, "trade_date": td}

        payload = self._cached("watchlist:" + ",".join(symbols), ttl, "tencent", fetch, demo)
        payload = {**payload, "updated_at": iso_now(), "market_status": get_market_status()}
        # Group / note / tags live in watchlist.json and are overlaid after the
        # quote cache so metadata edits show up immediately without refetching.
        meta_map = meta or {}
        items: list[dict[str, Any]] = []
        for item in payload.get("items") or []:
            entry = meta_map.get(str(item.get("symbol") or "")) or {}
            raw_tags = entry.get("tags") if isinstance(entry, dict) else None
            tags = [str(tag) for tag in raw_tags] if isinstance(raw_tags, list) else []
            items.append(
                {
                    **item,
                    "group": str(entry.get("group") or "默认分组") if isinstance(entry, dict) else "默认分组",
                    "note": str(entry.get("note") or "") if isinstance(entry, dict) else "",
                    "tags": tags,
                }
            )
        payload["items"] = items
        payload["groups"] = sorted({str(item.get("group") or "默认分组") for item in items})
        return payload
