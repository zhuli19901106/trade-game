"""Read-only probe of potential fund-flow fallback sources (S1-018/S1-010/S2-004).

Manual research script only (never called by app runtime or pytest). Probes
Eastmoney endpoints, Sina board/stock money-flow endpoints and THS page, records
availability/timing/fields, and explains why no same-definition fallback is
wired into the app while Eastmoney is rate-limited.
"""

from __future__ import annotations

import time
from typing import Any, Callable

import requests

from .config import APP_NAME
from .providers import iso_now

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/126.0 Safari/537.36"
)
SINA_BASE = "https://vip.stock.finance.sina.com.cn/quotes_service/api/json_v2.php/"


def _num(value: Any) -> float | None:
    if value is None:
        return None
    try:
        text = str(value).strip()
        if text in ("", "-", "--", "null", "None"):
            return None
        number = float(text)
        return number if number == number else None
    except (TypeError, ValueError):
        return None


def parse_sina_board_rows(rows: Any) -> list[dict[str, Any]]:
    """Normalize ssl_bkzj_bk rows (sector net inflow, NOT Eastmoney main flow)."""
    if not isinstance(rows, list):
        return []
    result: list[dict[str, Any]] = []
    for item in rows:
        if not isinstance(item, dict):
            continue
        code = str(item.get("category") or "").strip()
        name = str(item.get("name") or "").strip()
        net = _num(item.get("netamount"))
        if not code or not name or net is None:
            continue
        ratio = _num(item.get("ratioamount"))
        change_ratio = _num(item.get("avg_changeratio"))
        result.append(
            {
                "sector_code": code,
                "name": name,
                "net_inflow": net,
                "net_inflow_ratio_pct": round(ratio * 100.0, 4) if ratio is not None else None,
                "pct_chg": round(change_ratio * 100.0, 4) if change_ratio is not None else None,
                "lead_symbol": str(item.get("ts_symbol") or "") or None,
                "lead_name": str(item.get("ts_name") or "") or None,
            }
        )
    return result


def _timed(name: str, fn: Callable[[], dict[str, Any]]) -> dict[str, Any]:
    started = time.perf_counter()
    try:
        data = fn()
        return {
            "available": True,
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "error": None,
            "data": data,
        }
    except Exception as exc:  # noqa: BLE001 - probe records failures honestly
        return {
            "available": False,
            "elapsed_ms": round((time.perf_counter() - started) * 1000.0, 1),
            "error": f"{type(exc).__name__}: {str(exc)[:200]}",
            "data": None,
        }


def run_probe() -> dict[str, Any]:
    session = requests.Session()
    session.headers.update({"User-Agent": USER_AGENT, "Referer": "https://quote.eastmoney.com/"})
    sina_headers = {"User-Agent": USER_AGENT, "Referer": "https://finance.sina.com.cn/"}

    def em_get(url: str) -> dict[str, Any]:
        response = session.get(url, timeout=6)
        response.raise_for_status()
        return {"status": response.status_code, "bytes": len(response.content or b"")}

    def em_flow(url: str, lmt: int) -> dict[str, Any]:
        response = session.get(
            url,
            params={
                "lmt": str(lmt),
                "klt": "101",
                "secid": "1.600519",
                "fields1": "f1,f2,f3,f7",
                "fields2": "f51,f52,f53,f54,f55,f56,f57,f58,f59,f60,f61,f62,f63,f64,f65",
            },
            timeout=6,
        )
        response.raise_for_status()
        payload = response.json()
        klines = (payload.get("data") or {}).get("klines") or []
        if not klines:
            raise RuntimeError("东方财富 fflow 未返回 klines")
        dates = [str(line).split(",")[0] for line in klines]
        return {
            "status": response.status_code,
            "rows": len(klines),
            "first_date": dates[0],
            "last_date": dates[-1],
        }

    def probe_sina_board(fenlei: int, label: str) -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            response = session.get(
                SINA_BASE + "MoneyFlow.ssl_bkzj_bk",
                params={"page": "1", "num": "5", "sort": "netamount", "asc": "0", "fenlei": str(fenlei)},
                headers=sina_headers,
                timeout=8,
            )
            response.raise_for_status()
            rows = parse_sina_board_rows(response.json())
            return {
                "label": label,
                "rows": len(rows),
                "fields": sorted(rows[0].keys()) if rows else [],
                "top": [
                    {
                        "sector_code": row["sector_code"],
                        "name": row["name"],
                        "net_inflow": row["net_inflow"],
                        "net_inflow_ratio_pct": row["net_inflow_ratio_pct"],
                    }
                    for row in rows[:3]
                ],
            }

        return _timed(f"sina_board_{label}", fetch)

    def probe_sina_stock_intraday() -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            response = session.get(
                SINA_BASE + "MoneyFlow.ssi_ssfx_flzjtj",
                params={"daima": "sh600519"},
                headers=sina_headers,
                timeout=8,
            )
            response.raise_for_status()
            data = response.json()
            keys = sorted(data.keys()) if isinstance(data, dict) else []
            has_tiers = all(f"r{i}_in" in keys and f"r{i}_out" in keys for i in range(4))
            return {
                "keys": keys,
                "has_r0_r3_tiers": has_tiers,
                "netamount": _num(data.get("netamount")) if isinstance(data, dict) else None,
                "note": "仅当日分时/日内分档（新浪口径），无历史序列",
            }

        return _timed("sina_stock_intraday", fetch)

    def probe_sina_stock_history() -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            response = session.get(
                SINA_BASE + "MoneyFlow.ssl_qsfx_zjlrqs",
                params={"page": "1", "num": "30", "sort": "opendate", "asc": "0", "daima": "sh600519"},
                headers=sina_headers,
                timeout=8,
            )
            response.raise_for_status()
            rows = response.json()
            if not isinstance(rows, list):
                rows = []
            keys = sorted(rows[0].keys()) if rows and isinstance(rows[0], dict) else []
            return {
                "rows": len(rows),
                "first_date": rows[0].get("opendate") if rows else None,
                "last_date": rows[-1].get("opendate") if rows else None,
                "keys": keys,
                "has_r1_r3_tiers": any(k in keys for k in ("r1_net", "r1_in", "r2_net", "r3_net")),
            }

        return _timed("sina_stock_history", fetch)

    def probe_ths() -> dict[str, Any]:
        def fetch() -> dict[str, Any]:
            response = session.get(
                "https://data.10jqka.com.cn/funds/ggzjl/field/zdf/order/desc/ajax/1/free/1/",
                headers={"User-Agent": USER_AGENT, "Referer": "https://data.10jqka.com.cn/funds/ggzjl/"},
                timeout=12,
            )
            response.raise_for_status()
            return {"status": response.status_code, "bytes": len(response.content or b"")}

        return _timed("ths_stock_fund_flow", fetch)

    sources = {
        "eastmoney_clist": _timed(
            "eastmoney_clist",
            lambda: em_get(
                "https://push2.eastmoney.com/api/qt/clist/get?pn=1&pz=3&po=1&np=1&fltt=2&invt=2"
                "&fid=f62&fs=m:0+t:6,m:0+t:80,m:1+t:2,m:1+t:23&fields=f2,f3,f12,f13,f14,f62,f184"
            ),
        ),
        "eastmoney_ulist": _timed(
            "eastmoney_ulist",
            lambda: em_get(
                "https://push2.eastmoney.com/api/qt/ulist.np/get?fltt=2&invt=2&secids=1.000001&fields=f2,f3"
            ),
        ),
        "eastmoney_fflow_push2": _timed(
            "eastmoney_fflow_push2",
            lambda: em_flow(
                "https://push2.eastmoney.com/api/qt/stock/fflow/daykline/get", 30
            ),
        ),
        "eastmoney_fflow_push2his": _timed(
            "eastmoney_fflow_push2his",
            lambda: em_flow(
                "https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get", 30
            ),
        ),
        "sina_board_industry": probe_sina_board(0, "industry"),
        "sina_board_concept": probe_sina_board(1, "concept"),
        "sina_board_region": probe_sina_board(2, "classification_industry_or_region"),
        "sina_stock_intraday": probe_sina_stock_intraday(),
        "sina_stock_history": probe_sina_stock_history(),
        "ths_stock_fund_flow": probe_ths(),
    }
    return {
        "format": "tradegame-fundflow-probe",
        "version": 1,
        "generated_at": iso_now(),
        "app": {"name": APP_NAME, "version": "probe"},
        "sources": sources,
        "conclusions": [
            "东财 clist/ulist 对当前 IP 仍限流（RemoteDisconnected），大盘资金流排行（今日/3日/5日）继续走 stale 缓存 → 明确标注演示数据，不伪造真实资金流。",
            "东财个股 fflow/daykline：push2.eastmoney.com 仅返回最新 1 行（lmt=30 仍 1 行），push2his.eastmoney.com 返回完整 30/60 行历史；因此个股资金流 provider 改为优先 push2his、失败时才回退 push2 最新 1 行；S2-004 个股资金流（今日/3/5/10 日）现可展示真实数据。",
            "新浪板块资金流 ssl_bkzj_bk 可用（行业/概念等），提供的是板块净流入 netamount / 净流入率 ratioamount（全部单口径）而非东财“主力=超大单+大单”个股口径，且主体是板块不是个股；本轮不接入为个股资金流排行备用源，避免口径混淆。",
            "新浪个股历史 ssl_qsfx_zjlrqs 只有 netamount、r0_net 等字段，无 r1–r3 分档；ssi_ssfx_flzjtj 仅当日日内分档。二者均无法还原东财五档与多日窗口，不接入个股资金流面板。",
            "同花顺 ggzjl 返回 401（反爬/JS 校验），不自动抓取。",
            "后续如东财 clist 恢复或发现口径透明且字段齐全的第三源，先在此探针脚本中记录字段/延迟/稳定性，再接入并同步口径词典、测试与 UI 标注；S1-018/S1-010 维持部分完成。",
        ],
    }
