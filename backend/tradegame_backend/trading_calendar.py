"""Local A-share trading-day calendar (S4/PLT enhancement).

Loads the bundled ``data/cn_trade_dates.json`` generated from AkShare's Sina
trading calendar. The app never calls the network for calendar checks at
runtime; beyond the bundled range (currently 2018-01-01..2027-12-31) it falls
back to weekday-only heuristics and marks ``covered=False`` so callers can
surface the limitation. Years marked provisional (currently 2027) are derived
from the State Council holiday notice until the exchange/source calendar is
published; they are disclosed through ``provisional_years`` / notes.
"""

from __future__ import annotations

import json
from datetime import date, timedelta
from pathlib import Path
from typing import Any

_DATA_FILE = Path(__file__).resolve().with_name("data") / "cn_trade_dates.json"
_FALLBACK_SOURCE = "工作日近似（未找到内置交易日历文件）"


def _load_calendar() -> dict[str, Any]:
    try:
        raw = json.loads(_DATA_FILE.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001 - missing/corrupt calendar -> weekday fallback
        return {"loaded": False, "dates": set(), "source": _FALLBACK_SOURCE}
    dates_raw = raw.get("dates") if isinstance(raw, dict) else None
    dates = {str(item)[:10] for item in dates_raw if isinstance(item, str)} if isinstance(dates_raw, list) else set()
    if not dates:
        return {"loaded": False, "dates": set(), "source": _FALLBACK_SOURCE}
    provisional_raw = raw.get("provisional_years") if isinstance(raw, dict) else None
    provisional_years = (
        [int(item) for item in provisional_raw if isinstance(item, int) or str(item).isdigit()]
        if isinstance(provisional_raw, list)
        else []
    )
    return {
        "loaded": True,
        "dates": dates,
        "source": str(raw.get("source") or "本地交易日历"),
        "start_date": str(raw.get("start_date") or min(dates)),
        "end_date": str(raw.get("end_date") or max(dates)),
        "available_last_date": str(raw.get("available_last_date") or max(dates)),
        "fetched_at": str(raw.get("fetched_at") or ""),
        "provisional_years": provisional_years,
        "provisional_source": str(raw.get("provisional_source") or ""),
    }


_CALENDAR = _load_calendar()

CALENDAR_AVAILABLE: bool = bool(_CALENDAR.get("loaded"))
CALENDAR_SOURCE: str = str(_CALENDAR.get("source") or _FALLBACK_SOURCE)
CALENDAR_START: str = str(_CALENDAR.get("start_date") or "")
CALENDAR_END: str = str(_CALENDAR.get("end_date") or "")
CALENDAR_LAST_TRADE_DATE: str = str(_CALENDAR.get("available_last_date") or "")
CALENDAR_PROVISIONAL_YEARS: list[int] = list(_CALENDAR.get("provisional_years") or [])
CALENDAR_PROVISIONAL_SOURCE: str = str(_CALENDAR.get("provisional_source") or "")


def _provisional_suffix() -> str:
    if not CALENDAR_PROVISIONAL_YEARS:
        return ""
    years_text = "、".join(str(year) for year in CALENDAR_PROVISIONAL_YEARS)
    return f"；{years_text} 年为暂定，待交易所公告"


def calendar_freshness(meta: dict[str, Any], today: date | None = None) -> dict[str, Any]:
    """Assess whether the bundled calendar needs refreshing (S1-024 ops guard)."""
    ref = today or date.today()
    available = bool(meta.get("available"))
    end_text = str(meta.get("end_date") or "")
    next_year = ref.year + 1
    try:
        end_day = date.fromisoformat(end_text)
        next_year = end_day.year + 1
    except ValueError:
        end_day = None
    command = (
        "backend\\.venv\\Scripts\\python.exe scripts\\build_cn_trade_calendar.py "
        f"--end {next_year}-12-31"
    )
    if not available or end_day is None:
        return {
            "status": "unavailable",
            "days_remaining": None,
            "refresh_needed": True,
            "warning": "A 股交易日历不可用：当前按工作日估算，法定节假日可能不准确。",
            "refresh_command": command,
        }
    days_remaining = (end_day - ref).days
    if days_remaining < 0:
        return {
            "status": "expired",
            "days_remaining": days_remaining,
            "refresh_needed": True,
            "warning": (
                f"A 股交易日历已过期（覆盖至 {end_text}）：当前按工作日估算，法定节假日可能不准确，"
                "请更新交易日历文件。"
            ),
            "refresh_command": command,
        }
    if days_remaining <= 31:
        return {
            "status": "ending_soon",
            "days_remaining": days_remaining,
            "refresh_needed": True,
            "warning": (
                f"内置 A 股交易日历覆盖至 {end_text}（剩余 {days_remaining} 天）；"
                "跨年后未更新将按工作日估算，法定节假日可能不准确。请在新一年休市安排公布后更新交易日历。"
            ),
            "refresh_command": command,
        }
    return {
        "status": "ok",
        "days_remaining": days_remaining,
        "refresh_needed": False,
        "warning": None,
        "refresh_command": command,
    }


def calendar_meta(today: date | None = None) -> dict[str, Any]:
    base: dict[str, Any] = {
        "available": CALENDAR_AVAILABLE,
        "source": CALENDAR_SOURCE,
        "start_date": CALENDAR_START,
        "end_date": CALENDAR_END,
        "last_trade_date": CALENDAR_LAST_TRADE_DATE,
        "fetched_at": str(_CALENDAR.get("fetched_at") or ""),
        "provisional_years": CALENDAR_PROVISIONAL_YEARS,
        "provisional_source": CALENDAR_PROVISIONAL_SOURCE,
    }
    base.update(calendar_freshness(base, today))
    return base


def is_calendar_known(day: date) -> bool:
    if not CALENDAR_AVAILABLE:
        return False
    return CALENDAR_START <= day.isoformat() <= CALENDAR_END


def is_trade_day(day: date) -> bool:
    """True for an A-share trading day.

    Inside the bundled calendar range, dates are authoritative (holidays and
    weekends are both False). Outside the range, falls back to weekdays only.
    """
    if is_calendar_known(day):
        return day.isoformat() in _CALENDAR["dates"]
    return day.weekday() < 5


def previous_trade_day(day: date) -> date:
    """Walk backwards to the nearest trading day (including ``day`` itself)."""
    current = day
    # Guard against pathological corrupt calendars: never loop more than ~1 year.
    for _ in range(400):
        if is_trade_day(current):
            return current
        current -= timedelta(days=1)
    return current


def describe_calendar(day: date | None = None) -> dict[str, Any]:
    target = day or date.today()
    covered = is_calendar_known(target)
    if covered:
        note = (
            f"内置 A 股交易日历（{CALENDAR_START} ~ {CALENDAR_END}，来源：{CALENDAR_SOURCE}）"
            f"{_provisional_suffix()}"
        )
    elif not CALENDAR_AVAILABLE:
        note = "交易日历不可用：暂按工作日估算，法定节假日可能不准确"
    else:
        note = (
            f"日期超出内置交易日历范围（{CALENDAR_START} ~ {CALENDAR_END}）："
            "仅按工作日估算，法定节假日可能不准确；请更新交易日历文件"
        )
    return {
        "source": CALENDAR_SOURCE,
        "start_date": CALENDAR_START,
        "end_date": CALENDAR_END,
        "covered": covered,
        "is_trade_day": is_trade_day(target),
        "note": note,
    }
