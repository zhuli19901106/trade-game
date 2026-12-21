from __future__ import annotations

import math
import socket
import threading
import time
import zlib
from datetime import date, datetime, timedelta, timezone
from typing import Any

import numpy as np
import pandas as pd

from .catalog import get_raw_instrument

# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

ADJUST_FLAGS_BAOSTOCK = {"qfq": "2", "hfq": "1", "none": "3"}
ADJUST_LABELS = {"qfq": "前复权", "hfq": "后复权", "none": "不复权"}
KLINE_COLUMNS = ["date", "open", "high", "low", "close", "volume", "amount", "pct_chg"]


class ProviderError(RuntimeError):
    pass


class NoDataError(ProviderError):
    """The provider is healthy but has no data for this instrument/range."""


def iso_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _today_str() -> str:
    return date.today().strftime("%Y-%m-%d")


# ---------------------------------------------------------------------------
# Demo provider (deterministic synthetic data, always available offline)
# ---------------------------------------------------------------------------


class DemoProvider:
    """Generates deterministic, realistic-looking OHLCV data from a symbol seed.

    Used for UI development, tests, and as a clearly-labelled fallback when
    real data providers are unreachable. Never present demo data as real.
    """

    name = "demo"
    label = "演示数据（内置模拟）"

    def _synth(self, symbol: str, base_price: float, vol: float, drift: float, base_volume: float, start: str, end: str) -> pd.DataFrame:
        end_date = min(pd.Timestamp(end).date(), date.today())
        start_date = pd.Timestamp(start).date()
        anchor = min(pd.Timestamp("2018-01-01").date(), start_date)
        if end_date < anchor:
            return pd.DataFrame(columns=KLINE_COLUMNS)

        index = pd.bdate_range(start=anchor, end=end_date)
        n = len(index)
        if n == 0:
            return pd.DataFrame(columns=KLINE_COLUMNS)

        seed = zlib.crc32(symbol.encode("utf-8")) & 0xFFFFFFFF
        rng = np.random.default_rng(seed)
        t = np.arange(n, dtype=np.float64)

        # Slow regime cycle + symbol-specific drift/vol so charts look like markets
        # (trends and drawdowns) while staying deterministic across requests.
        cycle = 0.09 * np.sin(2 * np.pi * t / (252.0 * 2.6) + (seed % 360) / 57.2958)
        regime = 0.05 * np.sin(2 * np.pi * t / (252.0 * 0.8) + (seed % 100) / 15.0)
        daily_vol = vol / np.sqrt(252.0)
        noise = rng.normal(0.0, daily_vol, n)
        jump_count = max(3, n // 260)
        jump_idx = rng.choice(n, size=min(jump_count, n), replace=False)
        noise[jump_idx] += rng.normal(0.0, daily_vol * 2.2, len(jump_idx))

        log_ret = (drift + cycle + regime) / 252.0 - 0.5 * daily_vol**2 + noise
        close = base_price * np.exp(np.cumsum(log_ret))

        open_ = np.empty(n)
        open_[0] = base_price
        open_[1:] = close[:-1] * (1.0 + rng.normal(0.0, daily_vol * 0.25, n - 1))
        high = np.maximum(open_, close) * (1.0 + np.abs(rng.normal(0.0, daily_vol * 0.45, n)))
        low = np.minimum(open_, close) * (1.0 - np.abs(rng.normal(0.0, daily_vol * 0.45, n)))
        volume = np.round(base_volume * rng.lognormal(mean=0.0, sigma=0.32, size=n)).astype(np.int64)
        amount = volume * close

        frame = pd.DataFrame(
            {
                "date": index.strftime("%Y-%m-%d"),
                "open": open_,
                "high": high,
                "low": low,
                "close": close,
                "volume": volume,
                "amount": amount,
            }
        )
        frame["pct_chg"] = frame["close"].pct_change().fillna(0.0) * 100.0

        price_digits = 2 if base_price >= 10 else 3
        for col in ("open", "high", "low", "close"):
            frame[col] = frame[col].round(price_digits)
        frame["amount"] = frame["amount"].round(2)
        frame["pct_chg"] = frame["pct_chg"].round(2)

        mask = (frame["date"] >= start_date.strftime("%Y-%m-%d")) & (
            frame["date"] <= end_date.strftime("%Y-%m-%d")
        )
        return frame.loc[mask, KLINE_COLUMNS].reset_index(drop=True)

    def get_daily_kline(self, inst: dict[str, Any], start: str, end: str, adjust: str = "qfq") -> pd.DataFrame:
        symbol = inst["symbol"]
        base_price = float(inst.get("_base_price", 100.0))
        vol = float(inst.get("_demo_vol", 0.2))
        drift = float(inst.get("_demo_drift", 0.05))
        base_volume = {
            "index": 2.6e8,
            "etf": 6.0e8,
            "stock": 3.0e7,
            "fund": 1.0e8,
        }.get(inst["type"], 5.0e7)
        # Adjust series slightly by adjust mode so the UI can show a difference;
        # in a real data pipeline these come from actual adjustment factors.
        salt = {"qfq": "qfq", "hfq": "hfq", "none": "raw"}.get(adjust, "qfq")
        return self._synth(f"{symbol}:{salt}", base_price, vol, drift, base_volume, start, end)

    MINUTE_STEPS = {"m1": 1, "m5": 5, "m15": 15, "m30": 30, "m60": 60}

    def get_minute_kline(
        self, inst: dict[str, Any], period: str, count: int = 320
    ) -> pd.DataFrame:
        """Deterministic synthetic minute bars (A-share session grid, demo only)."""
        step = self.MINUTE_STEPS.get(period, 5)
        count = max(30, int(count))
        day_times: list[int] = []
        for start_min, end_min in ((9 * 60 + 30, 11 * 60 + 30), (13 * 60, 15 * 60)):
            minute = start_min + step
            while minute <= end_min:
                day_times.append(minute)
                minute += step
        days: list[date] = []
        cursor = date.today()
        while cursor.weekday() >= 5:
            cursor -= timedelta(days=1)
        while len(days) * len(day_times) < count:
            days.append(cursor)
            cursor -= timedelta(days=1)
            while cursor.weekday() >= 5:
                cursor -= timedelta(days=1)
        slots: list[str] = []
        for day in reversed(days):
            for minute in day_times:
                slots.append(f"{day.isoformat()} {minute // 60:02d}:{minute % 60:02d}")
        slots = slots[-count:]
        n = len(slots)
        symbol = inst["symbol"]
        base_price = float(inst.get("_base_price", 20.0))
        vol = float(inst.get("_demo_vol", 0.2))
        rng = np.random.default_rng(zlib.crc32(f"{symbol}:{period}:minute".encode("utf-8")) & 0xFFFFFFFF)
        bars_per_day = max(len(day_times), 1)
        step_sigma = (vol / math.sqrt(252.0)) / math.sqrt(bars_per_day) * 1.6
        log_ret = rng.normal(0.0, step_sigma, n)
        closes = base_price * np.exp(np.cumsum(log_ret))
        opens = np.empty(n)
        opens[0] = closes[0] * (1.0 - rng.normal(0.0, step_sigma * 0.3))
        opens[1:] = closes[:-1]
        highs = np.maximum(opens, closes) * (1.0 + np.abs(rng.normal(0.0, step_sigma * 0.5, n)))
        lows = np.minimum(opens, closes) * (1.0 - np.abs(rng.normal(0.0, step_sigma * 0.5, n)))
        base_volume = (3.0e7 if inst.get("type") != "index" else 2.6e8) / bars_per_day
        volumes = np.round(np.abs(rng.lognormal(mean=0.0, sigma=0.35, size=n)) * base_volume * 0.02)
        amount = volumes * closes
        digits = 3 if base_price < 10 else 2
        frame = pd.DataFrame(
            {
                "date": slots,
                "open": np.round(opens, digits),
                "high": np.round(highs, digits),
                "low": np.round(lows, digits),
                "close": np.round(closes, digits),
                "volume": volumes,
                "amount": np.round(amount, 2),
            }
        )
        frame["pct_chg"] = (frame["close"].pct_change() * 100.0).round(4)
        return frame[["date", "open", "high", "low", "close", "volume", "amount", "pct_chg"]]

    def get_breadth(self) -> dict[str, Any]:
        today = date.today().isoformat()
        seed = zlib.crc32(f"breadth:{today}".encode("utf-8")) & 0xFFFFFFFF
        up = 1750 + seed % 1700
        flat = 110 + (seed >> 7) % 90
        down = 5350 - up - flat
        return {
            "date": today,
            "up": up,
            "down": down,
            "flat": flat,
            "limit_up": 22 + (seed >> 3) % 58,
            "limit_down": 6 + (seed >> 11) % 28,
            "total": up + down + flat,
            "source": "demo",
            "is_demo": True,
            "note": "演示数据：按日期生成的模拟市场广度，不代表真实涨跌家数。",
        }


# ---------------------------------------------------------------------------
# Provider status registry
# ---------------------------------------------------------------------------


class ProviderRegistry:
    """Tracks provider health so the UI can show honest data-source status."""

    LABELS = {
        "baostock": "BaoStock",
        "akshare": "AkShare",
        "tencent": "腾讯行情",
        "eastmoney": "东方财富",
        "eastmoney_list": "东方财富（榜单）",
        "eastmoney_flow": "东方财富（资金流）",
        "eastmoney_report": "东方财富（研报）",
        "eastmoney_f10": "东方财富（F10）",
        "eastmoney_fund": "东方财富（基金）",
        "sina": "新浪财经",
        "demo": "演示数据（内置模拟）",
    }
    NOTES = {
        "baostock": "历史日线主数据源（股票 / ETF / 指数），免费、稳定，无实时行情。",
        "akshare": "备用日线与扩展数据源（基金净值、期货、期权、宏观等），按需调用。",
        "tencent": "实时快照、分时与港股日线/联想搜索（A 股/指数/ETF/港股），免费公开接口，适合低频轮询。",
        "eastmoney": "涨跌家数、涨停/跌停/炸板池、公告（ulist / push2ex / 公告接口）。",
        "eastmoney_list": "板块、异动榜、资金流排行（clist/get）；可能限流，失败时自动回退新浪备用源或缓存/演示。",
        "eastmoney_flow": "个股资金流日线（push2 fflow/daykline，按成交金额分档估算）；可能限流，失败时回退缓存或演示数据。",
        "eastmoney_report": "个股研究报告列表（reportapi.eastmoney.com，含机构/评级/盈利预测）；可能限流，失败时回退缓存或演示数据。",
        "eastmoney_f10": "公司概况与主要财务指标（emweb F10：CompanySurvey / ZYZBAjaxNew）；可能限流，失败时回退缓存或演示数据。",
        "eastmoney_fund": "公募基金与 ETF 净值/累计净值、档案、费率、前十大持仓与指数日线（fund.eastmoney.com pingzhongdata、api.fund lsjz、fundf10、push2his 指数 K 线）；失败时逐只回退缓存或演示数据。",
        "sina": "7×24 财经快讯（新浪直播）；榜单/行业备用数据源。",
        "demo": "离线回退数据：由程序按标的种子模拟，只用于界面演示与流程验证。",
    }

    def __init__(self, cooldown_seconds: float = 90.0) -> None:
        self.cooldown_seconds = cooldown_seconds
        self._lock = threading.Lock()
        self._cooldown_until: dict[str, float] = {}
        self.event_sink = None
        now = iso_now()
        self._status: dict[str, dict[str, Any]] = {}
        for name in (
            "baostock",
            "akshare",
            "tencent",
            "eastmoney",
            "eastmoney_list",
            "eastmoney_flow",
            "eastmoney_report",
            "eastmoney_f10",
            "eastmoney_fund",
            "sina",
            "demo",
        ):
            self._status[name] = {
                "name": name,
                "label": self.LABELS[name],
                "state": "ok" if name == "demo" else "unknown",
                "note": self.NOTES[name],
                "last_error": None,
                "last_checked": now if name == "demo" else None,
                "last_success": None,
                "latency_ms": None,
                "success_count": 0,
                "error_count": 0,
            }

    def available(self, name: str) -> bool:
        with self._lock:
            until = self._cooldown_until.get(name, 0.0)
        return time.monotonic() >= until

    def mark_ok(self, name: str, latency_ms: float | None = None, note: str | None = None) -> None:
        with self._lock:
            entry = self._status[name]
            now = iso_now()
            entry["state"] = "ok"
            entry["last_error"] = None
            entry["last_checked"] = now
            entry["last_success"] = now
            entry["latency_ms"] = round(latency_ms, 1) if latency_ms is not None else None
            entry["success_count"] += 1
            if note:
                entry["note"] = note
            self._cooldown_until.pop(name, None)

    def mark_error(
        self,
        name: str,
        error: str,
        latency_ms: float | None = None,
        cooldown_seconds: float | None = None,
    ) -> None:
        with self._lock:
            entry = self._status[name]
            entry["state"] = "error"
            entry["last_error"] = (error or "未知错误")[:300]
            entry["last_checked"] = iso_now()
            entry["latency_ms"] = round(latency_ms, 1) if latency_ms is not None else None
            entry["error_count"] += 1
            cooldown = self.cooldown_seconds if cooldown_seconds is None else cooldown_seconds
            self._cooldown_until[name] = time.monotonic() + cooldown
        sink = self.event_sink
        if sink is not None:
            try:
                sink("warning", "provider", f"{name} 数据源失败: {(error or '未知错误')[:220]}")
            except Exception:  # noqa: BLE001
                pass

    def snapshot(self) -> list[dict[str, Any]]:
        with self._lock:
            return [
                dict(self._status[name])
                for name in (
                    "baostock",
                    "akshare",
                    "tencent",
                    "eastmoney",
                    "eastmoney_list",
                    "eastmoney_flow",
                    "eastmoney_report",
                    "eastmoney_f10",
                    "eastmoney_fund",
                    "sina",
                    "demo",
                )
            ]


# ---------------------------------------------------------------------------
# BaoStock provider (primary real daily data)
#
# The upstream baostock client has no socket timeout, and its recv loop spins
# forever if the server closes the connection (recv returns b""). That can
# hang a request thread indefinitely. We install a tiny monkey patch that adds
# socket timeouts and treats an empty recv as a closed connection, and we keep
# one persistent login session instead of logging in for every query.
# ---------------------------------------------------------------------------

_BAOSTOCK_PATCHED = False
_BAOSTOCK_PATCH_LOCK = threading.Lock()


def _install_baostock_patch(timeout_seconds: float) -> None:
    global _BAOSTOCK_PATCHED
    with _BAOSTOCK_PATCH_LOCK:
        if _BAOSTOCK_PATCHED:
            return
        import baostock.common.contants as bs_cons
        import baostock.common.context as bs_context
        import baostock.util.socketutil as bs_sock

        def connect(self, api_key: str) -> None:  # noqa: ANN001
            client = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            client.settimeout(timeout_seconds)
            try:
                if str(api_key).startswith("bs-"):
                    client.connect((bs_cons.BAOSTOCK_VIP_SERVER_IP, bs_cons.BAOSTOCK_SERVER_PORT))
                else:
                    client.connect((bs_cons.BAOSTOCK_SERVER_IP, bs_cons.BAOSTOCK_SERVER_PORT))
            except Exception:
                try:
                    client.close()
                except Exception:
                    pass
                setattr(bs_context, "default_socket", None)
                return
            setattr(bs_context, "default_socket", client)

        def send_msg(msg: str) -> str | None:
            try:
                client = getattr(bs_context, "default_socket", None)
                if client is None:
                    return None
                client.sendall((msg + "\n").encode("utf-8"))
                receive = b""
                while True:
                    chunk = client.recv(8192)
                    if not chunk:
                        return None
                    receive += chunk
                    if receive[-13:] == b"<![CDATA[]]>\n":
                        break
                head_bytes = receive[0 : bs_cons.MESSAGE_HEADER_LENGTH]
                head_str = bytes.decode(head_bytes)
                head_arr = head_str.split(bs_cons.MESSAGE_SPLIT)
                if head_arr[1] in bs_cons.COMPRESSED_MESSAGE_TYPE_TUPLE:
                    head_inner_length = int(head_arr[2])
                    body_start = bs_cons.MESSAGE_HEADER_LENGTH
                    body_str = bytes.decode(
                        zlib.decompress(receive[body_start : body_start + head_inner_length])
                    )
                    return head_str + body_str
                return bytes.decode(receive)
            except Exception:
                return None

        bs_sock.SocketUtil.connect = connect  # type: ignore[method-assign]
        bs_sock.send_msg = send_msg  # type: ignore[assignment]
        _BAOSTOCK_PATCHED = True


class BaostockProvider:
    name = "baostock"
    label = "BaoStock"
    timeout_seconds = 10.0

    def __init__(self) -> None:
        self._lock = threading.RLock()
        self._logged_in = False

    def _module(self):
        import baostock as bs

        _install_baostock_patch(self.timeout_seconds)
        return bs

    def _reset_session_unlocked(self, bs) -> None:
        self._logged_in = False
        try:
            bs.logout()
        except Exception:
            pass

    def _query_once(
        self,
        bs,
        symbol: str,
        start: str,
        end: str,
        adjust: str,
        is_index: bool,
    ) -> tuple[list[list[str]], str]:
        adjust_flag = ADJUST_FLAGS_BAOSTOCK.get(adjust, "2")
        if is_index:
            fields = "date,code,open,high,low,close,preclose,volume,amount,pctChg"
        else:
            fields = (
                "date,code,open,high,low,close,preclose,volume,amount,"
                "turn,tradestatus,pctChg,isST"
            )
        result = bs.query_history_k_data_plus(
            symbol,
            fields,
            start_date=start,
            end_date=end,
            frequency="d",
            adjustflag=adjust_flag,
        )
        if str(result.error_code) != "0":
            raise ProviderError(f"BaoStock 查询失败：{result.error_msg}")
        rows: list[list[str]] = []
        while result.next():
            rows.append(result.get_row_data())
        if str(result.error_code) != "0":
            raise ProviderError(f"BaoStock 读取数据失败：{result.error_msg}")
        return rows, fields

    @staticmethod
    def _candidate_starts(start: str, end: str) -> list[str]:
        """Newer indexes/ETFs return empty data when start predates inception.

        Retry with progressively later starts so `range=all` still works for
        instruments listed after the default history start.
        """
        candidates = [start]
        today = date.today()
        for days in (365 * 5, 365 * 3, 365, 180, 30):
            candidate = (today - timedelta(days=days)).strftime("%Y-%m-%d")
            if candidate > start and candidate <= end and candidate not in candidates:
                candidates.append(candidate)
        return candidates

    def _query(
        self,
        symbol: str,
        start: str,
        end: str,
        adjust: str,
        is_index: bool,
    ) -> pd.DataFrame:
        candidates = self._candidate_starts(start, end)
        with self._lock:
            bs = self._module()
            last_error: Exception | None = None
            for _attempt in range(2):
                try:
                    if not self._logged_in:
                        login = bs.login()
                        if str(login.error_code) != "0":
                            raise ProviderError(
                                f"BaoStock 登录失败：{login.error_msg or login.error_code}"
                            )
                        self._logged_in = True

                    rows: list[list[str]] = []
                    fields = ""
                    for candidate in candidates:
                        rows, fields = self._query_once(
                            bs, symbol, candidate, end, adjust, is_index
                        )
                        if rows:
                            break
                    if not rows:
                        # Reset the session too: an empty result can also come
                        # from a stale/closed connection. Re-login is cheap.
                        self._reset_session_unlocked(bs)
                        raise NoDataError(f"BaoStock 未返回数据（{symbol} {start}~{end}）")

                    frame = pd.DataFrame(rows, columns=fields.split(","))
                    for col in (
                        "open",
                        "high",
                        "low",
                        "close",
                        "preclose",
                        "volume",
                        "amount",
                        "pctChg",
                        "turn",
                    ):
                        if col in frame.columns:
                            frame[col] = pd.to_numeric(frame[col], errors="coerce")
                    if "tradestatus" in frame.columns:
                        frame = frame[frame["tradestatus"].astype(str) == "1"]
                    if "pctChg" not in frame.columns:
                        frame["pctChg"] = frame["close"].pct_change() * 100.0
                    if "volume" not in frame.columns:
                        frame["volume"] = np.nan
                    if "amount" not in frame.columns:
                        frame["amount"] = np.nan
                    frame = frame.rename(columns={"pctChg": "pct_chg"})
                    frame = frame[
                        ["date", "open", "high", "low", "close", "volume", "amount", "pct_chg"]
                    ]
                    frame = frame.dropna(
                        subset=["date", "open", "high", "low", "close"]
                    ).reset_index(drop=True)
                    if frame.empty:
                        raise NoDataError(f"BaoStock 数据为空（{symbol}）")
                    return frame
                except NoDataError:
                    # Provider is fine; this symbol just has no data (e.g. index
                    # not covered by BaoStock). Do not reset the session/retry.
                    raise
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    self._reset_session_unlocked(bs)
            raise ProviderError(f"BaoStock 取数失败：{last_error}")

    def _run_query(self, query_fn, with_fields: bool = False):
        """Run a baostock result query with login/retry, returning raw rows (and fields)."""
        with self._lock:
            bs = self._module()
            last_error: Exception | None = None
            for _attempt in range(2):
                try:
                    if not self._logged_in:
                        login = bs.login()
                        if str(login.error_code) != "0":
                            raise ProviderError(
                                f"BaoStock 登录失败：{login.error_msg or login.error_code}"
                            )
                        self._logged_in = True
                    result = query_fn(bs)
                    if str(result.error_code) != "0":
                        raise ProviderError(f"BaoStock 查询失败：{result.error_msg}")
                    fields = list(getattr(result, "fields", None) or [])
                    rows: list[list[str]] = []
                    while result.next():
                        rows.append(result.get_row_data())
                    if str(result.error_code) != "0":
                        raise ProviderError(f"BaoStock 读取数据失败：{result.error_msg}")
                    return (fields, rows) if with_fields else rows
                except ProviderError:
                    raise
                except Exception as exc:  # noqa: BLE001
                    last_error = exc
                    self._reset_session_unlocked(bs)
            raise ProviderError(f"BaoStock 取数失败：{last_error}")

    def query_index_constituents(self, index: str, on_date: str) -> list[dict[str, str]]:
        """Historical index constituents (hs300 / zz500) as of ``on_date``."""
        if index not in {"hs300", "zz500"}:
            raise NoDataError(f"BaoStock 成分查询暂不支持该指数：{index}")
        fn_name = "query_hs300_stocks" if index == "hs300" else "query_zz500_stocks"
        rows = self._run_query(lambda bs: getattr(bs, fn_name)(date=on_date))
        return [
            {"update_date": row[0], "code": row[1], "name": row[2]}
            for row in rows
            if len(row) >= 3 and row[1]
        ]

    def query_all_stocks(self, day: str) -> list[dict[str, str]]:
        rows = self._run_query(lambda bs: bs.query_all_stock(day=day))
        return [
            {"code": row[0], "trade_status": row[1], "name": row[2]}
            for row in rows
            if len(row) >= 3 and row[0]
        ]

    def query_trade_dates(self, start: str, end: str) -> list[str]:
        rows = self._run_query(lambda bs: bs.query_trade_dates(start_date=start, end_date=end))
        return [row[0] for row in rows if len(row) >= 2 and str(row[1]) == "1"]

    @staticmethod
    def _row_dict(fields: list[str], rows: list[list[str]]) -> dict[str, str | None] | None:
        if not rows:
            return None
        record: dict[str, str | None] = {}
        for key, value in zip(fields, rows[0]):
            text = str(value).strip() if value is not None else ""
            record[str(key)] = text if text != "" else None
        return record

    def query_profit_data(self, symbol: str, year: int, quarter: int) -> dict[str, str | None] | None:
        """Baostock quarterly profit indicators (with pubDate/statDate)."""
        fields, rows = self._run_query(
            lambda bs: bs.query_profit_data(code=symbol, year=int(year), quarter=int(quarter)),
            with_fields=True,
        )
        return self._row_dict(fields, rows)

    def query_stock_industry(self, symbol: str) -> dict[str, str | None] | None:
        """Baostock stock industry classification (证监会行业分类; snapshot at query time)."""
        fields, rows = self._run_query(
            lambda bs: bs.query_stock_industry(code=symbol), with_fields=True
        )
        return self._row_dict(fields, rows)

    def query_growth_data(self, symbol: str, year: int, quarter: int) -> dict[str, str | None] | None:
        """Baostock quarterly growth indicators (with pubDate/statDate)."""
        fields, rows = self._run_query(
            lambda bs: bs.query_growth_data(code=symbol, year=int(year), quarter=int(quarter)),
            with_fields=True,
        )
        return self._row_dict(fields, rows)

    def get_research_daily(self, symbol: str, start: str, end: str) -> pd.DataFrame:
        """Daily bars for research: 后复权 prices + turnover/status/isST.

        Unlike ``get_daily_kline`` this keeps suspended rows (tradestatus=0)
        and raw turnover/limit-related fields so the research layer can mark
        tradability itself. Adds no network retries beyond the shared session.
        """
        fields = (
            "date,code,open,high,low,close,preclose,volume,amount,"
            "turn,tradestatus,pctChg,isST"
        )

        def run(bs):
            return bs.query_history_k_data_plus(
                symbol,
                fields,
                start_date=start,
                end_date=end,
                frequency="d",
                adjustflag="1",  # 后复权
            )

        rows = self._run_query(run)
        if not rows:
            raise NoDataError(f"BaoStock 未返回研究日线（{symbol} {start}~{end}）")
        frame = pd.DataFrame(rows, columns=fields.split(","))
        for col in ("open", "high", "low", "close", "preclose", "volume", "amount", "turn", "pctChg"):
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        frame["tradestatus"] = pd.to_numeric(frame["tradestatus"], errors="coerce").fillna(0).astype(int)
        frame["isST"] = pd.to_numeric(frame["isST"], errors="coerce").fillna(0).astype(int)
        frame = frame.rename(columns={"pctChg": "pct_chg", "tradestatus": "trade_status", "isST": "is_st"})
        frame = frame.dropna(subset=["date", "close"]).sort_values("date").drop_duplicates("date", keep="last")
        return frame.reset_index(drop=True)

    def get_daily_kline(self, inst: dict[str, Any], start: str, end: str, adjust: str = "qfq") -> pd.DataFrame:
        return self._query(inst["symbol"], start, end, adjust, inst["type"] == "index")

    def health_check(self) -> str:
        inst = get_raw_instrument("sh.000300")
        if inst is None:
            raise ProviderError("缺少基准指数配置")
        end = _today_str()
        start = (date.today() - timedelta(days=20)).strftime("%Y-%m-%d")
        frame = self._query(inst["symbol"], start, end, "none", True)
        return f"连接正常：查询沪深300最近 {len(frame)} 个交易日成功"


# ---------------------------------------------------------------------------
# AkShare provider (fallback + future breadth/funds/derivatives)
# ---------------------------------------------------------------------------


class AkshareProvider:
    name = "akshare"
    label = "AkShare"

    def get_daily_kline(self, inst: dict[str, Any], start: str, end: str, adjust: str = "qfq") -> pd.DataFrame:
        import akshare as ak

        inst_type = inst["type"]
        if inst_type == "index":
            return self._get_index_daily(ak, inst, start, end)

        start_compact = start.replace("-", "")
        end_compact = end.replace("-", "")
        adjust_value = {"qfq": "qfq", "hfq": "hfq", "none": ""}.get(adjust, "qfq")
        code = inst["code"]

        if inst_type == "stock":
            frame = ak.stock_zh_a_hist(
                symbol=code,
                period="daily",
                start_date=start_compact,
                end_date=end_compact,
                adjust=adjust_value,
            )
            volume_multiplier = 100.0  # Eastmoney returns 手 for stocks
        elif inst_type == "etf":
            frame = ak.fund_etf_hist_em(
                symbol=code,
                period="daily",
                start_date=start_compact,
                end_date=end_compact,
                adjust=adjust_value,
            )
            volume_multiplier = 100.0
        else:
            raise ProviderError(f"AkShare 暂不支持该品种：{inst_type}")

        if frame is None or frame.empty:
            raise NoDataError(f"AkShare 未返回数据（{code}）")

        rename_map = {
            "日期": "date",
            "开盘": "open",
            "收盘": "close",
            "最高": "high",
            "最低": "low",
            "成交量": "volume",
            "成交额": "amount",
            "涨跌幅": "pct_chg",
        }
        frame = frame.rename(columns=rename_map)
        missing = [col for col in ("date", "open", "high", "low", "close") if col not in frame.columns]
        if missing:
            raise ProviderError(f"AkShare 返回字段异常，缺少：{missing}")

        frame = frame.copy()
        frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
        for col in ("open", "high", "low", "close"):
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        if "volume" not in frame.columns:
            frame["volume"] = np.nan
        else:
            frame["volume"] = pd.to_numeric(frame["volume"], errors="coerce") * volume_multiplier
        if "amount" not in frame.columns:
            frame["amount"] = np.nan
        else:
            frame["amount"] = pd.to_numeric(frame["amount"], errors="coerce")
        if "pct_chg" not in frame.columns:
            frame["pct_chg"] = frame["close"].pct_change() * 100.0
        else:
            frame["pct_chg"] = pd.to_numeric(frame["pct_chg"], errors="coerce")

        frame = frame[KLINE_COLUMNS].dropna(subset=["date", "open", "high", "low", "close"])
        frame = frame.reset_index(drop=True)
        if frame.empty:
            raise NoDataError(f"AkShare 数据清洗后为空（{code}）")
        return frame

    @staticmethod
    def _normalize_index_frame(raw: pd.DataFrame | None, start: str, end: str) -> pd.DataFrame:
        if raw is None or raw.empty:
            return pd.DataFrame(columns=KLINE_COLUMNS)
        frame = raw.copy()
        required = {"date", "open", "high", "low", "close"}
        if not required.issubset(frame.columns):
            return pd.DataFrame(columns=KLINE_COLUMNS)
        frame["date"] = pd.to_datetime(frame["date"]).dt.strftime("%Y-%m-%d")
        for col in ("open", "high", "low", "close", "volume"):
            if col not in frame.columns:
                frame[col] = np.nan
            frame[col] = pd.to_numeric(frame[col], errors="coerce")
        has_amount = "amount" in frame.columns
        frame["amount"] = (
            pd.to_numeric(frame["amount"], errors="coerce") if has_amount else np.nan
        )
        has_pct = "pct_chg" in frame.columns
        frame["pct_chg"] = (
            pd.to_numeric(frame["pct_chg"], errors="coerce")
            if has_pct
            else frame["close"].pct_change() * 100.0
        )
        frame = frame.sort_values("date").reset_index(drop=True)
        frame = frame[(frame["date"] >= start) & (frame["date"] <= end)]
        frame = frame[KLINE_COLUMNS].dropna(subset=["date", "open", "high", "low", "close"])
        frame = frame.reset_index(drop=True)
        if not frame.empty:
            frame["pct_chg"] = frame["pct_chg"].fillna(0.0)
        return frame

    def _get_index_daily(self, ak, inst: dict[str, Any], start: str, end: str) -> pd.DataFrame:
        """Index fallback that avoids Eastmoney's easily rate-limited push2 API.

        Sina is tried first; Eastmoney's renamed endpoint is a secondary option.
        """
        errors: list[str] = []
        sina_fn = getattr(ak, "index_zh_daily_sina", None)
        if callable(sina_fn):
            try:
                raw = sina_fn(symbol=inst["symbol"].replace(".", ""))
                frame = self._normalize_index_frame(raw, start, end)
                if not frame.empty:
                    return frame
                errors.append("index_zh_daily_sina 返回空")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"index_zh_daily_sina: {exc}")

        em_fn = getattr(ak, "index_zh_hist_em", None) or getattr(ak, "index_zh_a_hist", None)
        if callable(em_fn):
            try:
                raw = em_fn(
                    symbol=inst["code"],
                    period="daily",
                    start_date=start.replace("-", ""),
                    end_date=end.replace("-", ""),
                )
                renamed = raw.rename(
                    columns={
                        "日期": "date",
                        "开盘": "open",
                        "收盘": "close",
                        "最高": "high",
                        "最低": "low",
                        "成交量": "volume",
                        "成交额": "amount",
                        "涨跌幅": "pct_chg",
                    }
                )
                frame = self._normalize_index_frame(renamed, start, end)
                if not frame.empty:
                    return frame
                errors.append("指数东财接口返回空")
            except Exception as exc:  # noqa: BLE001
                errors.append(f"指数东财接口: {exc}")

        detail = "；".join(errors) if errors else "没有可用的指数接口"
        if any(token in detail for token in ("限流", "RateLimit", "429")):
            raise ProviderError(f"AkShare 指数接口被限流：{detail}")
        raise NoDataError(f"AkShare 指数取数失败：{detail}")

    def health_check(self) -> str:
        import akshare as ak

        version = getattr(ak, "__version__", "未知")
        return f"模块已加载（v{version}）；真实连通性会在取数时自动验证"
