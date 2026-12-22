#!/usr/bin/env python
"""Build the local A-share trading-day calendar from AkShare (Sina calendar).

Usage (from repo root, using the backend venv):
    backend\\.venv\\Scripts\\python.exe scripts\\build_cn_trade_calendar.py
or:
    uv run --directory backend python ../scripts/build_cn_trade_calendar.py

The app never requests this at runtime: the generated JSON is bundled in
``backend/tradegame_backend/data/cn_trade_dates.json``. Update it when the
official next-year exchange calendar is published (usually Dec/Jan) and rerun
the backend tests.

When the source calendar does not yet include a year that already has an
official State Council holiday notice, the script appends a *provisional*
weekday schedule derived from that notice (weekends and statutory holidays are
closed; weekend make-up workdays remain closed on the exchanges). Provisional
years are recorded in the JSON and replaced automatically once the source
calendar publishes the official dates.
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

# Statutory holiday schedules published by the State Council. A-share exchanges
# are closed on weekends and on statutory holidays (weekend make-up workdays do
# not open the market), so the provisional schedule is the weekday set minus
# statutory holiday weekdays. Replace with official AkShare data once available.
PROVISIONAL_SCHEDULES: dict[int, dict[str, Any]] = {
    2027: {
        "notice": "国务院办公厅关于2027年部分节假日安排的通知（国办发明电〔2026〕10号）",
        "closed_ranges": [
            ("2027-01-01", "2027-01-03"),  # 元旦
            ("2027-02-05", "2027-02-13"),  # 春节
            ("2027-04-03", "2027-04-05"),  # 清明节
            ("2027-05-01", "2027-05-05"),  # 劳动节
            ("2027-06-09", "2027-06-09"),  # 端午节
            ("2027-09-15", "2027-09-15"),  # 中秋节
            ("2027-10-01", "2027-10-07"),  # 国庆节
        ],
    },
}


def _iter_dates(start: date, end: date):
    current = start
    while current <= end:
        yield current
        current += timedelta(days=1)


def provisional_year_dates(year: int) -> list[str]:
    spec = PROVISIONAL_SCHEDULES.get(year)
    if not spec:
        return []
    closed: set[date] = set()
    for start_text, end_text in spec["closed_ranges"]:
        closed.update(_iter_dates(date.fromisoformat(start_text), date.fromisoformat(end_text)))
    return [
        day.isoformat()
        for day in _iter_dates(date(year, 1, 1), date(year, 12, 31))
        if day.weekday() < 5 and day not in closed
    ]


def main() -> int:
    parser = argparse.ArgumentParser(description="Build local CN A-share trading calendar JSON")
    parser.add_argument("--start", default="2018-01-01")
    parser.add_argument("--end", default="2027-12-31")
    parser.add_argument(
        "--out",
        default=str(Path(__file__).resolve().parents[1] / "backend" / "tradegame_backend" / "data" / "cn_trade_dates.json"),
    )
    args = parser.parse_args()

    try:
        import akshare as ak
    except Exception as exc:  # noqa: BLE001
        raise SystemExit(f"需要先安装后端依赖（uv sync --directory backend）：{exc}") from exc

    fn = getattr(ak, "calendar_trade_date_hist_sina", None) or getattr(ak, "tool_trade_date_hist_sina", None)
    if fn is None:
        raise SystemExit("当前 AkShare 版本没有交易日历接口 calendar_trade_date_hist_sina")
    frame = fn()
    if frame is None or len(frame) == 0:
        raise SystemExit("交易日历接口返回空数据")

    col = frame.columns[0]
    source_dates = sorted({str(value)[:10] for value in frame[col].tolist() if str(value)[:4].isdigit()})
    if not source_dates:
        raise SystemExit("交易日历接口没有可用日期")
    available_last = source_dates[-1]

    start = args.start
    end = args.end
    start_year = int(start[:4])
    end_year = int(end[:4])
    provisional_years: list[int] = []
    provisional_sources: list[str] = []
    extra_dates: list[str] = []
    for year in range(start_year, end_year + 1):
        if any(item.startswith(f"{year}-") for item in source_dates):
            continue
        spec = PROVISIONAL_SCHEDULES.get(year)
        if spec is None:
            continue
        provisional_years.append(year)
        provisional_sources.append(f"{year}: {spec['notice']}（暂定，待交易所公告）")
        extra_dates.extend(provisional_year_dates(year))

    all_dates = sorted(set(source_dates) | set(extra_dates))
    selected = [item for item in all_dates if start <= item <= end]
    if not selected:
        raise SystemExit("筛选区间内没有交易日")
    payload = {
        "market": "CN A-share",
        "source": "AkShare calendar_trade_date_hist_sina (Sina finance trade calendar)",
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "start_date": start,
        "end_date": end,
        "available_first_date": source_dates[0],
        "available_last_date": selected[-1],
        "source_available_last_date": available_last,
        "provisional_years": provisional_years,
        "provisional_source": "；".join(provisional_sources) if provisional_sources else None,
        "dates": selected,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    provisional_note = f"；暂定年份 {provisional_years}" if provisional_years else ""
    print(
        f"wrote {out}: {len(selected)} trading days ({selected[0]} .. {selected[-1]}); "
        f"source available last={available_last}{provisional_note}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
