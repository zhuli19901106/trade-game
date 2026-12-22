from __future__ import annotations

import json
import math
from pathlib import Path

import pandas as pd

from tradegame_backend.config import Settings
from tradegame_backend.errors import NotFoundError, ServiceError
from tradegame_backend.fund_data import parse_fund_search_payload
from tradegame_backend.services import FundService


def test_parse_fund_search_payload_filters_and_fields():
    payload = {
        "ErrCode": 0,
        "Datas": [
            {
                "CODE": "009265",
                "NAME": "易方达消费精选股票A",
                "CATEGORYDESC": "基金",
                "FundBaseInfo": {
                    "FCODE": "009265",
                    "SHORTNAME": "易方达消费精选股票A",
                    "FTYPE": "股票型",
                    "JJGS": "易方达基金",
                    "JJJL": "萧楠",
                    "DWJZ": "0.7356",
                    "FSRQ": "2026-12-21",
                },
            },
            {
                "CODE": "510300",
                "NAME": "沪深300ETF华泰柏瑞",
                "CATEGORYDESC": "基金",
                "FundBaseInfo": {
                    "FCODE": "510300",
                    "SHORTNAME": "沪深300ETF华泰柏瑞",
                    "FTYPE": "指数型-股票",
                    "JJGS": "华泰柏瑞基金",
                    "JJJL": "柳军",
                    "DWJZ": "",
                },
            },
            {"CODE": "399997", "NAME": "中证白酒", "CATEGORYDESC": "指数", "FundBaseInfo": {}},
            {
                "CODE": "000961",
                "NAME": "天弘沪深300ETF联接A",
                "CATEGORYDESC": "基金",
                "FundBaseInfo": {
                    "FCODE": "000961",
                    "SHORTNAME": "天弘沪深300ETF联接A",
                    "FTYPE": "指数型-股票",
                    "JJGS": "天弘基金",
                    "JJJL": ["陈瑶"],
                },
            },
            {
                "CODE": "009265",
                "NAME": "重复条目",
                "CATEGORYDESC": "基金",
                "FundBaseInfo": {"FCODE": "009265", "SHORTNAME": "重复条目"},
            },
            {
                "CODE": "bad",
                "NAME": "非法代码",
                "CATEGORYDESC": "基金",
                "FundBaseInfo": {"FCODE": "12345", "SHORTNAME": "非法代码"},
            },
        ],
    }
    items = parse_fund_search_payload(payload, limit=10)
    assert [item["code"] for item in items] == ["009265", "510300", "000961"]
    first = items[0]
    assert first["name"] == "易方达消费精选股票A"
    assert first["type"] == "股票型" and first["company"] == "易方达基金"
    assert first["manager"] == "萧楠" and first["nav"] == 0.7356
    assert first["nav_date"] == "2026-12-21" and first["is_etf"] is False
    assert items[1]["is_etf"] is True and items[1]["nav"] is None
    assert items[2]["is_etf"] is False  # OTC feeder fund is allowed
    assert items[2]["manager"] == "陈瑶"
    assert len(parse_fund_search_payload(payload, limit=1)) == 1
    assert parse_fund_search_payload({"Datas": "bad"}) == []


class FakeFundProvider:
    def __init__(self) -> None:
        self.search_calls: list[str] = []
        self.fund_calls: list[str] = []
        self.basic_calls: list[str] = []
        self.fail_search = False
        self.fail_fund = False

    def search_funds(self, query: str, limit: int = 10) -> list[dict]:
        self.search_calls.append(query)
        if self.fail_search:
            raise RuntimeError("模拟搜索失败")
        data = [
            {
                "code": "009265",
                "name": "易方达消费精选股票A",
                "type": "股票型",
                "company": "易方达基金",
                "manager": "萧楠",
                "nav": 0.7356,
                "nav_date": "2026-12-21",
                "is_etf": False,
            },
            {
                "code": "110022",
                "name": "易方达消费行业股票A",
                "type": "股票型",
                "company": "易方达基金",
                "manager": "萧楠",
                "nav": 3.073,
                "nav_date": "2026-12-18",
                "is_etf": False,
            },
            {
                "code": "510300",
                "name": "沪深300ETF华泰柏瑞",
                "type": "指数型-股票",
                "company": "华泰柏瑞基金",
                "manager": "柳军",
                "nav": None,
                "nav_date": None,
                "is_etf": True,
            },
        ]
        needle = query.lower()
        matched = [item for item in data if needle in item["code"].lower() or needle in item["name"].lower()]
        return matched[:limit]

    def _dataset(self, code: str) -> dict:
        if code == "510300":
            name = "沪深300ETF华泰柏瑞"
        elif code == "023456":
            name = "汇添富增强回报债券C"
        else:
            name = f"测试基金{code}"
        days = pd.bdate_range(end="2026-12-18", periods=780)
        cumulative = {
            day.strftime("%Y-%m-%d"): round(math.exp(0.0002 * index), 6)
            for index, day in enumerate(days)
        }
        return {
            "code": code,
            "name": name,
            "unit_nav": {day: value * 0.8 for day, value in cumulative.items()},
            "cumulative_nav": cumulative,
            "aum": 50.0,
            "aum_date": "2026-09-30",
            "managers": ["胡奕", "王星星"] if code == "023456" else ["经理甲"],
            "fees": {"management_fee": 0.006 if code == "023456" else 0.012, "custody_fee": 0.001},
            "latest_rows": 1,
        }

    def fetch_fund(self, code: str) -> dict:
        self.fund_calls.append(code)
        if self.fail_fund or code == "999999":
            raise RuntimeError("模拟基金获取失败")
        return self._dataset(code)

    def fetch_basic_meta(self, code: str) -> dict:
        self.basic_calls.append(code)
        if code == "510300":
            return {
                "short_name": "沪深300ETF华泰柏瑞",
                "fund_type": "指数型-股票",
                "company": "华泰柏瑞基金",
                "benchmark": "沪深300指数",
                "management_fee": 0.0015,
            }
        if code == "023456":
            return {
                "short_name": "汇添富增强回报债券C",
                "fund_type": "债券型-混合二级",
                "company": "汇添富基金",
                "benchmark": "中债综合全价指数收益率",
                "management_fee": 0.006,
            }
        return {
            "short_name": f"测试基金{code}",
            "fund_type": "股票型",
            "company": "测试基金公司",
            "benchmark": "沪深300指数",
            "management_fee": 0.012,
        }


def _settings(tmp_path, force_demo: bool = False) -> Settings:
    return Settings(data_dir=tmp_path / "data", docs_dir=tmp_path / "docs", force_demo=force_demo)


def test_fund_service_search_local_remote_merge_and_fallback(tmp_path):
    provider = FakeFundProvider()
    service = FundService(_settings(tmp_path), None, provider)
    result = service.search_funds("易方达消费", 8)
    assert result["remote_available"] is True
    assert result["source"] == "eastmoney_fund" and result["is_demo"] is False
    codes = [item["code"] for item in result["items"]]
    assert codes == ["110022", "009265"]
    local = result["items"][0]
    assert local["is_catalog"] is True and local["is_custom"] is False and local["source"] == "catalog"
    remote = result["items"][1]
    assert remote["is_catalog"] is False and remote["source"] == "eastmoney"
    assert remote["symbol"] == "fund.009265" and remote["type"] == "股票型"
    assert provider.search_calls == ["易方达消费"]
    # Cached repeat does not call the provider again.
    again = service.search_funds("易方达消费", 8)
    assert [item["code"] for item in again["items"]] == ["110022", "009265"]
    assert provider.search_calls == ["易方达消费"]

    etf = service.search_funds("510300", 8)
    assert etf["items"] and etf["items"][0]["is_etf"] is True

    provider.fail_search = True
    failed = service.search_funds("汇添富", 8)
    assert failed["remote_available"] is False
    assert failed["source"] == "catalog" and failed["is_demo"] is False
    assert "远程基金搜索暂不可用" in failed["note"]
    assert failed["items"] == []
    assert service.search_funds("   ")["items"] == []


def test_fund_service_force_demo_search_and_add_guard(tmp_path):
    provider = FakeFundProvider()
    service = FundService(_settings(tmp_path, force_demo=True), None, provider)
    result = service.search_funds("易方达", 8)
    assert result["is_demo"] is True and result["remote_available"] is False
    assert "110022" in [item["code"] for item in result["items"]]
    assert all(item["is_demo"] is False for item in result["items"])
    assert provider.search_calls == []
    assert "演示模式" in result["note"]

    existing = service.add_my_fund("110022")
    assert existing["added"] is False and existing["is_demo"] is True
    try:
        service.add_my_fund("009265")
        raise AssertionError("force_demo 不应允许添加非样本基金")
    except ServiceError as exc:
        assert "演示模式" in str(exc)
    assert provider.fund_calls == []


def test_my_funds_add_persist_remove_and_validation(tmp_path):
    provider = FakeFundProvider()
    settings = _settings(tmp_path)
    service = FundService(settings, None, provider)

    added = service.add_my_fund("023456")
    assert added["added"] is True and added["category"] == "债券"
    assert added["name"] == "汇添富增强回报债券C"
    path = settings.data_dir / "funds" / "my_funds.json"
    assert path.exists()
    stored = json.loads(path.read_text(encoding="utf-8"))
    assert stored["version"] == 1 and stored["funds"][0]["code"] == "023456"

    # A new service instance reads the persisted custom fund and merges it into overview.
    service2 = FundService(settings, None, FakeFundProvider())
    assert service2.my_fund_codes() == ["023456"]
    overview = service2.overview()
    assert overview["summary"]["count"] == 11
    assert overview["my_fund_codes"] == ["023456"]
    custom = next(fund for fund in overview["funds"] if fund["code"] == "023456")
    assert custom["is_custom"] is True and custom["category"] == "债券"
    assert custom["fee_rate"] == 0.006 and custom["managers"] == ["胡奕", "王星星"]
    assert custom["is_demo"] is False and custom["metrics"]["return_1y"] is not None
    assert "「我的基金」1 只已计入本页样本" in overview["disclaimer"]
    assert service2.find_raw_fund("023456")["_is_custom"] is True
    assert service2.find_raw_fund("fund.023456")["code"] == "023456"
    # Disallowed categories still appear in categories; demo search includes custom metadata locally.
    local_search = service2.search_funds("汇添富增强", 8)
    assert any(item["code"] == "023456" and item["is_custom"] for item in local_search["items"])
    assert any(item["code"] == "023456" and item["category"] == "债券" for item in overview["funds"])

    duplicate = service2.add_my_fund("023456")
    assert duplicate["added"] is False and "已在「我的基金」中" in duplicate["note"]
    sample = service2.add_my_fund("110022")
    assert sample["added"] is False and "本地样本" in sample["note"]

    try:
        service2.add_my_fund("510300")
        raise AssertionError("ETF 应被拒绝")
    except ServiceError as exc:
        assert "场内 ETF" in str(exc)
    for bad_code in ("12345", "abcdef", ""):
        try:
            service2.add_my_fund(bad_code)
            raise AssertionError("非法代码应被拒绝")
        except ServiceError as exc:
            assert "6 位数字" in str(exc)
    provider.fail_fund = True
    try:
        service2.add_my_fund("999999")
        raise AssertionError("未知基金应被拒绝")
    except ServiceError as exc:
        assert "未找到场外基金" in str(exc)

    removed = service2.remove_my_fund("023456")
    assert removed == {"removed": True, "code": "023456"}
    assert service2.my_fund_codes() == []
    after = service2.overview()
    assert after["summary"]["count"] == 10 and after["my_fund_codes"] == []
    try:
        service2.remove_my_fund("110022")
        raise AssertionError("样本基金不能移除")
    except NotFoundError as exc:
        assert "样本基金" in str(exc)
    try:
        service2.remove_my_fund("999999")
        raise AssertionError("不存在应 404")
    except NotFoundError:
        pass

    # Corrupt file and 30-fund limit are tolerated / enforced.
    path.write_text("{broken json", encoding="utf-8")
    fresh = FundService(settings, None, FakeFundProvider())
    assert fresh.my_fund_codes() == []
    entries = [
        {
            "code": f"{index:06d}",
            "name": f"测试基金{index}",
            "category": "主动权益",
            "company": "测试",
            "fund_type": "股票型",
            "benchmark": "",
            "fee_rate": 0.012,
            "risk": "中高风险",
            "managers": [],
        }
        for index in range(1, 31)
    ]
    fresh._write_my_entries(entries)
    try:
        fresh.add_my_fund("023456")
        raise AssertionError("超过 30 只应拒绝")
    except ServiceError as exc:
        assert "最多保存 30 只" in str(exc)
