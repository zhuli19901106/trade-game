from __future__ import annotations

import copy
import json
import math
import re
import threading
import time
import zlib
from datetime import date, datetime, timedelta
from typing import Any, Callable
from zoneinfo import ZoneInfo

import numpy as np
import pandas as pd
import requests

from .catalog import (
    get_raw_instrument,
    list_instruments,
    list_indexes,
)
from .providers import NoDataError, ProviderError, iso_now
from .trading_calendar import describe_calendar, is_trade_day, previous_trade_day

SH_TZ = ZoneInfo("Asia/Shanghai")
SOURCE_LABELS = {
    "tencent": "腾讯行情",
    "eastmoney": "东方财富",
    "eastmoney_list": "东方财富",
    "eastmoney_flow": "东方财富（资金流）",
    "eastmoney_report": "东方财富（研报）",
    "eastmoney_f10": "东方财富（F10）",
    "eastmoney_fund": "东方财富（基金）",
    "sina": "新浪财经",
    "demo": "演示数据",
}
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)

INDEX_STRIP_SYMBOLS = [
    ("sh.000001", "上证指数"),
    ("sz.399001", "深证成指"),
    ("sz.399006", "创业板指"),
    ("sh.000300", "沪深300"),
    ("sh.000905", "中证500"),
    ("sh.000688", "科创50"),
    ("sh.000016", "上证50"),
    ("sh.000852", "中证1000"),
]
INDEX_CODE_MAP = {code: name for code, name in INDEX_STRIP_SYMBOLS}

A_SHARE_FS = "m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23,m:0+t:81+s:2048"
BOARD_FS = {
    "industry": ("m:90+t:2+f:!50", "行业板块"),
    "concept": ("m:90+t:3+f:!50", "概念板块"),
    "region": ("m:90+t:1+f:!50", "地区板块"),
}
EQUITY_FIELDS = "f2,f3,f5,f6,f8,f9,f10,f11,f12,f13,f14,f22,f62,f184"
MEMBER_FIELDS = "f2,f3,f5,f6,f8,f9,f10,f11,f12,f13,f14,f22,f62,f184"
# Money-flow ranking windows. Field ids follow Eastmoney's data-center
# ranking (今日 f62/f184, 3日 f267/f268 + 3日涨跌幅 f127, 5日 f164/f165 +
# 5日涨跌幅 f109); see AkShare stock_fund_flow_individual_rank_em.
MONEYFLOW_PERIODS: dict[str, dict[str, str]] = {
    "today": {
        "fid": "f62",
        "fields": "f2,f3,f12,f13,f14,f62,f184",
        "pct_field": "f3",
        "flow_field": "f62",
        "ratio_field": "f184",
    },
    "3d": {
        "fid": "f267",
        "fields": "f2,f12,f13,f14,f127,f267,f268",
        "pct_field": "f127",
        "flow_field": "f267",
        "ratio_field": "f268",
    },
    "5d": {
        "fid": "f164",
        "fields": "f2,f12,f13,f14,f109,f164,f165",
        "pct_field": "f109",
        "flow_field": "f164",
        "ratio_field": "f165",
    },
}
BOARD_FIELDS = "f2,f3,f12,f14,f62,f128,f136,f140,f141"


# ---------------------------------------------------------------------------
# Time / market status helpers
# ---------------------------------------------------------------------------


def now_shanghai() -> datetime:
    return datetime.now(SH_TZ)


def latest_trade_date(now: datetime | None = None) -> str:
    """Most recent completed/current trading date.

    Uses the bundled A-share calendar (weekends + statutory holidays): before
    the 09:15 auction on a trading day the previous trading day is returned;
    on holidays/weekends the previous trading day is returned.
    """
    now = now or now_shanghai()
    day = now.date()
    minutes = now.hour * 60 + now.minute
    if is_trade_day(day) and minutes >= 9 * 60 + 15:
        return day.isoformat()
    if is_trade_day(day):
        day -= timedelta(days=1)
    return previous_trade_day(day).isoformat()


def get_market_status(now: datetime | None = None) -> dict[str, Any]:
    now = now or now_shanghai()
    trade_day = is_trade_day(now.date())
    minutes = now.hour * 60 + now.minute
    if not trade_day:
        phase, label, is_trading = "closed", "休市", False
    elif minutes < 9 * 60 + 15:
        phase, label, is_trading = "pre_open", "未开盘", False
    elif minutes < 9 * 60 + 30:
        phase, label, is_trading = "auction", "集合竞价", True
    elif minutes < 11 * 60 + 30:
        phase, label, is_trading = "trading", "交易中", True
    elif minutes < 13 * 60:
        phase, label, is_trading = "lunch", "午间休市", False
    elif minutes < 15 * 60:
        phase, label, is_trading = "trading", "交易中", True
    else:
        phase, label, is_trading = "closed", "已收盘", False
    return {
        "phase": phase,
        "label": label,
        "is_trading": is_trading,
        "is_trade_day": trade_day,
        "trade_date": latest_trade_date(now),
        "server_time": now.isoformat(timespec="seconds"),
        "calendar": describe_calendar(now.date()),
    }


def _to_float(value: Any) -> float | None:
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip()
    if text in ("", "-", "--", "null", "None"):
        return None
    try:
        return float(text)
    except ValueError:
        return None


def _fmt_tx_time(raw: str | None) -> str | None:
    if not raw or len(raw) < 14 or not raw[:14].isdigit():
        return None
    return f"{raw[0:4]}-{raw[4:6]}-{raw[6:8]} {raw[8:10]}:{raw[10:12]}:{raw[12:14]}"


def em_symbol(code: Any, market: Any = None) -> str:
    code_str = str(code or "").strip()
    if code_str.startswith(("4", "8", "92")) and len(code_str) == 6:
        return f"bj.{code_str}"
    market_str = str(market) if market is not None else ""
    if market_str == "1":
        return f"sh.{code_str}"
    if market_str == "0":
        return f"sz.{code_str}"
    if code_str.startswith(("5", "6", "9")):
        return f"sh.{code_str}"
    return f"sz.{code_str}"


SMARTBOX_TYPES = {
    "GP-A": ("stock", "A股"),
    "ZS": ("index", "指数"),
    "ETF": ("etf", "ETF"),
    "LOF": ("etf", "LOF基金"),
}
EXCHANGE_NAMES = {"sh": "上交所", "sz": "深交所", "bj": "北交所", "hk": "港交所"}


def parse_smartbox_hint(text: str) -> list[dict[str, Any]]:
    """Parse Tencent smartbox lookup results (code / name / pinyin initials).

    A-share stocks, indices, ETFs and LOFs are kept for sh/sz/bj. Hong Kong
    main-board securities (market ``hk``, type ``GP``) are also kept as
    ``hk.<5-digit code>``; HK warrants/derivatives and RMB dual counters
    (codes starting with 8) are ignored, as are US/bond/fund suggestions.
    """
    results: list[dict[str, Any]] = []
    seen: set[str] = set()
    for hint in re.findall(r'v_hint="([^"]*)"', text or ""):
        for segment in hint.split("^"):
            parts = segment.split("~")
            if len(parts) < 5:
                continue
            market = parts[0].strip().lower()
            code = parts[1].strip()
            raw_name = parts[2]
            pinyin = parts[3].strip().lower()
            tx_type = parts[4].strip()
            if market == "hk":
                if tx_type != "GP" or len(code) != 5 or not code.isdigit() or code.startswith("8"):
                    continue
                symbol = f"hk.{code}"
                inst_type, asset_class, currency = "stock", "港股", "HKD"
                exchange = EXCHANGE_NAMES["hk"]
                description = "港股主板证券（代码 / 名称 / 拼音首字母检索结果，腾讯行情联想）。"
                is_etf_like = False
            elif market in ("sh", "sz", "bj"):
                if len(code) != 6 or not code.isdigit():
                    continue
                mapped = SMARTBOX_TYPES.get(tx_type)
                if mapped is None:
                    continue
                symbol = f"{market}.{code}"
                inst_type, asset_class = mapped
                currency = "CNY"
                exchange = EXCHANGE_NAMES[market]
                description = "全市场代码 / 名称 / 拼音首字母检索结果（腾讯行情联想）。"
                is_etf_like = tx_type in ("ETF", "LOF")
            else:
                continue
            if symbol in seen:
                continue
            seen.add(symbol)
            try:
                name = json.loads(f'"{raw_name}"')
            except Exception:
                name = raw_name
            results.append(
                {
                    "symbol": symbol,
                    "code": code,
                    "name": name or code,
                    "type": inst_type,
                    "exchange": exchange,
                    "asset_class": asset_class,
                    "currency": currency,
                    "description": description,
                    "pinyin": pinyin,
                    "is_etf_like": is_etf_like,
                }
            )
    return results


# ---------------------------------------------------------------------------
# Cache & error classes
# ---------------------------------------------------------------------------


class TTLCache:
    def __init__(self) -> None:
        self._data: dict[str, tuple[Any, float]] = {}
        self._lock = threading.Lock()

    def get(self, key: str) -> tuple[Any, float] | None:
        with self._lock:
            return self._data.get(key)

    def set(self, key: str, value: Any, ts: float | None = None) -> None:
        with self._lock:
            self._data[key] = (value, ts if ts is not None else time.time())

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


# ---------------------------------------------------------------------------
# Tencent provider: real-time snapshots + intraday minute data
# ---------------------------------------------------------------------------


class TencentProvider:
    name = "tencent"

    def __init__(self) -> None:
        self._local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"User-Agent": UA, "Referer": "https://gu.qq.com/"})
            self._local.session = session
        return session

    def get_quotes(self, symbols: list[str]) -> dict[str, dict[str, Any]]:
        if not symbols:
            return {}
        tx_codes = [symbol.replace(".", "") for symbol in symbols]
        url = "https://qt.gtimg.cn/q=" + ",".join(tx_codes)
        response = self._session().get(url, timeout=8)
        response.raise_for_status()
        response.encoding = "gbk"
        text = response.text or ""
        by_tx = {symbol.replace(".", ""): symbol for symbol in symbols}
        result: dict[str, dict[str, Any]] = {}
        for match in re.finditer(r'v_([A-Za-z0-9_]+)="([^"]*)"', text):
            key, payload = match.group(1), match.group(2)
            symbol = by_tx.get(key)
            if not symbol or not payload:
                continue
            parts = payload.split("~")
            is_hk = symbol.startswith("hk.")
            if len(parts) < (50 if is_hk else 49):
                continue

            def num(index: int) -> float | None:
                return _to_float(parts[index]) if index < len(parts) else None

            price = num(3)
            if price is None:
                continue
            timestamp = _fmt_tx_time(parts[30])
            float_cap_yi = num(44)
            total_cap_yi = num(45)
            if is_hk:
                # Tencent HK layout differs from A shares: index 37 is turnover
                # value in HKD (not 万元), 46 is the English name (no PB), 47/48
                # are 52-week high/low (no daily price limits), 63 is GP/GP-FUND.
                result[symbol] = {
                    "symbol": symbol,
                    "name": parts[1] or symbol,
                    "price": price,
                    "prev_close": num(4),
                    "open": num(5),
                    "high": num(33),
                    "low": num(34),
                    "change": num(31),
                    "pct_chg": num(32),
                    "volume": num(6),
                    "amount": num(37),
                    "turnover": None,
                    "pe": num(39),
                    "amplitude": num(43),
                    "float_market_cap": float_cap_yi * 1e8 if float_cap_yi is not None else None,
                    "total_market_cap": total_cap_yi * 1e8 if total_cap_yi is not None else None,
                    "pb": None,
                    "limit_up": None,
                    "limit_down": None,
                    "bids": [],
                    "asks": [],
                    "currency": "HKD",
                    "hk_type": parts[63].strip() if len(parts) > 63 else "",
                    "timestamp": timestamp,
                }
                continue

            # A-share five-level order book: [9..18] bid1..5 (price, volume in
            # lots), [19..28] ask1..5. Indices return zeros and are filtered out.
            bids: list[dict[str, float]] = []
            asks: list[dict[str, float]] = []
            for level in range(5):
                bid_price = num(9 + level * 2)
                bid_volume = num(10 + level * 2)
                ask_price = num(19 + level * 2)
                ask_volume = num(20 + level * 2)
                if bid_price is not None and bid_price > 0:
                    bids.append({"price": bid_price, "volume": bid_volume or 0.0})
                if ask_price is not None and ask_price > 0:
                    asks.append({"price": ask_price, "volume": ask_volume or 0.0})

            amount_wan = num(37)
            item: dict[str, Any] = {
                "symbol": symbol,
                "name": parts[1] or symbol,
                "price": price,
                "prev_close": num(4),
                "open": num(5),
                "high": num(33),
                "low": num(34),
                "change": num(31),
                "pct_chg": num(32),
                "volume": num(6),
                "amount": amount_wan * 10000.0 if amount_wan is not None else None,
                "turnover": num(38),
                "pe": num(39),
                "amplitude": num(43),
                "volume_ratio": num(49),
                "float_market_cap": float_cap_yi * 1e8 if float_cap_yi is not None else None,
                "total_market_cap": total_cap_yi * 1e8 if total_cap_yi is not None else None,
                "pb": num(46),
                "limit_up": num(47),
                "limit_down": num(48),
                "bids": bids,
                "asks": asks,
                "currency": "CNY",
                "timestamp": timestamp,
            }
            # ETF-only quote fields: [61] is instrument kind, [77] provider
            # premium/discount (%), [78] IOPV estimate, [81] latest unit NAV.
            # Only attach these for ETF payloads so stock schemas stay unchanged.
            if len(parts) > 81 and parts[61].strip() == "ETF":
                iopv = num(78)
                premium_pct = num(77)
                if iopv is not None and iopv > 0:
                    item["iopv"] = iopv
                    item["premium_rate"] = round(price / iopv - 1.0, 6)
                elif premium_pct is not None:
                    item["iopv"] = None
                    item["premium_rate"] = round(premium_pct / 100.0, 6)
                else:
                    item["iopv"] = None
                    item["premium_rate"] = None
                item["latest_nav"] = num(81)
            result[symbol] = item
        if not result:
            raise ProviderError("腾讯行情未返回有效报价")
        return result

    def get_recent_trades(self, symbol: str, limit: int = 40) -> list[dict[str, Any]]:
        """Recent tick-by-tick trades for A-share stocks/ETFs (Tencent detail feed).

        The detail feed is paginated (≈70 ticks/page, chronological). We read
        the timeline to learn the page count, then walk backwards until enough
        regular-session ticks are collected. After-hours prints (e.g. ETF
        15:05–15:30) are excluded; results are newest first.
        """
        if symbol.startswith("hk."):
            return []
        tx_code = symbol.replace(".", "")
        session = self._session()
        timeline = session.get(
            "https://stock.gtimg.cn/data/index.php",
            params={"appn": "detail", "action": "timeline", "c": tx_code, "r": int(time.time() * 1000)},
            timeout=8,
        )
        timeline.raise_for_status()
        timeline.encoding = "gbk"
        match = re.search(r'\[(\d+),"([^"]*)"\]', timeline.text or "")
        if not match:
            raise NoDataError(f"腾讯分时成交无时间轴（{symbol}）")
        pages = [segment for segment in match.group(2).split("|") if segment]
        if not pages:
            raise NoDataError(f"腾讯分时成交无数据（{symbol}）")
        collected: list[dict[str, Any]] = []
        for page in range(len(pages) - 1, max(-1, len(pages) - 8), -1):
            response = session.get(
                "https://stock.gtimg.cn/data/index.php",
                params={"appn": "detail", "action": "data", "c": tx_code, "p": page},
                timeout=8,
            )
            response.raise_for_status()
            response.encoding = "gbk"
            body_match = re.search(r'"([^"]*)"', response.text or "")
            body = body_match.group(1) if body_match else ""
            page_trades: list[dict[str, Any]] = []
            for record in body.split("|"):
                parts = record.split("/")
                if len(parts) < 7:
                    continue
                trade_time = parts[1].strip()
                if not re.fullmatch(r"\d{2}:\d{2}:\d{2}", trade_time):
                    continue
                hm = trade_time[:5]
                if not (("09:25" <= hm <= "11:30") or ("13:00" <= hm <= "15:00")):
                    continue
                price = _to_float(parts[2])
                if price is None or price <= 0:
                    continue
                volume = _to_float(parts[4]) or 0.0
                amount = _to_float(parts[5])
                side_raw = parts[6].strip().upper()
                page_trades.append(
                    {
                        "time": trade_time,
                        "price": price,
                        "volume": volume,
                        "amount": round(amount, 2) if amount is not None else None,
                        "side": {"B": "buy", "S": "sell"}.get(side_raw, "neutral"),
                    }
                )
            collected = page_trades + collected
            if len(collected) >= limit:
                break
        if not collected:
            raise NoDataError(f"腾讯分时成交无连续竞价记录（{symbol}）")
        return collected[-limit:][::-1]

    def get_intraday(self, symbol: str) -> dict[str, Any]:
        tx_code = symbol.replace(".", "")
        url = f"https://web.ifzq.gtimg.cn/appstock/app/minute/query?code={tx_code}"
        response = self._session().get(url, timeout=8)
        response.raise_for_status()
        payload = response.json()
        if payload.get("code") not in (0, "0"):
            raise ProviderError(f"腾讯分时返回错误：{payload.get('msg') or payload.get('code')}")
        block = ((payload.get("data") or {}).get(tx_code)) or {}
        data_block = block.get("data") or {}
        raw_points = data_block.get("data") or []
        if not raw_points:
            raise ProviderError(f"腾讯分时未返回数据（{symbol}）")

        is_index = symbol.startswith(("sh.000", "sz.399", "bj.899"))
        is_hk = symbol.startswith("hk.")
        qt_block = block.get("qt") or {}
        qt = qt_block.get(tx_code) if isinstance(qt_block, dict) else None
        prev_close = _to_float(qt[4]) if isinstance(qt, list) and len(qt) > 4 else None

        prev_volume = 0.0
        prev_amount = 0.0
        cum_price_volume = 0.0
        cum_volume = 0.0
        points: list[dict[str, Any]] = []

        for raw in raw_points:
            chunks = str(raw).split()
            if len(chunks) < 4:
                continue
            hhmm = chunks[0]
            if not hhmm.isdigit():
                continue
            numeric_time = int(hhmm)
            if is_hk:
                # HK: 09:30-12:00, 13:00-16:00 plus the closing auction print.
                if not (930 <= numeric_time <= 1200 or 1300 <= numeric_time <= 1620):
                    continue
            elif not (930 <= numeric_time <= 1130 or 1300 <= numeric_time <= 1500):
                continue
            price = _to_float(chunks[1])
            cumulative_volume = _to_float(chunks[2]) or 0.0
            cumulative_amount = _to_float(chunks[3]) or 0.0
            if price is None:
                continue
            delta_volume = max(0.0, cumulative_volume - prev_volume)
            delta_amount = max(0.0, cumulative_amount - prev_amount)
            prev_volume = cumulative_volume
            prev_amount = cumulative_amount

            if is_index:
                if delta_volume > 0:
                    cum_price_volume += price * delta_volume
                    cum_volume += delta_volume
                avg_price = cum_price_volume / cum_volume if cum_volume > 0 else price
            else:
                # A-share minute volume is in lots (100 shares); HK is in shares.
                volume_unit = 1.0 if is_hk else 100.0
                avg_price = (
                    cumulative_amount / (cumulative_volume * volume_unit)
                    if cumulative_volume > 0 and cumulative_amount > 0
                    else price
                )
            if avg_price is None or not math.isfinite(avg_price):
                avg_price = price
            points.append(
                {
                    "time": f"{hhmm[:2]}:{hhmm[2:]}",
                    "price": round(price, 4),
                    "avg_price": round(avg_price, 4),
                    "volume": int(round(delta_volume)),
                    "amount": round(delta_amount, 2),
                }
            )

        if not points:
            raise ProviderError(f"腾讯分时过滤后为空（{symbol}）")

        date_raw = str(data_block.get("date") or "")
        if len(date_raw) == 8 and date_raw.isdigit():
            trade_date = f"{date_raw[:4]}-{date_raw[4:6]}-{date_raw[6:8]}"
        else:
            trade_date = get_market_status()["trade_date"]

        first = points[0]
        last = points[-1]
        prev_close = prev_close or first["price"]
        change = last["price"] - prev_close
        pct_chg = (change / prev_close * 100.0) if prev_close else 0.0
        prices = [point["price"] for point in points]
        return {
            "trade_date": trade_date,
            "prev_close": round(prev_close, 4),
            "open": first["price"],
            "high": max(prices),
            "low": min(prices),
            "price": last["price"],
            "change": round(change, 4),
            "pct_chg": round(pct_chg, 2),
            "points": points,
            "total_volume": int(round(prev_volume)),
            "total_amount": round(prev_amount, 2),
        }

    def search(self, query: str) -> list[dict[str, Any]]:
        term = (query or "").strip()
        if not term:
            return []
        response = self._session().get(
            "https://smartbox.gtimg.cn/s3/",
            params={"v": "2", "q": term, "t": "all"},
            timeout=5,
        )
        response.raise_for_status()
        results = parse_smartbox_hint(response.text)
        # smartbox marks HK stocks and HK funds/ETFs/REITs both as "GP"; a
        # single batch quote tells them apart (field 63: GP vs GP-FUND) and
        # also yields the exchange's preferred display name.
        hk_items = [item for item in results if item["symbol"].startswith("hk.")][:12]
        if hk_items:
            try:
                quotes = self.get_quotes([item["symbol"] for item in hk_items])
            except Exception:  # noqa: BLE001 - classification is best-effort
                quotes = {}
            for item in hk_items:
                quote = quotes.get(item["symbol"])
                if not quote:
                    continue
                if quote.get("name"):
                    item["name"] = str(quote["name"])
                if quote.get("hk_type") == "GP-FUND":
                    item["type"] = "etf"
                    item["asset_class"] = "港股基金"
                    item["description"] = "港股基金 / ETF / REIT（腾讯行情分类 GP-FUND，代码 / 名称 / 拼音首字母检索结果）。"
                    item["is_etf_like"] = True
        return results

    def get_daily_kline(
        self, inst: dict[str, Any], start: str, end: str, adjust: str = "qfq"
    ) -> pd.DataFrame:
        """Daily candles for Hong Kong securities via Tencent fqkline endpoints.

        qfq/hfq use ``hkfqkline/get`` which ignores the start parameter and
        returns the latest ``count`` bars ending at ``end``; we page backwards
        and filter locally. Unadjusted bars use ``fqkline/get`` (which honours
        start/end). HK kline amounts are in 万港元 when present.
        """
        symbol = str(inst.get("symbol") or "")
        if not symbol.startswith("hk."):
            raise NoDataError(f"腾讯日线仅用于港股动态标的（{symbol}）")
        tx_code = symbol.replace(".", "")
        start_date = date.fromisoformat(start)
        end_date = date.fromisoformat(end)
        count = 1200
        rows_by_date: dict[str, list[Any]] = {}
        cursor_end = end_date
        for _ in range(6):
            if adjust == "none":
                endpoint = "fqkline/get"
                param = f"{tx_code},day,{start},{cursor_end.isoformat()},{count},"
            else:
                endpoint = "hkfqkline/get"
                param = f"{tx_code},day,{start},{cursor_end.isoformat()},{count},{adjust}"
            response = self._session().get(
                f"https://web.ifzq.gtimg.cn/appstock/app/{endpoint}",
                params={"param": param},
                timeout=10,
            )
            response.raise_for_status()
            payload = response.json()
            block = (payload.get("data") or {}).get(tx_code) or {}
            if not isinstance(block, dict):
                raise ProviderError(f"腾讯日线返回格式异常（{symbol}）")
            raw_rows = None
            for key in (f"{adjust}day", "day"):
                if isinstance(block.get(key), list) and block.get(key):
                    raw_rows = block[key]
                    break
            if not raw_rows:
                break
            page_dates: list[date] = []
            for row in raw_rows:
                if not isinstance(row, list) or len(row) < 6:
                    continue
                try:
                    day = date.fromisoformat(str(row[0])[:10])
                except ValueError:
                    continue
                page_dates.append(day)
                rows_by_date[day.isoformat()] = row
            if not page_dates:
                break
            earliest = min(page_dates)
            if earliest <= start_date:
                break
            next_end = earliest - timedelta(days=1)
            if next_end >= cursor_end:
                break
            cursor_end = next_end

        if not rows_by_date:
            raise NoDataError(f"腾讯日线未返回港股数据（{symbol}）")

        records: list[dict[str, Any]] = []
        for day_str in sorted(rows_by_date):
            day = date.fromisoformat(day_str)
            if day < start_date or day > end_date:
                continue
            row = rows_by_date[day_str]
            open_p = _to_float(row[1])
            close_p = _to_float(row[2])
            high_p = _to_float(row[3])
            low_p = _to_float(row[4])
            if open_p is None or close_p is None or high_p is None or low_p is None:
                continue
            amount = None
            # hkfqkline rows: [date, open, close, high, low, volume,
            # {corporate action}, turnover_pct, amount(万 HKD), ...]
            if len(row) > 8:
                amount_wan = _to_float(row[8])
                if amount_wan is not None:
                    amount = round(amount_wan * 10000.0, 2)
            records.append(
                {
                    "date": day_str,
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": close_p,
                    "volume": _to_float(row[5]),
                    "amount": amount,
                }
            )
        if not records:
            raise NoDataError(f"腾讯日线在所选区间内无港股数据（{symbol}）")
        frame = pd.DataFrame(records)
        frame["pct_chg"] = (frame["close"].pct_change() * 100.0).round(4)
        return frame[["date", "open", "high", "low", "close", "volume", "amount", "pct_chg"]]

    def get_minute_kline(self, symbol: str, period: str = "m5", limit: int = 320) -> list[dict[str, Any]]:
        """Minute K bars for A-share stocks / ETFs / indices (Tencent mkline).

        Note: ``web.ifzq.gtimg.cn`` currently 301-redirects to an unreachable
        ``web3`` host, so this calls ``ifzq.gtimg.cn`` directly. Row layout:
        ``[YYYYMMDDHHMM, open, close, high, low, volume, {}, ...]``. The last
        numeric field is not documented reliably, so ``amount`` stays None
        (filled truthfully as null instead of guessing). Hong Kong symbols are
        not covered by this endpoint.
        """
        if period not in {"m1", "m5", "m15", "m30", "m60"}:
            raise NoDataError(f"不支持的分钟周期：{period}")
        if symbol.startswith("hk."):
            raise NoDataError(f"腾讯分钟 K 暂不支持港股（{symbol}）")
        tx_code = symbol.replace(".", "")
        count = max(60, min(int(limit), 640))
        response = self._session().get(
            "https://ifzq.gtimg.cn/appstock/app/kline/mkline",
            params={"param": f"{tx_code},{period},,{count}"},
            timeout=10,
        )
        response.raise_for_status()
        payload = response.json()
        data = payload.get("data")
        block = data.get(tx_code) if isinstance(data, dict) else None
        rows = block.get(period) if isinstance(block, dict) else None
        if not isinstance(rows, list) or not rows:
            raise NoDataError(f"腾讯分钟 K 未返回数据（{symbol}, {period}）")
        bars: list[dict[str, Any]] = []
        for row in rows:
            if not isinstance(row, list) or len(row) < 6:
                continue
            stamp = str(row[0]).strip()
            if len(stamp) != 12 or not stamp.isdigit():
                continue
            open_p = _to_float(row[1])
            close_p = _to_float(row[2])
            high_p = _to_float(row[3])
            low_p = _to_float(row[4])
            if open_p is None or close_p is None or high_p is None or low_p is None:
                continue
            bars.append(
                {
                    "date": f"{stamp[0:4]}-{stamp[4:6]}-{stamp[6:8]} {stamp[8:10]}:{stamp[10:12]}",
                    "open": open_p,
                    "high": high_p,
                    "low": low_p,
                    "close": close_p,
                    "volume": _to_float(row[5]),
                    "amount": None,
                    "pct_chg": None,
                }
            )
        if not bars:
            raise NoDataError(f"腾讯分钟 K 清洗后为空（{symbol}, {period}）")
        bars.sort(key=lambda bar: bar["date"])
        deduped: dict[str, dict[str, Any]] = {}
        for bar in bars:
            deduped[bar["date"]] = bar
        return list(deduped.values())


# ---------------------------------------------------------------------------
# Eastmoney realtime provider: breadth, pools, boards, movers, flows, notices
# ---------------------------------------------------------------------------


class EastmoneyRealtimeProvider:
    name = "eastmoney"

    def __init__(self) -> None:
        self._local = threading.local()
        self._request_lock = threading.Lock()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"User-Agent": UA, "Referer": "https://quote.eastmoney.com/"})
            self._local.session = session
        return session

    def _get_json(self, url: str) -> dict[str, Any]:
        # Serialize Eastmoney calls to avoid request bursts (its push2 endpoint
        # rate-limits aggressively) and keep each request on one thread's session.
        with self._request_lock:
            response = self._session().get(url, timeout=8)
        response.raise_for_status()
        payload = response.json()
        rc = payload.get("rc", 0)
        if rc not in (0, "0"):
            raise ProviderError(f"东方财富接口返回错误 rc={rc}")
        return payload

    def _clist(
        self,
        fs: str,
        fields: str,
        *,
        fid: str = "f3",
        po: int = 1,
        pz: int = 20,
    ) -> list[dict[str, Any]]:
        url = (
            "https://push2.eastmoney.com/api/qt/clist/get?"
            f"pn=1&pz={pz}&po={po}&np=1&fltt=2&invt=2&fid={fid}&fs={fs}&fields={fields}"
        )
        payload = self._get_json(url)
        diff = (payload.get("data") or {}).get("diff")
        if not diff:
            raise ProviderError("东方财富榜单未返回数据")
        return diff

    @staticmethod
    def _equity_item(item: dict[str, Any]) -> dict[str, Any]:
        code = str(item.get("f12") or "")
        symbol = em_symbol(code, item.get("f13"))
        return {
            "symbol": symbol,
            "code": code,
            "name": item.get("f14") or code,
            "price": _to_float(item.get("f2")),
            "pct_chg": _to_float(item.get("f3")),
            "volume": _to_float(item.get("f5")),
            "amount": _to_float(item.get("f6")),
            "turnover": _to_float(item.get("f8")),
            "pe": _to_float(item.get("f9")),
            "volume_ratio": _to_float(item.get("f10")),
            "change_5m": _to_float(item.get("f11")),
            "speed": _to_float(item.get("f22")),
            "main_inflow": _to_float(item.get("f62")),
            "main_inflow_ratio": _to_float(item.get("f184")),
        }

    def get_top(self, fid: str, po: int, limit: int) -> list[dict[str, Any]]:
        diff = self._clist(A_SHARE_FS, EQUITY_FIELDS, fid=fid, po=po, pz=limit)
        return [self._equity_item(item) for item in diff[:limit]]

    def get_moneyflow_top(self, period: str, po: int, limit: int) -> list[dict[str, Any]]:
        """Stock money-flow ranking for today / 3d / 5d windows.

        Multi-day rows have no intraday fields (volume/amount/turnover/pe/
        speed/change_5m are None); pct_chg is the window's cumulative change
        (f3 today, f127 3-day, f109 5-day), not today's change.
        """
        spec = MONEYFLOW_PERIODS.get(period)
        if spec is None:
            raise ProviderError(f"不支持的东方财富资金流周期：{period}")
        diff = self._clist(A_SHARE_FS, spec["fields"], fid=spec["fid"], po=po, pz=limit)
        items: list[dict[str, Any]] = []
        for item in diff[:limit]:
            code = str(item.get("f12") or "")
            items.append(
                {
                    "symbol": em_symbol(code, item.get("f13")),
                    "code": code,
                    "name": item.get("f14") or code,
                    "price": _to_float(item.get("f2")),
                    "pct_chg": _to_float(item.get(spec["pct_field"])),
                    "volume": None,
                    "amount": None,
                    "turnover": None,
                    "pe": None,
                    "volume_ratio": None,
                    "change_5m": None,
                    "speed": None,
                    "main_inflow": _to_float(item.get(spec["flow_field"])),
                    "main_inflow_ratio": _to_float(item.get(spec["ratio_field"])),
                }
            )
        return items

    def get_boards(self, kind: str, limit: int) -> list[dict[str, Any]]:
        fs, _label = BOARD_FS[kind]
        diff = self._clist(fs, BOARD_FIELDS, fid="f3", po=1, pz=limit)
        items: list[dict[str, Any]] = []
        for item in diff[:limit]:
            lead_code = str(item.get("f140") or "")
            lead_name = item.get("f128")
            lead_stock = None
            if lead_code and lead_name:
                lead_stock = {
                    "symbol": em_symbol(lead_code, item.get("f141")),
                    "code": lead_code,
                    "name": lead_name,
                    "pct_chg": _to_float(item.get("f136")),
                }
            items.append(
                {
                    "code": item.get("f12"),
                    "name": item.get("f14"),
                    "pct_chg": _to_float(item.get("f3")),
                    "main_inflow": _to_float(item.get("f62")),
                    "lead_stock": lead_stock,
                }
            )
        return items

    def get_board_members(self, code: str, limit: int) -> list[dict[str, Any]]:
        diff = self._clist(f"b:{code}+f:!50", MEMBER_FIELDS, fid="f3", po=1, pz=limit)
        return [self._equity_item(item) for item in diff[:limit]]

    def get_board_info(self, code: str) -> dict[str, Any]:
        url = (
            "https://push2.eastmoney.com/api/qt/stock/get?fltt=2&invt=2"
            f"&secid=90.{code}&fields=f43,f57,f58,f62,f170,f171,f104,f105,f106"
        )
        payload = self._get_json(url)
        data = payload.get("data") or {}
        if not data:
            raise ProviderError("板块信息为空")
        return {
            "code": str(data.get("f57") or code),
            "name": str(data.get("f58") or code),
            "pct_chg": _to_float(data.get("f170")),
            "main_inflow": _to_float(data.get("f62")),
        }

    def get_breadth_raw(self, trade_date: str) -> dict[str, Any]:
        ulist_url = (
            "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2"
            "&secids=1.000001,0.399001,0.399006,0.899050"
            "&fields=f2,f3,f4,f6,f12,f13,f14,f104,f105,f106"
        )
        ulist_payload = self._get_json(ulist_url)
        diff = (ulist_payload.get("data") or {}).get("diff") or []
        by_code = {str(item.get("f12")): item for item in diff}
        markets = [
            ("沪市", "000001"),
            ("深市", "399001"),
            ("北证", "899050"),
        ]
        by_market: list[dict[str, Any]] = []
        total_up = total_down = total_flat = 0
        for label, code in markets:
            item = by_code.get(code) or {}
            up = int(_to_float(item.get("f104")) or 0)
            down = int(_to_float(item.get("f105")) or 0)
            flat = int(_to_float(item.get("f106")) or 0)
            total_up += up
            total_down += down
            total_flat += flat
            by_market.append({"name": label, "up": up, "down": down, "flat": flat})
        if total_up + total_down + total_flat == 0:
            raise ProviderError("东方财富涨跌家数返回为空")

        amount_total = 0.0
        for code in ("000001", "399001"):
            amount = _to_float((by_code.get(code) or {}).get("f6"))
            if amount:
                amount_total += amount
        pcts = [
            _to_float((by_code.get(code) or {}).get("f3"))
            for code in ("000001", "399001", "399006")
        ]
        valid_pcts = [value for value in pcts if value is not None]
        index_pct_avg = sum(valid_pcts) / len(valid_pcts) if valid_pcts else 0.0

        date_compact = trade_date.replace("-", "")
        base = "https://push2ex.eastmoney.com"

        def pool_count(path: str, extra: str) -> tuple[int, list[dict[str, Any]]]:
            url = (
                f"{base}/{path}?ut=7eea3edcaed734bea9cbfc24409ed989&dpt=wz.ztzt"
                f"&Pageindex=0&pagesize=200&{extra}&date={date_compact}"
            )
            payload = self._get_json(url)
            data = payload.get("data") or {}
            return int(_to_float(data.get("tc")) or 0), (data.get("pool") or [])

        limit_up, zt_pool = pool_count("getTopicZTPool", "sort=fbt:asc")
        limit_down, _dt_pool = pool_count("getTopicDTPool", "sort=fund:asc")
        broken, _zb_pool = pool_count("getTopicZBPool", "pageindex=0&pagesize=200&sort=fbt:asc")

        boards = [
            int(_to_float(item.get("lbc")) or 0)
            for item in zt_pool
            if _to_float(item.get("lbc")) is not None
        ]
        multi_board = sum(1 for value in boards if value >= 2)
        max_board = max(boards) if boards else 0

        return {
            "trade_date": trade_date,
            "up": total_up,
            "down": total_down,
            "flat": total_flat,
            "by_market": by_market,
            "limit_up": limit_up,
            "limit_down": limit_down,
            "broken_limit_up": broken,
            "multi_board": multi_board,
            "max_board": max_board,
            "amount_total": round(amount_total, 2),
            "index_pct_avg": round(index_pct_avg, 2),
        }

    def get_announcements(
        self, codes: list[str], page: int = 1, page_size: int = 20
    ) -> list[dict[str, Any]]:
        if not codes:
            return []
        page_no = max(1, int(page or 1))
        size = max(1, min(int(page_size or 20), 50))
        url = (
            "https://np-anotice-stock.eastmoney.com/api/security/ann?"
            f"sr=-1&page_size={size}&page_index={page_no}&ann_type=A&client_source=web&f_node=0"
            f"&stock_list={','.join(codes)}"
        )
        payload = self._get_json(url)
        raw_list = (payload.get("data") or {}).get("list") or []
        items: list[dict[str, Any]] = []
        for entry in raw_list:
            stocks = []
            for code_entry in entry.get("codes") or []:
                code = str(code_entry.get("stock_code") or "")
                market = code_entry.get("market_code")
                stocks.append(
                    {
                        "symbol": em_symbol(code, market),
                        "code": code,
                        "name": code_entry.get("short_name") or code,
                    }
                )
            columns = entry.get("columns") or []
            category = columns[0].get("column_name") if columns else None
            first_code = stocks[0]["code"] if stocks else ""
            art_code = entry.get("art_code") or ""
            url = (
                f"https://data.eastmoney.com/notices/detail/{first_code}/{art_code}.html"
                if first_code and art_code
                else None
            )
            items.append(
                {
                    "id": art_code,
                    "title": entry.get("title") or entry.get("title_ch") or "",
                    "published_at": entry.get("notice_date") or entry.get("display_time"),
                    "display_time": entry.get("display_time"),
                    "url": url,
                    "category": category,
                    "stocks": stocks,
                }
            )
        return items

    def get_research_reports(self, code: str, limit: int = 8, page: int = 1) -> list[dict[str, Any]]:
        """Recent sell-side research reports for an A-share stock (Eastmoney reportapi)."""
        end = date.today()
        begin = end - timedelta(days=365)
        size = max(1, min(int(limit), 20))
        page_no = max(1, int(page or 1))
        response = self._session().get(
            "https://reportapi.eastmoney.com/report/list",
            params={
                "industryCode": "*",
                "pageSize": size,
                "industry": "*",
                "rating": "",
                "ratingChange": "",
                "beginTime": begin.isoformat(),
                "endTime": end.isoformat(),
                "pageNo": page_no,
                "fields": "",
                "qType": 0,
                "orgCode": "",
                "code": code,
                "rcode": "",
                "p": page_no,
                "pageNum": page_no,
            },
            headers={"Referer": "https://data.eastmoney.com/"},
            timeout=8,
        )
        response.raise_for_status()
        payload = response.json()
        raw_list = payload.get("data") or []
        if not isinstance(raw_list, list):
            raise ProviderError("东方财富研报返回格式异常")
        items: list[dict[str, Any]] = []
        for entry in raw_list[:limit]:
            info_code = str(entry.get("infoCode") or "")
            published = str(entry.get("publishDate") or "")[:10] or None
            rating = entry.get("emRatingName") or entry.get("sRatingName") or None
            items.append(
                {
                    "id": info_code or f"{code}-{published}",
                    "title": entry.get("title") or "",
                    "org": entry.get("orgSName") or entry.get("orgName") or "",
                    "published_at": published,
                    "rating": rating,
                    "s_rating": entry.get("sRatingName") or None,
                    "eps_this": _to_float(entry.get("predictThisYearEps")),
                    "pe_this": _to_float(entry.get("predictThisYearPe")),
                    "eps_next": _to_float(entry.get("predictNextYearEps")),
                    "pe_next": _to_float(entry.get("predictNextYearPe")),
                    "industry": entry.get("indvInduName") or None,
                    "researcher": entry.get("researcher") or None,
                    "url": (
                        f"https://data.eastmoney.com/report/info/{info_code}.html"
                        if info_code
                        else None
                    ),
                }
            )
        if not items:
            # No reports in the window is a valid answer, not a provider error.
            return []
        return items

    @staticmethod
    def _flow_secid(symbol: str) -> str:
        prefix, _, code = symbol.partition(".")
        if prefix == "sh":
            return f"1.{code}"
        if prefix == "sz":
            return f"0.{code}"
        raise ProviderError("个股资金流目前仅支持沪深 A 股")

    def get_fund_flow(self, symbol: str, days: int = 30) -> list[dict[str, Any]]:
        """Daily stock fund-flow rows (Eastmoney fflow/daykline).

        Kline columns: date, main_net, small_net, medium_net, large_net,
        super_large_net, main_ratio, small_ratio, medium_ratio, large_ratio,
        super_large_ratio, close, pct_chg (amounts in CNY; ratios in %).

        Primary host is push2his.eastmoney.com: as observed on 2026-12-21 the
        push2 host only returns the latest single row even with lmt=60, while
        push2his returns the full requested history (lmt=5/30/60 verified).
        push2 is kept only as a last-resort fallback (single latest row) so a
        temporary push2his block can still provide today's real snapshot.
        """
        secid = self._flow_secid(symbol)
        limit = max(5, min(int(days), 60))
        params = (
            f"lmt={limit}&klt=101&secid={secid}&fields1=f1,f2,f3,f7"
            "&fields2=f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65"
        )
        urls = [
            "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?" + params,
            "https://push2.eastmoney.com/api/qt/stock/fflow/daykline/get?" + params,
        ]
        payload: dict[str, Any] | None = None
        last_error: Exception | None = None
        for url in urls:
            try:
                candidate = self._get_json(url)
            except Exception as exc:  # noqa: BLE001 - try next host
                last_error = exc
                continue
            data = candidate.get("data") or {}
            raw_candidate = data.get("klines") or []
            if raw_candidate:
                payload = candidate
                break
        if payload is None:
            if last_error is not None:
                raise last_error
            raise ProviderError("东方财富个股资金流未返回数据")
        data = payload.get("data") or {}
        raw = data.get("klines") or []
        rows: list[dict[str, Any]] = []
        for line in raw:
            parts = str(line).split(",")
            if len(parts) < 13:
                continue
            rows.append(
                {
                    "date": parts[0],
                    "main_net": _to_float(parts[1]),
                    "small_net": _to_float(parts[2]),
                    "medium_net": _to_float(parts[3]),
                    "large_net": _to_float(parts[4]),
                    "super_large_net": _to_float(parts[5]),
                    "main_ratio": _to_float(parts[6]),
                    "small_ratio": _to_float(parts[7]),
                    "medium_ratio": _to_float(parts[8]),
                    "large_ratio": _to_float(parts[9]),
                    "super_large_ratio": _to_float(parts[10]),
                    "close": _to_float(parts[11]),
                    "pct_chg": _to_float(parts[12]),
                }
            )
        if not rows:
            raise ProviderError("东方财富个股资金流未返回数据")
        rows.sort(key=lambda item: item["date"])
        return rows[-limit:]

    @staticmethod
    def _f10_code(symbol: str) -> str:
        prefix, _, code = symbol.partition(".")
        mapping = {"sh": "SH", "sz": "SZ"}
        if prefix not in mapping or len(code) != 6 or not code.isdigit():
            raise ProviderError("F10 基本面目前仅支持沪深 A 股")
        return f"{mapping[prefix]}{code}"

    def _f10_get(self, url: str, params: dict[str, Any]) -> dict[str, Any]:
        response = self._session().get(
            url,
            params=params,
            headers={"Referer": "https://emweb.securities.eastmoney.com/"},
            timeout=9,
        )
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, dict):
            raise ProviderError("东方财富 F10 返回格式异常")
        return payload

    def get_company_profile(self, symbol: str) -> dict[str, Any]:
        """Company survey from Eastmoney F10 (CompanySurvey/PageAjax)."""
        f10 = self._f10_code(symbol)
        payload = self._f10_get(
            "https://emweb.securities.eastmoney.com/PC_HSF10/CompanySurvey/PageAjax",
            {"code": f10},
        )
        jbzl = (payload.get("jbzl") or [{}])[0] if isinstance(payload.get("jbzl"), list) else {}
        fxxg = (payload.get("fxxg") or [{}])[0] if isinstance(payload.get("fxxg"), list) else {}

        def pick(source: dict[str, Any], key: str) -> Any:
            value = source.get(key)
            if isinstance(value, str):
                value = value.strip()
                return value or None
            return value

        def date_only(source: dict[str, Any], key: str) -> str | None:
            value = pick(source, key)
            return str(value)[:10] if value else None

        return {
            "org_name": pick(jbzl, "ORG_NAME"),
            "org_name_en": pick(jbzl, "ORG_NAME_EN"),
            "former_name": pick(jbzl, "FORMERNAME"),
            "industry": pick(jbzl, "EM2016"),
            "industry_csrc": pick(jbzl, "INDUSTRYCSRC1"),
            "market": pick(jbzl, "TRADE_MARKET"),
            "security_type": pick(jbzl, "SECURITY_TYPE"),
            "chairman": pick(jbzl, "CHAIRMAN"),
            "president": pick(jbzl, "PRESIDENT"),
            "legal_person": pick(jbzl, "LEGAL_PERSON"),
            "secretary": pick(jbzl, "SECRETARY"),
            "reg_capital": _to_float(pick(jbzl, "REG_CAPITAL")),
            "employees": int(_to_float(pick(jbzl, "EMP_NUM")) or 0) or None,
            "website": pick(jbzl, "ORG_WEB"),
            "email": pick(jbzl, "ORG_EMAIL"),
            "phone": pick(jbzl, "ORG_TEL"),
            "address": pick(jbzl, "ADDRESS"),
            "reg_address": pick(jbzl, "REG_ADDRESS"),
            "province": pick(jbzl, "PROVINCE"),
            "profile": pick(jbzl, "ORG_PROFILE"),
            "business_scope": pick(jbzl, "BUSINESS_SCOPE"),
            "found_date": date_only(fxxg, "FOUND_DATE"),
            "listing_date": date_only(fxxg, "LISTING_DATE"),
            "issue_price": _to_float(pick(fxxg, "ISSUE_PRICE")),
        }

    def get_financial_indicators(self, symbol: str, limit: int = 8) -> list[dict[str, Any]]:
        """Main financial indicators by report period (Eastmoney F10 ZYZBAjaxNew type=0)."""
        f10 = self._f10_code(symbol)
        payload = self._f10_get(
            "https://emweb.securities.eastmoney.com/PC_HSF10/NewFinanceAnalysis/ZYZBAjaxNew",
            {"type": "0", "code": f10},
        )
        raw_list = payload.get("data") or []
        if not isinstance(raw_list, list):
            raise ProviderError("东方财富 F10 财务指标返回格式异常")
        reports: list[dict[str, Any]] = []
        for row in raw_list[: max(1, min(int(limit), 12))]:
            if not isinstance(row, dict):
                continue
            reports.append(
                {
                    "report_date": str(row.get("REPORT_DATE") or "")[:10] or None,
                    "report_name": row.get("REPORT_DATE_NAME") or row.get("REPORT_TYPE") or "",
                    "notice_date": str(row.get("NOTICE_DATE") or "")[:10] or None,
                    "eps": _to_float(row.get("EPSJB")),
                    "bps": _to_float(row.get("BPS")),
                    "ocf_per_share": _to_float(row.get("MGJYXJJE")),
                    "revenue": _to_float(row.get("TOTALOPERATEREVE")),
                    "revenue_yoy": _to_float(row.get("TOTALOPERATEREVETZ")),
                    "net_profit": _to_float(row.get("PARENTNETPROFIT")),
                    "net_profit_yoy": _to_float(row.get("PARENTNETPROFITTZ")),
                    "deducted_profit": _to_float(row.get("KCFJCXSYJLR")),
                    "deducted_yoy": _to_float(row.get("KCFJCXSYJLRTZ")),
                    "roe": _to_float(row.get("ROEJQ")),
                    "gross_margin": _to_float(row.get("XSMLL")),
                    "net_margin": _to_float(row.get("XSJLL")),
                    "debt_ratio": _to_float(row.get("ZCFZL")),
                    "current_ratio": _to_float(row.get("LD")),
                    "quick_ratio": _to_float(row.get("SD")),
                }
            )
        if not reports:
            raise ProviderError("东方财富 F10 未返回财务指标")
        reports.sort(key=lambda item: str(item.get("report_date") or ""), reverse=True)
        return reports


# ---------------------------------------------------------------------------
# Sina 7x24 live news provider
# ---------------------------------------------------------------------------


class SinaNewsProvider:
    name = "sina"

    def __init__(self) -> None:
        self._local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"})
            self._local.session = session
        return session

    def get_flash(self, limit: int = 30) -> list[dict[str, Any]]:
        page_size = max(1, min(limit, 50))
        url = (
            "https://zhibo.sina.com.cn/api/zhibo/feed?"
            f"page=1&page_size={page_size}&zhibo_id=152&tag_id=0&dire=f&dpc=1"
        )
        response = self._session().get(url, timeout=8)
        response.raise_for_status()
        payload = response.json()
        feed = (
            (((payload.get("result") or {}).get("data") or {}).get("feed") or {}).get("list")
            or []
        )
        items: list[dict[str, Any]] = []
        for entry in feed:
            rich_text = re.sub(r"\s+", " ", str(entry.get("rich_text") or "")).strip()
            if not rich_text:
                continue
            title_match = re.search(r"【([^】]+)】", rich_text)
            if title_match:
                title = title_match.group(1).strip()
                summary = rich_text.replace(title_match.group(0), "", 1).strip()
            else:
                title = rich_text[:34] + ("…" if len(rich_text) > 34 else "")
                summary = rich_text
            if len(summary) > 180:
                summary = summary[:180] + "…"
            tags = [
                str(tag.get("name"))
                for tag in (entry.get("tag") or [])
                if isinstance(tag, dict) and tag.get("name")
            ]
            items.append(
                {
                    "id": str(entry.get("id") or ""),
                    "title": title,
                    "summary": summary,
                    "published_at": entry.get("create_time"),
                    "url": entry.get("docurl") or None,
                    "tags": tags,
                }
            )
        if not items:
            raise ProviderError("新浪快讯未返回数据")
        return items[:limit]


# ---------------------------------------------------------------------------
# Sina fallback provider: industry boards, sector members, rankings
# Used when Eastmoney clist/get is rate-limited (it happens in practice).
# ---------------------------------------------------------------------------


def _sina_symbol(raw: str) -> str:
    text = str(raw or "").strip().lower()
    if len(text) >= 8 and text[:2] in ("sh", "sz", "bj") and text[2:].isdigit():
        return f"{text[:2]}.{text[2:]}"
    return text


class SinaAltProvider:
    name = "sina"
    SINA_SECTOR_URL = "https://vip.stock.finance.sina.com.cn/q/view/newSinaHy.php"
    SINA_CLASS_URL = "https://money.finance.sina.com.cn/q/view/newFLJK.php"
    CACHE_TTL_SECONDS = 30.0

    def __init__(self) -> None:
        self._local = threading.local()
        self._lock = threading.Lock()
        self._raw_cache: dict[str, tuple[float, dict[str, list[str]]]] = {}

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update({"User-Agent": UA, "Referer": "https://finance.sina.com.cn/"})
            self._local.session = session
        return session

    def _fetch_raw(
        self,
        cache_key: str,
        url: str,
        params: dict[str, str] | None = None,
    ) -> dict[str, list[str]]:
        now = time.time()
        with self._lock:
            cached = self._raw_cache.get(cache_key)
            if cached is not None and now - cached[0] <= self.CACHE_TTL_SECONDS:
                return cached[1]
        response = self._session().get(url, params=params, timeout=8)
        response.raise_for_status()
        text = response.text or ""
        start = text.find("{")
        end = text.rfind("}")
        if start < 0 or end <= start:
            raise ProviderError("新浪板块数据格式异常")
        raw = json.loads(text[start : end + 1])
        parsed: dict[str, list[str]] = {}
        for key, value in raw.items():
            parts = str(value).split(",")
            if len(parts) >= 13:
                parsed[str(key)] = parts
        if not parsed:
            raise ProviderError("新浪板块数据为空")
        with self._lock:
            self._raw_cache[cache_key] = (now, parsed)
        return parsed

    def _industry_raw(self) -> dict[str, list[str]]:
        """Sina legacy industries used by ``new_xxx`` board codes."""
        return self._fetch_raw("industry", self.SINA_SECTOR_URL)

    def _class_raw(self, kind: str) -> dict[str, list[str]]:
        """Sina concept/region/industry classification boards (``gn_``/``diyu_``/``hangye_``)."""
        param = {"concept": "class", "region": "area", "industry2": "industry"}.get(kind)
        if param is None:
            raise ProviderError(f"不支持的新浪板块类别：{kind}")
        return self._fetch_raw(f"class:{kind}", self.SINA_CLASS_URL, {"param": param})

    @staticmethod
    def _boards_from_raw(raw: dict[str, list[str]], limit: int = 20) -> list[dict[str, Any]]:
        rows: list[dict[str, Any]] = []
        for parts in raw.values():
            if len(parts) < 13:
                continue
            pct = _to_float(parts[5])
            if pct is None:
                continue
            raw_lead = parts[8].strip()
            lead = None
            if raw_lead:
                lead_symbol = _sina_symbol(raw_lead)
                lead = {
                    "symbol": lead_symbol,
                    "code": lead_symbol.split(".")[-1],
                    "name": parts[12].strip(),
                    "pct_chg": _to_float(parts[9]),
                }
            rows.append(
                {
                    "code": parts[0].strip(),
                    "name": parts[1].strip(),
                    "pct_chg": round(pct, 2),
                    "main_inflow": None,
                    "lead_stock": lead,
                }
            )
        rows.sort(key=lambda item: item.get("pct_chg") or -999, reverse=True)
        return rows[:limit]

    def get_industry_boards(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._boards_from_raw(self._industry_raw(), limit)

    def get_concept_boards(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._boards_from_raw(self._class_raw("concept"), limit)

    def get_region_boards(self, limit: int = 20) -> list[dict[str, Any]]:
        return self._boards_from_raw(self._class_raw("region"), limit)

    def get_alt_boards(self, kind: str, limit: int = 20) -> list[dict[str, Any]]:
        if kind == "concept":
            return self.get_concept_boards(limit)
        if kind == "region":
            return self.get_region_boards(limit)
        return self.get_industry_boards(limit)

    def _raw_for_code(self, code: str) -> dict[str, list[str]]:
        if code.startswith("gn_"):
            return self._class_raw("concept")
        if code.startswith("diyu_"):
            return self._class_raw("region")
        if code.startswith("hangye_"):
            return self._class_raw("industry2")
        return self._industry_raw()

    def _parts_for_code(self, code: str) -> list[str]:
        raw = self._raw_for_code(code)
        parts = raw.get(code)
        if parts is None:
            lowered = code.lower()
            for key, value in raw.items():
                if str(key).lower() == lowered:
                    parts = value
                    break
        if not parts or len(parts) < 13:
            raise ProviderError(f"新浪板块代码不存在：{code}")
        return parts

    def get_industry_count(self, code: str) -> int | None:
        """Total number of constituents in a Sina sector node (None if unavailable).

        Works for legacy ``new_`` industries and ``gn_``/``diyu_``/``hangye_`` nodes.
        """
        try:
            response = self._session().get(
                "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
                "Market_Center.getHQNodeStockCountSimple",
                params={"node": code},
                timeout=8,
            )
            response.raise_for_status()
            payload = response.json()
            value = int(float(payload))
            return value if value > 0 else None
        except Exception:  # noqa: BLE001 - optional metadata, never break the page
            return None

    def get_sector_info(self, code: str) -> dict[str, Any]:
        parts = self._parts_for_code(code)
        lead = None
        raw_lead = parts[8].strip()
        if raw_lead:
            lead_symbol = _sina_symbol(raw_lead)
            lead = {
                "symbol": lead_symbol,
                "code": lead_symbol.split(".")[-1],
                "name": parts[12].strip(),
                "pct_chg": _to_float(parts[9]),
            }
        return {
            "code": parts[0].strip(),
            "name": parts[1].strip(),
            "pct_chg": _to_float(parts[5]),
            "main_inflow": None,
            "lead_stock": lead,
        }

    def get_industry_info(self, code: str) -> dict[str, Any]:
        return self.get_sector_info(code)

    def _rank_request(self, sort: str, limit: int, node: str = "hs_a") -> list[dict[str, Any]]:
        url = (
            "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"
            f"Market_Center.getHQNodeData?page=1&num={limit}&sort={sort}&asc=0"
            f"&node={node}&symbol=&_s_r_a=page"
        )
        response = self._session().get(url, timeout=8)
        response.raise_for_status()
        payload = response.json()
        if not isinstance(payload, list):
            raise ProviderError("新浪排行数据格式异常")
        return payload

    def get_industry_members(self, code: str, limit: int = 20) -> list[dict[str, Any]]:
        raw_list = self._rank_request("changepercent", limit, node=code)
        items: list[dict[str, Any]] = []
        for item in raw_list[:limit]:
            items.append(self._normalize_rank_item(item))
        if not items:
            raise ProviderError("新浪行业成分返回为空")
        return items

    @staticmethod
    def _normalize_rank_item(item: dict[str, Any]) -> dict[str, Any]:
        symbol = _sina_symbol(str(item.get("symbol") or ""))
        code = str(item.get("code") or symbol.split(".")[-1])
        pct = _to_float(item.get("changepercent"))
        return {
            "symbol": symbol,
            "code": code,
            "name": item.get("name") or code,
            "price": _to_float(item.get("trade")),
            "pct_chg": pct,
            "volume": _to_float(item.get("volume")),
            "amount": _to_float(item.get("amount")),
            "turnover": _to_float(item.get("turnoverratio")),
            "pe": _to_float(item.get("per")),
            "volume_ratio": None,
            "speed": None,
            "change_5m": None,
            "main_inflow": None,
            "main_inflow_ratio": None,
        }

    def get_rank(self, sort: str, limit: int = 20) -> list[dict[str, Any]]:
        raw_list = self._rank_request(sort, limit)
        items = [self._normalize_rank_item(item) for item in raw_list[:limit]]
        if not items:
            raise ProviderError("新浪排行返回为空")
        return items


# ---------------------------------------------------------------------------
# Deterministic demo realtime provider (always available offline)
# ---------------------------------------------------------------------------


def _seed_for(*parts: str) -> int:
    return zlib.crc32(":".join(parts).encode("utf-8")) & 0xFFFFFFFF


def _session_times() -> list[str]:
    times: list[str] = []
    for minutes in list(range(9 * 60 + 30, 11 * 60 + 31)) + list(range(13 * 60, 15 * 60 + 1)):
        times.append(f"{minutes // 60:02d}:{minutes % 60:02d}")
    return times


SESSION_TIMES = _session_times()


class DemoRealtimeProvider:
    name = "demo"

    def _price_series(self, symbol: str, trade_date: str) -> tuple[np.ndarray, float]:
        inst = get_raw_instrument(symbol) or {}
        base = float(inst.get("_base_price") or 20.0)
        vol = float(inst.get("_demo_vol") or 0.2)
        drift = float(inst.get("_demo_drift") or 0.04)
        rng = np.random.default_rng(_seed_for(symbol, trade_date, "intraday"))
        n = len(SESSION_TIMES)
        daily_sigma = vol / math.sqrt(252.0)
        step_sigma = daily_sigma / math.sqrt(n) * 2.2
        prev_close = round(base * (1.0 + rng.uniform(-0.12, 0.18)), 4)
        drift_today = rng.normal(drift / 252.0, daily_sigma * 0.55)
        steps = rng.normal(drift_today / n, step_sigma, n)
        prices = prev_close * np.exp(np.cumsum(steps))
        prices = np.maximum(prices, prev_close * 0.5)
        return prices, prev_close

    def intraday(self, symbol: str, trade_date: str, inst: dict[str, Any]) -> dict[str, Any]:
        prices, prev_close = self._price_series(symbol, trade_date)
        n = len(prices)
        rng = np.random.default_rng(_seed_for(symbol, trade_date, "intraday-vol"))
        base_volume = 220_000.0 if inst.get("type") != "stock" else 6_000.0
        volumes = np.abs(rng.normal(base_volume, base_volume * 0.45, n))
        cum_volume = np.cumsum(volumes)
        if inst.get("type") == "index":
            cum_pv = np.cumsum(prices * volumes)
            avg_values = cum_pv / np.maximum(cum_volume, 1.0)
        else:
            avg_values = np.cumsum(prices * volumes) / np.maximum(cum_volume, 1.0)
        points = []
        cum_amount = 0.0
        for i, time_label in enumerate(SESSION_TIMES):
            volume = int(round(volumes[i]))
            amount = prices[i] * volume * (100.0 if inst.get("type") != "index" else 100.0)
            cum_amount += amount
            points.append(
                {
                    "time": time_label,
                    "price": round(float(prices[i]), 4),
                    "avg_price": round(float(avg_values[i]), 4),
                    "volume": volume,
                    "amount": round(float(amount), 2),
                }
            )
        last_price = float(prices[-1])
        change = last_price - prev_close
        return {
            "trade_date": trade_date,
            "prev_close": round(prev_close, 4),
            "open": round(float(prices[0]), 4),
            "high": round(float(prices.max()), 4),
            "low": round(float(prices.min()), 4),
            "price": round(last_price, 4),
            "change": round(change, 4),
            "pct_chg": round(change / prev_close * 100.0, 2) if prev_close else 0.0,
            "points": points,
            "total_volume": int(cum_volume[-1]),
            "total_amount": round(float(cum_amount), 2),
        }

    def tape(self, symbol: str, trade_date: str, inst: dict[str, Any]) -> dict[str, Any]:
        """Synthetic five-level book + recent ticks for demo mode (A-share stocks/ETFs only)."""
        intraday = self.intraday(symbol, trade_date, inst)
        price = float(intraday["price"])
        prev_close = float(intraday["prev_close"])
        is_hk = symbol.startswith("hk.") or inst.get("currency") == "HKD"
        supported = inst.get("type") in {"stock", "etf"} and not is_hk
        volume_unit = "股" if is_hk else "手"
        if not supported:
            return {
                "price": price,
                "prev_close": prev_close,
                "change": intraday["change"],
                "pct_chg": intraday["pct_chg"],
                "bids": [],
                "asks": [],
                "trades": [],
                "volume_unit": volume_unit,
            }
        rng = np.random.default_rng(_seed_for(symbol, trade_date, "tape"))
        digits = 3 if price < 10 else 2
        tick = max(price * 0.0004, 10 ** (-digits))
        bids = [
            {
                "price": round(price - tick * (level + 1), digits),
                "volume": float(int(rng.integers(30, 5000))),
            }
            for level in range(5)
        ]
        asks = [
            {
                "price": round(price + tick * (level + 1), digits),
                "volume": float(int(rng.integers(30, 5000))),
            }
            for level in range(5)
        ]
        trade_times = SESSION_TIMES[-40:]
        trades: list[dict[str, Any]] = []
        for idx in range(len(trade_times) - 1, -1, -1):
            trade_price = round(price * (1.0 + float(rng.normal(0.0, 0.0009))), digits)
            volume = float(int(rng.integers(1, 160)))
            side_roll = float(rng.random())
            side = "buy" if side_roll < 0.42 else "sell" if side_roll > 0.58 else "neutral"
            trades.append(
                {
                    "time": trade_times[idx],
                    "price": trade_price,
                    "volume": volume,
                    "amount": round(trade_price * volume * 100.0, 2),
                    "side": side,
                }
            )
        return {
            "price": price,
            "prev_close": prev_close,
            "change": intraday["change"],
            "pct_chg": intraday["pct_chg"],
            "bids": bids,
            "asks": asks,
            "trades": trades,
            "volume_unit": volume_unit,
        }

    def index_strip(self, trade_date: str) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        for symbol, display_name in INDEX_STRIP_SYMBOLS:
            inst = get_raw_instrument(symbol) or {"type": "index", "name": display_name}
            intraday = self.intraday(symbol, trade_date, inst)
            rng = np.random.default_rng(_seed_for(symbol, trade_date, "quote"))
            amount = intraday["total_amount"]
            items.append(
                {
                    "symbol": symbol,
                    "code": symbol.split(".")[1],
                    "name": display_name,
                    "price": intraday["price"],
                    "prev_close": intraday["prev_close"],
                    "open": intraday["open"],
                    "high": intraday["high"],
                    "low": intraday["low"],
                    "change": intraday["change"],
                    "pct_chg": intraday["pct_chg"],
                    "amount": amount,
                    "volume": intraday["total_volume"],
                    "turnover": round(float(rng.uniform(0.5, 2.5)), 2),
                    "pe": round(float(rng.uniform(10, 30)), 2),
                    "pb": round(float(rng.uniform(1, 3)), 2),
                    "time": f"{trade_date} 15:00:00",
                    "spark": [point["price"] for point in intraday["points"][-30:]],
                }
            )
        return items

    def breadth(self, trade_date: str) -> dict[str, Any]:
        rng = np.random.default_rng(_seed_for("breadth", trade_date))
        total = 5600
        up = int(rng.integers(1500, 3800))
        flat = int(rng.integers(80, 260))
        down = total - up - flat
        by_market = [
            {"name": "沪市", "up": int(up * 0.42), "down": int(down * 0.4), "flat": int(flat * 0.4)},
            {"name": "深市", "up": int(up * 0.5), "down": int(down * 0.52), "flat": int(flat * 0.5)},
            {"name": "北证", "up": int(up * 0.08), "down": int(down * 0.08), "flat": flat - int(flat * 0.4) - int(flat * 0.5)},
        ]
        limit_up = int(rng.integers(25, 95))
        limit_down = int(rng.integers(3, 25))
        return {
            "trade_date": trade_date,
            "up": up,
            "down": down,
            "flat": flat,
            "by_market": by_market,
            "limit_up": limit_up,
            "limit_down": limit_down,
            "broken_limit_up": int(rng.integers(5, 35)),
            "multi_board": int(rng.integers(3, 16)),
            "max_board": int(rng.integers(2, 7)),
            "amount_total": round(float(rng.uniform(0.7e12, 1.6e12)), 2),
            "index_pct_avg": round(float(rng.normal(0.0, 0.8)), 2),
        }

    def boards(self, kind: str, limit: int, trade_date: str) -> list[dict[str, Any]]:
        names = {
            "industry": ["半导体", "消费电子", "电力", "证券", "白酒", "医疗器械", "软件开发", "航运港口", "光伏设备", "银行", "汽车整车", "通信设备"],
            "concept": ["人工智能", "算力租赁", "机器人概念", "低空经济", "固态电池", "数据要素", "国企改革", "创新药", "芯片概念", "华为概念", "新型工业化", "跨境电商"],
            "region": ["北京板块", "上海板块", "广东板块", "浙江板块", "江苏板块", "四川板块", "山东板块", "福建板块", "安徽板块", "湖北板块"],
        }[kind]
        rng = np.random.default_rng(_seed_for("boards", kind, trade_date))
        tradeables = [item for item in list_instruments() if item["type"] in {"stock", "etf"}]
        items: list[dict[str, Any]] = []
        for index, name in enumerate(names[:limit]):
            pct = round(float(rng.normal(0.6, 2.2)), 2)
            lead = tradeables[(index * 3 + _seed_for(kind, name)) % len(tradeables)]
            lead_pct = round(float(rng.uniform(1.0, 9.8)), 2)
            items.append(
                {
                    "code": f"BK{9000 + index:04d}",
                    "name": name,
                    "pct_chg": pct,
                    "main_inflow": round(float(rng.normal(0, 2.5e9)), 2),
                    "lead_stock": {
                        "symbol": lead["symbol"],
                        "code": lead["code"],
                        "name": lead["name"],
                        "pct_chg": lead_pct,
                    },
                }
            )
        return sorted(items, key=lambda item: item["pct_chg"], reverse=True)

    def sector_detail(self, code: str, trade_date: str, members: list[dict[str, Any]]) -> dict[str, Any]:
        rng = np.random.default_rng(_seed_for("sector", code, trade_date))
        title = f"演示板块 {code}"
        for kind in ("industry", "concept", "region"):
            for item in self.boards(kind, 20, trade_date):
                if item["code"] == code:
                    title = item["name"]
                    break
        return {
            "code": code,
            "name": title,
            "pct_chg": round(float(rng.normal(0.5, 1.8)), 2),
            "main_inflow": round(float(rng.normal(0, 1.5e9)), 2),
            "members": members,
        }

    def _equity_universe(self, trade_date: str) -> list[dict[str, Any]]:
        tradeables = [item for item in list_instruments() if item["type"] in {"stock", "etf"}]
        universe: list[dict[str, Any]] = []
        for item in tradeables:
            rng = np.random.default_rng(_seed_for(item["symbol"], trade_date, "demo-equity"))
            base = float(item.get("_base_price") or 20.0)
            pct = float(rng.normal(0.2, 2.8))
            price = round(base * (1 + pct / 100.0), 3)
            amount = round(float(rng.uniform(1e8, 8e9)), 2)
            universe.append(
                {
                    "symbol": item["symbol"],
                    "code": item["code"],
                    "name": item["name"],
                    "price": price,
                    "pct_chg": round(pct, 2),
                    "volume": int(amount / max(price, 0.1)),
                    "amount": amount,
                    "turnover": round(float(rng.uniform(0.5, 15.0)), 2),
                    "pe": round(float(rng.uniform(8, 60)), 2) if item["type"] == "stock" else None,
                    "volume_ratio": round(float(rng.uniform(0.5, 3.0)), 2),
                    "speed": round(float(rng.normal(0, 0.8)), 2),
                    "change_5m": round(float(rng.normal(0.1, 1.2)), 2),
                    "main_inflow": round(float(rng.normal(0, 6e8)), 2),
                    "main_inflow_ratio": round(float(rng.normal(0, 6)), 2),
                }
            )
        return universe

    def movers(self, metric: str, limit: int, trade_date: str) -> list[dict[str, Any]]:
        key = {"speed": "speed", "change_5m": "change_5m", "amount": "amount"}[metric]
        universe = self._equity_universe(trade_date)
        return sorted(universe, key=lambda item: item.get(key) or 0, reverse=True)[:limit]

    def moneyflow(self, limit: int, trade_date: str, period: str = "today") -> dict[str, Any]:
        universe = self._equity_universe(trade_date)
        if period != "today":
            rows: list[dict[str, Any]] = []
            for item in universe:
                rng = np.random.default_rng(_seed_for(item["symbol"], trade_date, f"demo-moneyflow-{period}"))
                scale = 3.0 if period == "3d" else 5.0
                row = dict(item)
                row["pct_chg"] = round(float(rng.normal(0.4 * scale, 2.4 * scale)), 2)
                row["main_inflow"] = round(float(rng.normal(0, 4e8 * scale)), 2)
                row["main_inflow_ratio"] = round(float(rng.normal(0, 4.5)), 2)
                rows.append(row)
            universe = rows
        inflow = sorted(universe, key=lambda item: item.get("main_inflow") or 0, reverse=True)[:limit]
        outflow = sorted(universe, key=lambda item: item.get("main_inflow") or 0)[:limit]
        return {"inflow": inflow, "outflow": outflow}

    def sector_members(self, trade_date: str, limit: int = 20) -> list[dict[str, Any]]:
        return self.movers("amount", limit, trade_date)

    def news(self, limit: int, trade_date: str) -> list[dict[str, Any]]:
        samples = [
            ("演示快讯：本条目为离线演示数据，不是真实新闻", "当真实数据源不可用时，系统会使用明确标注的演示数据保持界面可用。"),
            ("演示快讯：市场广度与涨跌停统计仅由真实行情计算", "请以界面标注的数据来源与时间为准；演示数据不得用于任何投资判断。"),
            ("演示快讯：社区情绪与 AI 模拟舆情不在本项目范围内", "没有真实用户社区就不做情绪因子，避免用虚构内容制造信息噪音。"),
            ("演示快讯：东方财富与腾讯的公开行情接口可能调整", "系统通过 Provider 抽象、缓存、冷却与降级保证页面不白屏。"),
        ]
        base_time = datetime.fromisoformat(f"{trade_date}T15:06:00+08:00")
        items = []
        for index in range(min(limit, 12)):
            title, summary = samples[index % len(samples)]
            published = (base_time - timedelta(minutes=index * 7)).strftime("%Y-%m-%d %H:%M:%S")
            items.append(
                {
                    "id": f"demo-news-{index}",
                    "title": f"{title}（{index + 1}）",
                    "summary": summary,
                    "published_at": published,
                    "url": None,
                    "tags": ["演示"],
                }
            )
        return items

    def announcements(self, symbols: list[str], trade_date: str) -> list[dict[str, Any]]:
        templates = [
            ("2026年年度报告", "定期报告"),
            ("2026年半年度报告摘要", "定期报告"),
            ("2026年第三季度报告", "定期报告"),
            ("2026年度业绩预告", "业绩预告"),
            ("2026年中期利润分配方案公告", "利润分配"),
            ("关于以集中竞价交易方式回购股份的进展公告", "股份回购"),
            ("关于控股股东增持公司股份计划的公告", "股东增持"),
            ("关于持股5%以上股东减持股份计划的公告", "股东减持"),
            ("关于控股股东部分股份解除质押的公告", "股份质押"),
            ("关于重大资产重组进展的公告", "重大重组"),
            ("关于收到中国证监会立案告知书的公告", "立案调查"),
            ("关于收到监管警示函的公告", "监管警示"),
            ("关于签订日常经营重大合同的公告", "重大合同"),
            ("关于向特定对象发行股票预案的公告", "再融资"),
            ("关于董事会换届选举的公告", "治理人事"),
            ("关于召开2026年第一次临时股东大会的通知", "股东大会"),
            ("关于变更公司办公地址的公告", "一般公告"),
            ("关于使用部分闲置募集资金进行现金管理的进展公告", "募集资金"),
        ]
        base_time = datetime.fromisoformat(f"{trade_date}T18:00:00+08:00")
        items: list[dict[str, Any]] = []
        for index, symbol in enumerate(symbols[:5]):
            inst = get_raw_instrument(symbol) or guess_instrument(symbol)
            name = inst["name"] if inst else symbol
            code = symbol.split(".")[-1]
            for offset, (title, category) in enumerate(templates):
                published = base_time - timedelta(hours=index * 2 + offset * 11)
                items.append(
                    {
                        "id": f"demo-ann-{index}-{offset}",
                        "title": f"{name}：{title}（离线演示数据）" if offset == 0 else f"{name}：{title}",
                        "published_at": published.strftime("%Y-%m-%d %H:%M:%S"),
                        "display_time": None,
                        "url": None,
                        "category": category,
                        "stocks": [{"symbol": symbol, "code": code, "name": name}],
                    }
                )
        # Newest first; stable for equal timestamps.
        indexed = list(enumerate(items))
        indexed.sort(key=lambda pair: (str(pair[1].get("published_at") or ""), -pair[0]), reverse=True)
        return [item for _, item in indexed][:60]

    def reports(
        self, name: str, code: str, trade_date: str, limit: int = 8, page: int = 1
    ) -> list[dict[str, Any]]:
        rng = np.random.default_rng(_seed_for("reports", code, trade_date))
        orgs = ["演示证券", "样例研究", "示例基金研究"]
        ratings = ["买入", "增持", "中性"]
        base = datetime.fromisoformat(f"{trade_date}T08:00:00+08:00")
        pool: list[dict[str, Any]] = []
        for index in range(6):
            published = (base - timedelta(days=3 + index * 9)).date().isoformat()
            pool.append(
                {
                    "id": f"demo-report-{code}-{index}",
                    "title": f"{name}：演示研报标题（评分示例，非真实报告）",
                    "org": orgs[index % len(orgs)],
                    "published_at": published,
                    "rating": ratings[index % len(ratings)],
                    "s_rating": None,
                    "eps_this": round(float(rng.uniform(0.5, 6.0)), 2),
                    "pe_this": round(float(rng.uniform(10, 40)), 2),
                    "eps_next": round(float(rng.uniform(0.5, 7.0)), 2),
                    "pe_next": round(float(rng.uniform(9, 35)), 2),
                    "industry": None,
                    "researcher": "演示研究员",
                    "url": None,
                }
            )
        size = max(1, min(int(limit), 20))
        start = (max(1, int(page or 1)) - 1) * size
        return pool[start : start + size]

    def fund_flow(self, inst: dict[str, Any], trade_date: str, days: int = 30) -> list[dict[str, Any]]:
        """Deterministic synthetic daily fund-flow rows for demo mode."""
        symbol = str(inst.get("symbol") or "")
        rng = np.random.default_rng(_seed_for(symbol, trade_date, "fund-flow"))
        days = max(5, min(int(days), 60))
        cursor = date.fromisoformat(trade_date)
        dates: list[date] = []
        while len(dates) < days:
            if cursor.weekday() < 5:
                dates.append(cursor)
            cursor -= timedelta(days=1)
        dates.reverse()
        base_price = float(inst.get("_base_price") or 20.0)
        base_turnover = 2.5e9 if inst.get("type") == "stock" else 1.0e9
        scale = base_turnover * 0.08
        price = base_price
        rows: list[dict[str, Any]] = []
        for day in dates:
            main_net = float(rng.normal(0.0, scale))
            super_net = main_net * float(rng.uniform(0.35, 0.75))
            large_net = main_net - super_net
            medium_net = -main_net * float(rng.uniform(0.55, 0.95))
            small_net = -(main_net + medium_net)
            turnover = base_turnover * float(rng.uniform(0.55, 1.5))
            pct = round(float(rng.normal(0.0, 2.0)), 2)
            price = max(0.5, price * (1.0 + pct / 100.0))
            rows.append(
                {
                    "date": day.isoformat(),
                    "main_net": round(main_net, 2),
                    "small_net": round(small_net, 2),
                    "medium_net": round(medium_net, 2),
                    "large_net": round(large_net, 2),
                    "super_large_net": round(super_net, 2),
                    "main_ratio": round(main_net / turnover * 100.0, 2),
                    "small_ratio": round(small_net / turnover * 100.0, 2),
                    "medium_ratio": round(medium_net / turnover * 100.0, 2),
                    "large_ratio": round(large_net / turnover * 100.0, 2),
                    "super_large_ratio": round(super_net / turnover * 100.0, 2),
                    "close": round(price, 2),
                    "pct_chg": pct,
                }
            )
        return rows

    def fundamentals(self, inst: dict[str, Any], trade_date: str) -> dict[str, Any]:
        """Deterministic synthetic F10 profile + financial indicators for demo mode."""
        symbol = str(inst.get("symbol") or "")
        name = str(inst.get("name") or symbol)
        rng = np.random.default_rng(_seed_for(symbol, trade_date, "fundamentals"))
        base_revenue = float(rng.uniform(5e9, 1.2e11))
        margin = float(rng.uniform(0.06, 0.32))
        equity_base = float(rng.uniform(8e9, 1.5e11))
        period_defs = [
            ("2026-09-30", "2026三季报", "2026-10-31", 0.78),
            ("2026-06-30", "2026中报", "2026-08-31", 0.52),
            ("2026-03-31", "2026一季报", "2026-04-30", 0.25),
            ("2025-12-31", "2025年报", "2026-04-18", 1.0),
            ("2025-09-30", "2025三季报", "2025-10-31", 0.76),
            ("2025-06-30", "2025中报", "2025-08-30", 0.51),
        ]
        reports: list[dict[str, Any]] = []
        for report_date, report_name, notice_date, scale in period_defs:
            growth = float(rng.normal(0.06, 0.12))
            revenue = base_revenue * scale * (1.0 + growth)
            profit_ratio = margin + float(rng.normal(0.0, 0.02))
            net_profit = revenue * profit_ratio
            eps = net_profit / float(rng.uniform(1.0e9, 1.4e10))
            roe = net_profit / max(equity_base, 1.0) * 100.0 * (1.0 / max(scale, 0.2))
            reports.append(
                {
                    "report_date": report_date,
                    "report_name": report_name,
                    "notice_date": notice_date,
                    "eps": round(eps, 2),
                    "bps": round(float(rng.uniform(5.0, 60.0)), 2),
                    "ocf_per_share": round(eps * float(rng.uniform(0.8, 1.4)), 2),
                    "revenue": round(revenue, 2),
                    "revenue_yoy": round(growth * 100.0, 2),
                    "net_profit": round(net_profit, 2),
                    "net_profit_yoy": round(growth * 100.0 + float(rng.normal(0.0, 3.0)), 2),
                    "deducted_profit": round(net_profit * float(rng.uniform(0.9, 0.99)), 2),
                    "deducted_yoy": round(growth * 100.0 + float(rng.normal(0.0, 3.0)), 2),
                    "roe": round(min(max(roe, 0.5), 45.0), 2),
                    "gross_margin": round(min(max(profit_ratio * 100.0 + float(rng.uniform(10.0, 35.0)), 5.0), 95.0), 2),
                    "net_margin": round(profit_ratio * 100.0, 2),
                    "debt_ratio": round(float(rng.uniform(15.0, 70.0)), 2),
                    "current_ratio": round(float(rng.uniform(0.8, 3.5)), 2),
                    "quick_ratio": round(float(rng.uniform(0.5, 2.8)), 2),
                }
            )
        profile = {
            "org_name": f"{name}股份有限公司（演示）",
            "org_name_en": None,
            "former_name": None,
            "industry": "演示行业",
            "industry_csrc": None,
            "market": "演示市场",
            "security_type": "A股",
            "chairman": "演示",
            "president": None,
            "legal_person": None,
            "secretary": None,
            "reg_capital": None,
            "employees": None,
            "website": None,
            "email": None,
            "phone": None,
            "address": "演示地址",
            "reg_address": None,
            "province": None,
            "profile": "演示公司简介：当前为离线演示数据，不代表任何真实公司。",
            "business_scope": None,
            "found_date": None,
            "listing_date": None,
            "issue_price": None,
        }
        return {"profile": profile, "reports": reports}
