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
"""

from __future__ import annotations

import argparse
import json
from datetime import date, datetime, timezone
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description="Build local CN A-share trading calendar JSON")
    parser.add_argument("--start", default="2018-01-01")
    parser.add_argument("--end", default="2026-12-31")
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
    dates = sorted({str(value)[:10] for value in frame[col].tolist() if str(value)[:4].isdigit()})
    start = args.start
    end = args.end
    selected = [item for item in dates if start <= item <= end]
    available_last = dates[-1] if dates else ""
    if not selected:
        raise SystemExit("筛选区间内没有交易日")
    payload = {
        "market": "CN A-share",
        "source": "AkShare calendar_trade_date_hist_sina (Sina finance trade calendar)",
        "fetched_at": datetime.now(timezone.utc).replace(microsecond=0).isoformat(),
        "start_date": start,
        "end_date": end,
        "available_first_date": dates[0],
        "available_last_date": available_last,
        "dates": selected,
    }
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {out}: {len(selected)} trading days ({selected[0]} .. {selected[-1]}); source available last={available_last}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
