#!/usr/bin/env python
"""Manual read-only probe of potential fund-flow fallback sources.

Usage (repo root):
    uv run --directory backend python ../scripts/probe_fund_flow_sources.py
    uv run --directory backend python ../scripts/probe_fund_flow_sources.py --out docs/research/fund-flow-probe-2026-12-21.json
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

from tradegame_backend.fund_flow_probe import run_probe  # noqa: E402


def main() -> int:
    parser = argparse.ArgumentParser(description="Probe fund-flow fallback data sources (read-only)")
    parser.add_argument("--out", default="", help="Optional JSON report path")
    args = parser.parse_args()
    report = run_probe()
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        path = Path(args.out)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text + "\n", encoding="utf-8")
        print(f"wrote {path}")
    else:
        print(text)
    for name, info in report["sources"].items():
        print(f"{name}: available={info['available']} elapsed_ms={info['elapsed_ms']} error={str(info['error'])[:90] if info['error'] else '—'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
