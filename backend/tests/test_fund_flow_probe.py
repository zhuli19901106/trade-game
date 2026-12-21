from __future__ import annotations

import pytest

from tradegame_backend.fund_flow_probe import parse_sina_board_rows
from tradegame_backend.providers import ProviderError
from tradegame_backend.realtime import EastmoneyRealtimeProvider


def test_parse_sina_board_rows_normalizes_sector_flow():
    rows = [
        {
            "category": "new_dzxx",
            "name": "电子信息",
            "avg_changeratio": "0.0296074",
            "netamount": "21388398459.61",
            "ratioamount": "0.151802",
            "ts_symbol": "sz300229",
            "ts_name": "拓尔思",
        },
        {
            "category": "gn_x",
            "name": "概念X",
            "avg_changeratio": "-0.01",
            "netamount": "-1.5e8",
            "ratioamount": "-0.02",
            "ts_symbol": "",
            "ts_name": "",
        },
        {"category": "", "name": "缺代码"},
        {"category": "new_bad", "name": "缺净额", "netamount": "--"},
        "not-a-dict",
    ]
    parsed = parse_sina_board_rows(rows)
    assert len(parsed) == 2
    first = parsed[0]
    assert first["sector_code"] == "new_dzxx" and first["name"] == "电子信息"
    assert first["net_inflow"] == 21388398459.61
    assert first["net_inflow_ratio_pct"] == 15.1802
    assert first["pct_chg"] == 2.9607
    assert first["lead_symbol"] == "sz300229" and first["lead_name"] == "拓尔思"
    second = parsed[1]
    assert second["net_inflow"] == -1.5e8 and second["net_inflow_ratio_pct"] == -2.0
    assert second["pct_chg"] == -1.0 and second["lead_symbol"] is None
    assert parse_sina_board_rows(None) == []


def test_get_fund_flow_prefers_push2his_then_push2_fallback():
    provider = EastmoneyRealtimeProvider()
    payload = {
        "rc": 0,
        "data": {
            "code": "600519",
            "name": "贵州茅台",
            "klines": [
                "2026-12-18,-137194160.0,-98481.0,137292640.0,-148344848.0,11150688.0,"
                "-2.72,-0.00,2.72,-2.94,0.22,1516.44,2.02"
            ],
        },
    }
    calls: list[str] = []

    def fake(url: str):
        calls.append(url)
        return payload

    provider._get_json = fake  # type: ignore[method-assign]
    rows = provider.get_fund_flow("sh.600519", 30)
    assert len(rows) == 1 and rows[0]["date"] == "2026-12-18"
    assert rows[0]["main_net"] == -137194160.0 and rows[0]["pct_chg"] == 2.02
    assert calls[0].startswith("https://push2his.eastmoney.com/api/qt/stock/fflow/daykline/get?")
    assert "lmt=30" in calls[0] and "secid=1.600519" in calls[0]
    assert len(calls) == 1

    # If push2his is temporarily blocked, fall back to push2 (latest row only).
    calls.clear()

    def flaky(url: str):
        calls.append(url)
        if "push2his" in url:
            raise ConnectionError("模拟 push2his 限流")
        return payload

    provider._get_json = flaky  # type: ignore[method-assign]
    rows = provider.get_fund_flow("sz.300750", 30)
    assert len(rows) == 1 and len(calls) == 2
    assert calls[0].startswith("https://push2his.eastmoney.com/")
    assert calls[1].startswith("https://push2.eastmoney.com/")
    assert "secid=0.300750" in calls[1]

    # If both hosts fail, propagate the last provider error (service -> stale/demo).
    calls.clear()

    def failing(url: str):
        calls.append(url)
        raise ProviderError("模拟双主机失败")

    provider._get_json = failing  # type: ignore[method-assign]
    with pytest.raises(ProviderError):
        provider.get_fund_flow("sh.600519", 30)
    assert len(calls) == 2
