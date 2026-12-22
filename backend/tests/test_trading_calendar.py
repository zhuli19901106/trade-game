from __future__ import annotations

from datetime import date, datetime

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.main import create_app
from tradegame_backend.realtime import SH_TZ, get_market_status, latest_trade_date
from tradegame_backend.trading_calendar import (
    CALENDAR_END,
    CALENDAR_LAST_TRADE_DATE,
    CALENDAR_SOURCE,
    CALENDAR_START,
    calendar_meta,
    describe_calendar,
    is_calendar_known,
    is_trade_day,
    previous_trade_day,
)


def test_bundled_cn_trade_calendar_holidays_and_fallback():
    meta = calendar_meta()
    assert meta["available"] is True
    assert "AkShare" in CALENDAR_SOURCE or "Sina" in CALENDAR_SOURCE
    assert CALENDAR_START == "2018-01-01" and CALENDAR_END == "2027-12-31"
    assert CALENDAR_LAST_TRADE_DATE == "2027-12-31"
    assert meta["provisional_years"] == [2027]
    assert "2027" in meta["provisional_source"]
    assert is_calendar_known(date(2026, 12, 21)) is True

    # 2026 National Day closure: Thu 10-01, Fri 10-02, Mon 10-05..Wed 10-07.
    for holiday in (date(2026, 10, 1), date(2026, 10, 2), date(2026, 10, 5), date(2026, 10, 7)):
        assert is_trade_day(holiday) is False, holiday
    # Thursday 2026-10-08 is the first trading day after the holiday.
    assert is_trade_day(date(2026, 10, 8)) is True
    assert is_trade_day(date(2026, 9, 30)) is True
    # Spring Festival and weekend checks.
    assert is_trade_day(date(2026, 2, 17)) is False
    assert is_trade_day(date(2026, 2, 24)) is True
    assert is_trade_day(date(2026, 10, 3)) is False  # Saturday
    assert previous_trade_day(date(2026, 10, 1)) == date(2026, 9, 30)
    assert previous_trade_day(date(2026, 10, 8)) == date(2026, 10, 8)

    # 2027 provisional schedule from the State Council holiday notice:
    # New Year (Fri 01-01), Spring Festival (02-05..02-12 weekdays), National Day.
    for holiday in (
        date(2027, 1, 1),
        date(2027, 2, 5),
        date(2027, 2, 12),
        date(2027, 10, 1),
        date(2027, 10, 7),
    ):
        assert is_trade_day(holiday) is False, holiday
    assert is_trade_day(date(2027, 1, 4)) is True
    assert is_trade_day(date(2027, 1, 31)) is False  # Sunday make-up workday, exchange closed
    assert is_trade_day(date(2027, 2, 15)) is True
    assert is_trade_day(date(2027, 10, 8)) is True
    assert previous_trade_day(date(2027, 1, 1)) == date(2026, 12, 31)

    # Dates outside the bundled range fall back to weekdays and disclose it.
    future = date(2028, 1, 3)  # Monday
    assert is_calendar_known(future) is False
    assert is_trade_day(future) is True
    info = describe_calendar(future)
    assert info["covered"] is False and "超出内置交易日历范围" in info["note"]
    covered = describe_calendar(date(2026, 10, 1))
    assert covered["covered"] is True and covered["is_trade_day"] is False
    assert "2027-12-31" in covered["note"] and "暂定" in covered["note"]


def test_latest_trade_date_and_market_status_use_holiday_calendar():
    def at(year, month, day, hour, minute=0):
        return datetime(year, month, day, hour, minute, tzinfo=SH_TZ)

    # National Day morning: closed all day, latest trade date = 2026-09-30.
    holiday = get_market_status(at(2026, 10, 1, 10))
    assert holiday["phase"] == "closed" and holiday["label"] == "休市"
    assert holiday["is_trading"] is False and holiday["is_trade_day"] is False
    assert holiday["trade_date"] == "2026-09-30"
    assert holiday["calendar"]["covered"] is True and holiday["calendar"]["is_trade_day"] is False
    assert latest_trade_date(at(2026, 10, 1, 10)) == "2026-09-30"

    # Reopen Thursday 2026-10-08: before 09:15 uses previous trade date; auction/trading use 10-08.
    assert latest_trade_date(at(2026, 10, 8, 9)) == "2026-09-30"
    pre = get_market_status(at(2026, 10, 8, 9))
    assert pre["phase"] == "pre_open" and pre["is_trading"] is False and pre["trade_date"] == "2026-09-30"
    auction = get_market_status(at(2026, 10, 8, 9, 20))
    assert auction["phase"] == "auction" and auction["is_trading"] is True
    assert auction["trade_date"] == "2026-10-08" and auction["is_trade_day"] is True
    trading = get_market_status(at(2026, 10, 8, 10))
    assert trading["phase"] == "trading" and trading["is_trading"] is True
    lunch = get_market_status(at(2026, 10, 8, 12))
    assert lunch["phase"] == "lunch" and lunch["is_trading"] is False
    closed = get_market_status(at(2026, 10, 8, 15, 1))
    assert closed["phase"] == "closed" and closed["is_trading"] is False
    assert closed["trade_date"] == "2026-10-08"

    # Weekend remains closed and maps to Friday.
    weekend = get_market_status(at(2026, 12, 20, 10))
    assert weekend["phase"] == "closed" and weekend["is_trading"] is False
    assert weekend["trade_date"] == "2026-12-18"

    # 2027 New Year holiday (Friday) maps to the last trading day of 2026.
    new_year = get_market_status(at(2027, 1, 1, 10))
    assert new_year["phase"] == "closed" and new_year["is_trading"] is False
    assert new_year["trade_date"] == "2026-12-31"


@pytest.fixture()
def client(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-demo.md").write_text(
        "---\ntitle: 示例章节\norder: 1\nsummary: 用于测试的章节\ncategory: 入门\n---\n\n# 示例章节\n\n正文内容。\n",
        encoding="utf-8",
    )
    settings = Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=True)
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_calendar_freshness_warns_before_coverage_ends():
    from tradegame_backend.trading_calendar import calendar_freshness

    base = calendar_meta(date(2026, 11, 1))
    assert base["status"] == "ok" and base["refresh_needed"] is False and base["warning"] is None
    assert base["days_remaining"] == 425

    soon = calendar_meta(date(2027, 12, 21))
    assert soon["status"] == "ending_soon" and soon["refresh_needed"] is True
    assert soon["days_remaining"] == 10 and "2027-12-31" in soon["warning"]
    assert "--end 2028-12-31" in soon["refresh_command"]
    assert "build_cn_trade_calendar.py" not in soon["warning"]

    expired = calendar_meta(date(2028, 1, 4))
    assert expired["status"] == "expired" and expired["refresh_needed"] is True
    assert "已过期" in expired["warning"] and "--end 2028-12-31" in expired["refresh_command"]

    missing = calendar_freshness({"available": False, "end_date": ""}, date(2026, 12, 21))
    assert missing["status"] == "unavailable" and missing["refresh_needed"] is True
    assert "不可用" in missing["warning"]


def test_market_status_endpoint_exposes_calendar(client):
    status = client.get("/api/market/status")
    assert status.status_code == 200
    body = status.json()
    assert {"phase", "label", "is_trading", "is_trade_day", "trade_date", "calendar"} <= set(body)
    calendar = body["calendar"]
    assert {"source", "start_date", "end_date", "covered", "is_trade_day", "note"} <= set(calendar)
    assert calendar["start_date"] == "2018-01-01" and calendar["end_date"] == "2027-12-31"
    # trade_date must always be a real trading day in the bundled calendar.
    trade_day = date.fromisoformat(body["trade_date"])
    assert is_trade_day(trade_day) is True
    system = client.get("/api/system/status").json()
    calendar_meta = system["trading_calendar"]
    assert calendar_meta["available"] is True
    assert calendar_meta["start_date"] == "2018-01-01" and calendar_meta["end_date"] == "2027-12-31"
    assert calendar_meta["last_trade_date"] == "2027-12-31"
    assert calendar_meta["provisional_years"] == [2027]
    assert "AkShare" in calendar_meta["source"] or "Sina" in calendar_meta["source"]
    assert {"status", "days_remaining", "refresh_needed", "warning", "refresh_command"} <= set(calendar_meta)
