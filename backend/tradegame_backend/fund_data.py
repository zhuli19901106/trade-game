"""Eastmoney public fund data provider (S5-001).

Fetches open-end fund data from public Eastmoney fund endpoints:
- ``fund.eastmoney.com/pingzhongdata/{code}.js``: full unit/cumulative NAV
  history, name, latest scale trend, current manager(s)
- ``api.fund.eastmoney.com/f10/lsjz``: latest disclosed NAV rows (freshness;
  page size is capped by the upstream at 20, so full history comes from the JS)
- ``fundf10.eastmoney.com/jjfl_{code}.html``: management / custody / sales
  service fee disclosure (optional; failure falls back to catalog reference fee)

Only parsing helpers and the network provider live here; metric computation and
demo fallback stay in ``FundService``.
"""

from __future__ import annotations

import json
import re
import threading
import time
from datetime import datetime, timedelta, timezone
from typing import Any

import requests

from .providers import ProviderError

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)


def _opt_float(value: Any) -> float | None:
    if value is None:
        return None
    text = str(value).strip()
    if text in ("", "-", "--", "null", "None"):
        return None
    try:
        number = float(text)
        return number if number == number else None
    except (TypeError, ValueError):
        return None


def _date_from_ms(value: Any) -> str | None:
    try:
        # Eastmoney timestamps are ms at 00:00 China time (previous day 16:00 UTC).
        dt = datetime.fromtimestamp(float(value) / 1000.0, tz=timezone.utc) + timedelta(hours=8)
        return dt.date().isoformat()
    except (TypeError, ValueError, OverflowError, OSError):
        return None


def _grab_js_var(text: str, name: str) -> str | None:
    match = re.search(
        rf"(?:var|let|const)\s+{re.escape(name)}\s*=\s*(.*?);",
        text or "",
        re.S,
    )
    if not match:
        return None
    return match.group(1).strip()


def _grab_js_json(text: str, name: str) -> Any:
    raw = _grab_js_var(text, name)
    if not raw:
        return None
    try:
        return json.loads(raw)
    except (TypeError, ValueError):
        return None


def parse_pingzhongdata(text: str) -> dict[str, Any]:
    """Parse the pingzhongdata JS blob into normalized series/profile fields."""
    raw_name = _grab_js_var(text, "fS_name")
    name: str | None = None
    if raw_name:
        try:
            parsed_name = json.loads(raw_name)
            name = str(parsed_name).strip() if parsed_name is not None else None
        except (TypeError, ValueError):
            name = raw_name.strip().strip('"').strip("'") or None

    unit_nav: dict[str, float] = {}
    trend = _grab_js_json(text, "Data_netWorthTrend")
    if isinstance(trend, list):
        for item in trend:
            if not isinstance(item, dict):
                continue
            day = _date_from_ms(item.get("x"))
            nav = _opt_float(item.get("y"))
            if day and nav is not None and nav > 0:
                unit_nav[day] = nav

    cumulative_nav: dict[str, float] = {}
    ac_trend = _grab_js_json(text, "Data_ACWorthTrend")
    if isinstance(ac_trend, list):
        for item in ac_trend:
            if not isinstance(item, (list, tuple)) or len(item) < 2:
                continue
            day = _date_from_ms(item[0])
            nav = _opt_float(item[1])
            if day and nav is not None and nav > 0:
                cumulative_nav[day] = nav
    if not cumulative_nav and unit_nav:
        cumulative_nav = dict(unit_nav)
    for day, nav in cumulative_nav.items():
        unit_nav.setdefault(day, nav)

    aum: float | None = None
    aum_date: str | None = None
    scale = _grab_js_json(text, "Data_fluctuationScale")
    if isinstance(scale, dict):
        categories = scale.get("categories") or []
        series = scale.get("series") or []
        if categories and series and isinstance(series[-1], dict):
            aum = _opt_float(series[-1].get("y"))
            aum_date = str(categories[-1]) if categories[-1] else None

    managers: list[str] = []
    raw_managers = _grab_js_json(text, "Data_currentFundManager")
    if isinstance(raw_managers, list):
        for item in raw_managers:
            if isinstance(item, dict):
                manager_name = str(item.get("name") or "").strip()
                if manager_name and manager_name not in managers:
                    managers.append(manager_name)

    return {
        "name": name,
        "unit_nav": unit_nav,
        "cumulative_nav": cumulative_nav,
        "aum": aum,
        "aum_date": aum_date,
        "managers": managers,
    }


def is_etf_fund_name(name: str | None) -> bool:
    """True for exchange-traded ETFs (but not OTC feeder funds named 联接)."""
    text = str(name or "").upper()
    return "ETF" in text and "联接" not in text


def parse_fund_search_payload(payload: Any, limit: int = 10) -> list[dict[str, Any]]:
    """Parse Eastmoney FundSearchAPI results into normalized OTC/ETF items.

    Non-fund entries (indices, stocks) have an empty FundBaseInfo and are
    skipped. ETFs are kept but flagged ``is_etf=true`` so the UI can point users
    to the market page; adding an ETF to 「我的基金」 is rejected server-side.
    """
    if not isinstance(payload, dict):
        return []
    items: list[dict[str, Any]] = []
    seen: set[str] = set()
    for entry in payload.get("Datas") or []:
        if not isinstance(entry, dict):
            continue
        category = entry.get("CATEGORYDESC")
        if category not in (None, "", "基金"):
            continue
        base = entry.get("FundBaseInfo")
        if not isinstance(base, dict) or not base:
            continue
        code = str(base.get("FCODE") or entry.get("CODE") or "").strip()
        name = str(base.get("SHORTNAME") or entry.get("NAME") or base.get("NAME") or "").strip()
        if not re.fullmatch(r"\d{6}", code) or not name or code in seen:
            continue
        seen.add(code)
        manager_raw = base.get("JJJL")
        if isinstance(manager_raw, list):
            manager = "、".join(str(item).strip() for item in manager_raw if str(item).strip()) or None
        else:
            manager = str(manager_raw or "").strip() or None
        nav_date = str(base.get("FSRQ") or "").strip() or None
        items.append(
            {
                "code": code,
                "name": name,
                "type": str(base.get("FTYPE") or "").strip() or None,
                "company": str(base.get("JJGS") or "").strip() or None,
                "manager": manager,
                "nav": _opt_float(base.get("DWJZ")),
                "nav_date": nav_date,
                "is_etf": is_etf_fund_name(name),
            }
        )
        if len(items) >= max(1, int(limit)):
            break
    return items


def parse_lsjz_payload(payload: Any) -> list[dict[str, Any]]:
    """Parse the latest NAV list from api.fund.eastmoney.com/f10/lsjz."""
    if not isinstance(payload, dict):
        return []
    rows_raw = (payload.get("Data") or {}).get("LSJZList") or []
    rows: list[dict[str, Any]] = []
    if not isinstance(rows_raw, list):
        return rows
    for item in rows_raw:
        if not isinstance(item, dict):
            continue
        day = str(item.get("FSRQ") or "").strip()
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", day):
            continue
        rows.append(
            {
                "date": day,
                "unit_nav": _opt_float(item.get("DWJZ")),
                "cumulative_nav": _opt_float(item.get("LJJZ")),
                "daily_growth": _opt_float(item.get("JZZZL")),
            }
        )
    rows.sort(key=lambda row: row["date"])
    return rows


def parse_fee_html(html: str) -> dict[str, float | None]:
    """Parse annual fee rates (as decimals) from fundf10 fee disclosure page."""
    text = re.sub(r"<[^>]+>", " ", html or "")
    text = re.sub(r"\s+", " ", text)

    def rate(label: str) -> float | None:
        match = re.search(rf"{label}\s*([\d.]+)\s*%", text)
        if not match:
            return None
        value = _opt_float(match.group(1))
        return round(value / 100.0, 6) if value is not None else None

    return {
        "management_fee": rate("管理费率"),
        "custody_fee": rate("托管费率"),
        "sales_service_fee": rate("销售服务费率"),
    }


def merge_nav_series(
    parsed: dict[str, Any], latest_rows: list[dict[str, Any]]
) -> tuple[dict[str, float], dict[str, float]]:
    """Merge pingzhongdata full history with fresher lsjz rows."""
    unit_nav = dict(parsed.get("unit_nav") or {})
    cumulative_nav = dict(parsed.get("cumulative_nav") or {})
    for row in latest_rows or []:
        day = row.get("date")
        if not day:
            continue
        if row.get("unit_nav") is not None and float(row["unit_nav"]) > 0:
            unit_nav[day] = float(row["unit_nav"])
        if row.get("cumulative_nav") is not None and float(row["cumulative_nav"]) > 0:
            cumulative_nav[day] = float(row["cumulative_nav"])
    for day, nav in cumulative_nav.items():
        unit_nav.setdefault(day, nav)
    for day, nav in unit_nav.items():
        cumulative_nav.setdefault(day, nav)
    return unit_nav, cumulative_nav


class EastmoneyFundProvider:
    name = "eastmoney_fund"
    PINGZHONG_URL = "https://fund.eastmoney.com/pingzhongdata/{code}.js"
    LSJZ_URL = "https://api.fund.eastmoney.com/f10/lsjz"
    FEE_URL = "https://fundf10.eastmoney.com/jjfl_{code}.html"

    def __init__(self) -> None:
        self._local = threading.local()

    def _session(self) -> requests.Session:
        session = getattr(self._local, "session", None)
        if session is None:
            session = requests.Session()
            session.headers.update(
                {"User-Agent": USER_AGENT, "Referer": "https://fund.eastmoney.com/"}
            )
            self._local.session = session
        return session

    def _fetch_pingzhong(self, code: str) -> dict[str, Any]:
        response = self._session().get(
            self.PINGZHONG_URL.format(code=code),
            headers={"Referer": "https://fund.eastmoney.com/"},
            timeout=10,
        )
        response.raise_for_status()
        response.encoding = "utf-8"
        parsed = parse_pingzhongdata(response.text or "")
        if not parsed.get("cumulative_nav"):
            raise ProviderError(f"基金 {code} 历史净值未返回数据")
        return parsed

    def _fetch_latest(self, code: str) -> list[dict[str, Any]]:
        # Freshness only; if it fails we still have the full pingzhongdata history.
        try:
            response = self._session().get(
                self.LSJZ_URL,
                params={"fundCode": code, "pageIndex": "1", "pageSize": "20"},
                headers={"Referer": f"https://fundf10.eastmoney.com/jjjz_{code}.html"},
                timeout=10,
            )
            response.raise_for_status()
            return parse_lsjz_payload(response.json())
        except Exception:  # noqa: BLE001 - optional freshness refresh
            return []

    SEARCH_URL = "https://fundsuggest.eastmoney.com/FundSearch/api/FundSearchAPI.ashx"
    JBGK_URL = "https://fundf10.eastmoney.com/jbgk_{code}.html"

    def search_funds(self, query: str, limit: int = 10) -> list[dict[str, Any]]:
        response = self._session().get(
            self.SEARCH_URL,
            params={"m": "1", "key": query},
            headers={"Referer": "https://fund.eastmoney.com/"},
            timeout=8,
        )
        response.raise_for_status()
        return parse_fund_search_payload(response.json(), limit=limit)

    def fetch_basic_meta(self, code: str) -> dict[str, Any]:
        """Fetch jbgk basic profile (fund type/company/benchmark/fees).

        Returns ``{}`` when the page is unavailable; callers treat basic meta as
        optional and fall back to pingzhongdata / search metadata.
        """
        from .etf_data import parse_jbgk_html

        for attempt in range(2):
            try:
                response = self._session().get(
                    self.JBGK_URL.format(code=code),
                    headers={"Referer": f"https://fundf10.eastmoney.com/jbgk_{code}.html"},
                    timeout=10,
                )
                if response.status_code >= 500:
                    raise ProviderError(f"基金档案页返回 HTTP {response.status_code}")
                response.raise_for_status()
                response.encoding = "utf-8"
                return parse_jbgk_html(response.text or "")
            except Exception:  # noqa: BLE001 - basic metadata is optional
                if attempt == 0:
                    time.sleep(0.35)
        return {}

    def _fetch_fees(self, code: str) -> dict[str, float | None]:
        empty = {
            "management_fee": None,
            "custody_fee": None,
            "sales_service_fee": None,
        }
        for attempt in range(2):
            try:
                response = self._session().get(
                    self.FEE_URL.format(code=code),
                    headers={"Referer": f"https://fundf10.eastmoney.com/jjfl_{code}.html"},
                    timeout=10,
                )
                if response.status_code >= 500:
                    raise ProviderError(f"基金档案页返回 HTTP {response.status_code}")
                response.raise_for_status()
                response.encoding = "utf-8"
                return parse_fee_html(response.text or "")
            except Exception:  # noqa: BLE001 - fees are optional metadata
                if attempt == 0:
                    time.sleep(0.35)
        return empty

    def fetch_fund(self, code: str) -> dict[str, Any]:
        parsed = self._fetch_pingzhong(code)
        latest_rows = self._fetch_latest(code)
        unit_nav, cumulative_nav = merge_nav_series(parsed, latest_rows)
        if not cumulative_nav:
            raise ProviderError(f"基金 {code} 净值序列为空")
        fees = self._fetch_fees(code)
        return {
            "code": code,
            "name": parsed.get("name"),
            "unit_nav": unit_nav,
            "cumulative_nav": cumulative_nav,
            "aum": parsed.get("aum"),
            "aum_date": parsed.get("aum_date"),
            "managers": parsed.get("managers") or [],
            "fees": fees,
            "latest_rows": len(latest_rows),
        }
