#!/usr/bin/env python
"""Manual multi-source market data cross-validation (S1-020).

Read-only network script; not run by pytest or the app runtime. Sample quotes
from Tencent / Sina / Eastmoney (if reachable), compare index and stock/ETF
prices/pct/amount with explicit tolerances, and record Eastmoney breadth
internal-consistency checks.

Usage (repo root):
    uv run --directory backend python ../scripts/validate_market_sources.py
    uv run --directory backend python ../scripts/validate_market_sources.py \
        --out docs/research/source-validation-2026-12-21.json \
        --md-out docs/research/source-validation-2026-12-21.md
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
if str(BACKEND) not in sys.path:
    sys.path.insert(0, str(BACKEND))

from tradegame_backend.source_validation import render_markdown_report, run_validation  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Cross-validate free market data sources (read-only)")
    parser.add_argument("--out", default="", help="Optional JSON report path")
    parser.add_argument("--md-out", default="", help="Optional Markdown report path")
    args = parser.parse_args()

    report = run_validation()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {path}")
    else:
        print(text)

    if args.md_out:
        md_path = Path(args.md_out)
        md_path.parent.mkdir(parents=True, exist_ok=True)
        md_path.write_text(render_markdown_report(report), encoding="utf-8")
        print(f"wrote {md_path}")

    comparisons = report.get("comparisons") or {}
    primary = comparisons.get("tencent_vs_sina") or {}
    summary = primary.get("summary") or {}
    print(
        "summary tencent_vs_sina: "
        f"available={summary.get('available')} match={summary.get('match')} "
        f"diff={summary.get('diff')} missing={summary.get('missing')}; "
        f"sources available={[k for k, v in (report.get('sources') or {}).items() if v.get('available')]}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
