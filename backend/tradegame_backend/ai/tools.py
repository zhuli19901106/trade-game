"""Read-only tool registry exposing Trade Game services to the AI assistant / MCP.

Every tool returns a structured envelope::

    {"ok": true, "tool": name, "data": ..., "meta": {
        "source": ..., "source_label": ..., "is_demo": bool,
        "stale": bool, "as_of": ..., "note": ...
    }}

Tools never mutate local data (no watchlist edits, no alert/review/journal/skill
writes, no backup/import). Write operations stay in their UI pages.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from ..errors import ServiceError
from ..providers import iso_now

Handler = Callable[[Any, dict[str, Any]], tuple[Any, dict[str, Any]]]

_GLOSSARY_CACHE: dict[str, Any] | None = None


def _glossary_payload() -> dict[str, Any]:
    global _GLOSSARY_CACHE
    if _GLOSSARY_CACHE is None:
        path = Path(__file__).resolve().parent / "glossary_index.json"
        try:
            _GLOSSARY_CACHE = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001
            _GLOSSARY_CACHE = {"entries": [], "categories": [], "count": 0}
    return _GLOSSARY_CACHE


def _meta(
    *,
    source: str = "local",
    source_label: str = "本机数据",
    is_demo: bool = False,
    stale: bool = False,
    as_of: Any = None,
    note: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    meta: dict[str, Any] = {
        "source": source,
        "source_label": source_label,
        "is_demo": bool(is_demo),
        "stale": bool(stale),
        "as_of": as_of if isinstance(as_of, str) else None,
    }
    if note:
        meta["note"] = note
    for key, value in extra.items():
        if value is not None:
            meta[key] = value
    return meta


def _meta_from(
    payload: Any,
    *,
    default_source: str = "local",
    default_label: str = "本机数据",
    note: str | None = None,
    **extra: Any,
) -> dict[str, Any]:
    source = default_source
    label = default_label
    is_demo = False
    stale = False
    as_of = None
    if isinstance(payload, dict):
        source = str(payload.get("source") or default_source)
        label = str(payload.get("source_label") or default_label)
        is_demo = bool(payload.get("is_demo"))
        stale = bool(payload.get("stale"))
        as_of = (
            payload.get("as_of")
            or payload.get("data_as_of")
            or payload.get("updated_at")
            or payload.get("generated_at")
            or payload.get("trade_date")
            or payload.get("data_time")
            or payload.get("latest_updated")
        )
        if payload.get("mixed") and (payload.get("demo_count") or 0) > 0:
            is_demo = True
        if (payload.get("stale_count") or 0) > 0:
            stale = True
        for key in ("mixed", "real_count", "demo_count", "stale_count", "trade_date", "data_time"):
            if payload.get(key) is not None:
                extra[key] = payload.get(key)
    return _meta(
        source=source,
        source_label=label,
        is_demo=is_demo,
        stale=stale,
        as_of=as_of if isinstance(as_of, str) else None,
        note=note,
        **extra,
    )


def trim_payload(
    value: Any,
    *,
    max_depth: int = 7,
    max_list: int = 30,
    max_str: int = 3000,
) -> Any:
    """Shrink service payloads so one tool call cannot overflow context."""
    if value is None or isinstance(value, (bool, int, float)):
        return value
    if isinstance(value, str):
        if len(value) <= max_str:
            return value
        return value[:max_str] + f"…（截断，共 {len(value)} 字）"
    if max_depth <= 0:
        return "…"
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for index, (key, item) in enumerate(value.items()):
            if index >= 80:
                result["_more_keys"] = len(value) - 80
                break
            result[str(key)] = trim_payload(
                item, max_depth=max_depth - 1, max_list=max_list, max_str=max_str
            )
        return result
    if isinstance(value, (list, tuple, set)):
        items = list(value)
        trimmed = [
            trim_payload(item, max_depth=max_depth - 1, max_list=max_list, max_str=max_str)
            for item in items[:max_list]
        ]
        if len(items) > max_list:
            trimmed.append(f"…（其余 {len(items) - max_list} 条已省略）")
        return trimmed
    return str(value)


def _short(payload: Any, *, max_list: int = 15, max_str: int = 1800) -> Any:
    return trim_payload(payload, max_list=max_list, max_str=max_str, max_depth=6)


@dataclass(frozen=True)
class ToolSpec:
    name: str
    description: str
    domain: str
    parameters: dict[str, Any]
    handler: Handler
    risk: str = "read"

    def openai_spec(self) -> dict[str, Any]:
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": self.parameters,
            },
        }

    def mcp_spec(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "description": self.description,
            "inputSchema": self.parameters,
        }


def _schema(properties: dict[str, Any] | None = None, required: list[str] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {"type": "object", "properties": properties or {}}
    if required:
        schema["required"] = required
    return schema


def _str_prop(description: str, *, enum: list[str] | None = None, default: str | None = None) -> dict[str, Any]:
    prop: dict[str, Any] = {"type": "string", "description": description}
    if enum:
        prop["enum"] = enum
    if default is not None:
        prop["default"] = default
    return prop


def _int_prop(description: str, *, minimum: int, maximum: int, default: int | None = None) -> dict[str, Any]:
    prop: dict[str, Any] = {
        "type": "integer",
        "description": description,
        "minimum": minimum,
        "maximum": maximum,
    }
    if default is not None:
        prop["default"] = default
    return prop


def _num_prop(description: str, *, minimum: float, maximum: float, default: float) -> dict[str, Any]:
    return {
        "type": "number",
        "description": description,
        "minimum": minimum,
        "maximum": maximum,
        "default": default,
    }


def _int_arg(args: dict[str, Any], key: str, default: int, minimum: int, maximum: int) -> int:
    value = args.get(key, default)
    if value is None or value == "":
        value = default
    if isinstance(value, bool):
        raise ServiceError(f"参数 {key} 需为整数")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ServiceError(f"参数 {key} 需为整数")
    return max(minimum, min(number, maximum))


def _str_arg(args: dict[str, Any], key: str, default: str = "") -> str:
    value = args.get(key)
    if value is None:
        return default
    return str(value).strip()


def _num_arg(args: dict[str, Any], key: str, default: float, minimum: float, maximum: float) -> float:
    value = args.get(key, default)
    if value is None or value == "":
        return default
    if isinstance(value, bool):
        raise ServiceError(f"参数 {key} 需为数字")
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ServiceError(f"参数 {key} 需为数字")
    return max(minimum, min(number, maximum))


class ToolRegistry:
    def __init__(self, services) -> None:
        self.services = services
        self._tools: dict[str, ToolSpec] = {}
        self._register_all()

    # -- registry plumbing -------------------------------------------------
    def register(
        self,
        name: str,
        description: str,
        domain: str,
        parameters: dict[str, Any],
        handler: Handler,
        *,
        risk: str = "read",
    ) -> None:
        self._tools[name] = ToolSpec(name, description, domain, parameters, handler, risk)

    def get(self, name: str) -> ToolSpec | None:
        return self._tools.get(name)

    def names(self) -> list[str]:
        return list(self._tools)

    def openai_tools(self) -> list[dict[str, Any]]:
        return [tool.openai_spec() for tool in self._tools.values()]

    def mcp_tools(self) -> list[dict[str, Any]]:
        return [tool.mcp_spec() for tool in self._tools.values()]

    def public_list(self) -> list[dict[str, Any]]:
        return [
            {
                "name": tool.name,
                "description": tool.description,
                "domain": tool.domain,
                "risk": tool.risk,
                "read_only": True,
                "parameters": tool.parameters,
            }
            for tool in self._tools.values()
        ]

    def call(self, name: str, arguments: Any = None) -> dict[str, Any]:
        tool = self._tools.get(name)
        if tool is None:
            return {
                "ok": False,
                "tool": name,
                "error": "unknown_tool",
                "message": f"未知工具：{name}",
                "meta": _meta(note="工具不存在"),
            }
        args = arguments if isinstance(arguments, dict) else {}
        try:
            data, meta = tool.handler(self.services, args)
            result = {
                "ok": True,
                "tool": name,
                "data": trim_payload(data),
                "meta": meta,
                "retrieved_at": iso_now(),
            }
            text = json.dumps(result, ensure_ascii=False, default=str)
            if len(text) > 18000:
                result["data"] = {
                    "_truncated": True,
                    "preview": json.dumps(result["data"], ensure_ascii=False, default=str)[:13000],
                }
            return result
        except Exception as exc:  # noqa: BLE001 - tool failures become model-readable results
            return {
                "ok": False,
                "tool": name,
                "error": type(exc).__name__,
                "message": str(getattr(exc, "message", None) or exc)[:500],
                "meta": _meta(note="工具调用失败，请根据错误修正参数或如实告知用户"),
                "retrieved_at": iso_now(),
            }

    # -- handlers ----------------------------------------------------------
    def _register_all(self) -> None:
        # system / knowledge
        self.register(
            "system_status",
            "读取应用版本、运行模式、数据源健康状态、交易日历、缓存/自选计数与只读声明。用于回答系统状态、数据参源或演示模式问题。",
            "system",
            _schema(),
            self._system_status,
        )
        self.register(
            "system_diagnostics",
            "读取脱敏诊断摘要（数据源状态、本机数据计数、最近运行事件、性能采样）。不包含用户笔记/复盘/日志正文，也不包含 API Key。",
            "system",
            _schema({"limit": _int_prop("最近事件条数（1–20）", minimum=1, maximum=20, default=10)}),
            self._system_diagnostics,
        )
        self.register(
            "glossary_search",
            "检索 Trade Game 概念词典（72 条、8 大类，与界面同源），返回术语、定义、公式、来源与局限。用于解释指标/概念口径。",
            "knowledge",
            _schema(
                {
                    "query": _str_prop("关键词（术语/正文/公式），为空时返回分类与部分条目"),
                    "category": _str_prop("可选分类过滤"),
                    "limit": _int_prop("返回条数（1–8）", minimum=1, maximum=8, default=4),
                }
            ),
            self._glossary_search,
        )
        self.register(
            "docs_list",
            "列出学习中心 22 章教程（slug、标题、分类、摘要、阅读时长、是否经典专著）。",
            "knowledge",
            _schema(),
            self._docs_list,
        )
        self.register(
            "docs_get",
            "读取指定教程章节正文（按 slug），用于引用课程解释与学习路径。",
            "knowledge",
            _schema({"slug": _str_prop("教程 slug，例如 03-funds-and-etf 或 00-start-here")}, ["slug"]),
            self._docs_get,
        )
        self.register(
            "learning_progress",
            "读取本机学习进度（已读章节/概念、第一周任务、自测自评计数）。进度仅自我跟踪，不代表掌握。",
            "knowledge",
            _schema(),
            self._learning_progress,
        )
        self.register(
            "skill_list",
            "列出当前技能库（内置与自定义技能的 name/description/启用状态）。",
            "skills",
            _schema(),
            self._skill_list,
        )
        self.register(
            "skill_read",
            "按技能名读取 SKILL.md 正文（渐进披露：仅当问题匹配技能描述时调用）。",
            "skills",
            _schema({"name": _str_prop("技能名称")}, ["name"]),
            self._skill_read,
        )

        # instruments
        self.register(
            "search_instruments",
            "按代码、中文名称或拼音首字母搜索标的（A 股/指数/ETF/LOF/港股主板），返回 symbol/code/name/type/asset_class/pinyin/currency。",
            "market",
            _schema(
                {
                    "query": _str_prop("代码/名称/拼音，例如 600519、茅台、gzmt"),
                    "limit": _int_prop("返回条数（1–20）", minimum=1, maximum=20, default=8),
                },
                ["query"],
            ),
            self._search_instruments,
        )
        self.register(
            "instrument_detail",
            "读取标的身份信息与最新行情快照（价格、涨跌、成交额、估值等字段以工具返回为准）。",
            "market",
            _schema({"symbol": _str_prop("标的代码，如 sh.600519 / sh.510300 / hk.00700")}, ["symbol"]),
            self._instrument_detail,
        )
        self.register(
            "instrument_kline",
            "读取标的日/周/月 K 线与区间统计（默认 1 年、前复权；返回最近 30 根 K 线摘要与区间统计）。",
            "market",
            _schema(
                {
                    "symbol": _str_prop("标的代码（如 sh.600519）"),
                    "range": _str_prop(
                        "区间", enum=["1m", "3m", "6m", "1y", "3y", "5y", "all"], default="1y"
                    ),
                    "adjust": _str_prop("复权方式", enum=["qfq", "hfq", "none"], default="qfq"),
                    "period": _str_prop(
                        "周期", enum=["daily", "weekly", "monthly"], default="daily"
                    ),
                },
                ["symbol"],
            ),
            self._instrument_kline,
        )
        self.register(
            "instrument_disclosures",
            "读取标的公告（事实）、关键词匹配快讯（线索）与研报（机构观点/预测），含规则自动标注的重要标记。",
            "market",
            _schema(
                {
                    "symbol": _str_prop("A 股代码（如 sh.600519）；非 A 股/基金请说明不支持"),
                    "limit": _int_prop("每栏条数（1–15）", minimum=1, maximum=15, default=8),
                },
                ["symbol"],
            ),
            self._instrument_disclosures,
        )
        self.register(
            "instrument_fundflow",
            "读取沪深 A 股个股资金流（超大/大/中/小单、1/3/5/10 日窗口，估算口径）。",
            "market",
            _schema(
                {
                    "symbol": _str_prop("沪深 A 股代码（如 sh.600519）"),
                    "days": _int_prop("最近交易日数（5–60）", minimum=5, maximum=60, default=30),
                },
                ["symbol"],
            ),
            self._instrument_fundflow,
        )
        self.register(
            "instrument_fundamentals",
            "读取沪深 A 股 F10 基本面摘要（公司概况、估值快照、最近报告期累计财务指标与公告日）。",
            "market",
            _schema({"symbol": _str_prop("沪深 A 股代码（如 sh.600519）")}, ["symbol"]),
            self._instrument_fundamentals,
        )
        self.register(
            "instrument_etf",
            "读取沪深场内 ETF 资料（折溢价/IOPV、跟踪误差、费率、季报前十大持仓与未计算原因）。",
            "market",
            _schema({"symbol": _str_prop("沪深 ETF 代码（如 sh.510300 / sh.518880）")}, ["symbol"]),
            self._instrument_etf,
        )

        # market overview
        self.register(
            "market_status",
            "读取当前市场状态（交易中/休市/集合竞价）、交易日、交易日历覆盖与数据时间。",
            "market",
            _schema(),
            self._market_status,
        )
        self.register(
            "market_indices",
            "读取指数条（上证/深证/创业板/沪深300/中证500/科创50 等）的最新点位、涨跌与成交额。",
            "market",
            _schema(),
            self._market_indices,
        )
        self.register(
            "market_overview",
            "读取实验室/全景使用的市场概览（主要指数区间统计与来源）。",
            "market",
            _schema(),
            self._market_overview,
        )
        self.register(
            "market_breadth",
            "读取市场广度与温度（涨跌家数、涨跌停、连板/炸板、成交额与温度口径）。",
            "market",
            _schema(),
            self._market_breadth,
        )
        self.register(
            "market_sectors",
            "读取板块排行（行业/概念/地区等），含涨幅、成交额、领涨股与来源标注。",
            "market",
            _schema(
                {
                    "kind": _str_prop("板块类型", enum=["industry", "concept", "region"], default="industry"),
                    "limit": _int_prop("返回条数（1–20）", minimum=1, maximum=20, default=10),
                }
            ),
            self._market_sectors,
        )
        self.register(
            "sector_detail",
            "读取板块详情：领涨股、成分股统计（部分统计会标明选择偏差）、估值与涨跌分布。",
            "market",
            _schema({"code": _str_prop("板块代码（如 BK0475 / new_xxx / gn_xxx）")}, ["code"]),
            self._sector_detail,
        )
        self.register(
            "sector_fundamentals",
            "读取板块前 N 只成分股的财务摘要对比（按需计算，可能较慢；展示报告期/公告日与中位数）。",
            "market",
            _schema(
                {
                    "code": _str_prop("板块代码"),
                    "limit": _int_prop("成分股数量（1–10）", minimum=1, maximum=10, default=5),
                },
                ["code"],
            ),
            self._sector_fundamentals,
        )
        self.register(
            "market_movers",
            "读取异动/活跃榜（涨速、成交额等 metric 以返回为准），异动只是事实提示不是买卖信号。",
            "market",
            _schema(
                {
                    "metric": _str_prop("榜单指标（如 speed/amount/turnover）", default="speed"),
                    "limit": _int_prop("返回条数（1–20）", minimum=1, maximum=20, default=10),
                }
            ),
            self._market_movers,
        )
        self.register(
            "market_moneyflow",
            "读取资金流排行（今日/3日/5日窗口，估算口径；可能为缓存或演示数据需标注）。",
            "market",
            _schema(
                {
                    "period": _str_prop("周期", enum=["today", "3d", "5d"], default="today"),
                    "limit": _int_prop("返回条数（1–20）", minimum=1, maximum=20, default=10),
                }
            ),
            self._market_moneyflow,
        )
        self.register(
            "market_news",
            "读取 7×24 快讯（新浪财经，最多 30 条；只是线索）。",
            "market",
            _schema({"limit": _int_prop("返回条数（1–30）", minimum=1, maximum=30, default=12)}),
            self._market_news,
        )
        self.register(
            "market_announcements",
            "读取公告列表（东财，仅 A 股）；省略 symbols 时读取当前自选。",
            "market",
            _schema(
                {
                    "symbols": _str_prop("逗号分隔标的代码，如 sh.600519,sz.300750；省略=全部自选"),
                    "limit": _int_prop("返回条数（1–20）", minimum=1, maximum=20, default=10),
                }
            ),
            self._market_announcements,
        )

        # watchlist / funds
        self.register(
            "watchlist",
            "读取本机自选观察池（列表、分组、标签、备注与最新行情字段）。",
            "daily",
            _schema(),
            self._watchlist,
        )
        self.register(
            "funds_overview",
            "读取基金页总览（样本+我的基金）：真实/混合/演示/缓存状态、阶段收益、风险指标、费率、规模、经理、教学星级。",
            "funds",
            _schema(),
            self._funds_overview,
        )
        self.register(
            "funds_search",
            "搜索场外基金（代码/中文名/拼音；远程失败仅本地，ETF 会标记 is_etf 且不能加入我的基金）。",
            "funds",
            _schema(
                {
                    "query": _str_prop("代码/名称/拼音"),
                    "limit": _int_prop("返回条数（1–15）", minimum=1, maximum=15, default=8),
                },
                ["query"],
            ),
            self._funds_search,
        )
        self.register(
            "fund_research",
            "读取单只基金深度研究（风险统计、教学星级非晨星官方、简化风格箱代理、经理/规模历史、同类对比与数据局限）。",
            "funds",
            _schema({"code": _str_prop("6 位场外基金代码，如 110022 或 fund.110022")}, ["code"]),
            self._fund_research,
        )
        self.register(
            "funds_compare",
            "并排对比 2–4 只不同基金（只在当前样本+我的基金中，返回精简研究项与 caveats）。",
            "funds",
            _schema(
                {
                    "codes": {
                        "type": "array",
                        "description": "2–4 个不同的 6 位基金代码",
                        "items": {"type": "string"},
                        "minItems": 2,
                        "maxItems": 4,
                    }
                },
                ["codes"],
            ),
            self._funds_compare,
        )

        # lab / experiments
        self.register(
            "lab_factors",
            "读取因子检验目录与方法论（10 个因子、参数、数据口径与局限）。",
            "lab",
            _schema(),
            self._lab_factors,
        )
        self.register(
            "lab_strategies",
            "读取策略回测目录（因子高分组、ETF 动量、再平衡、DCA、网格等策略定义与参数）。",
            "lab",
            _schema(),
            self._lab_strategies,
        )
        self.register(
            "lab_events",
            "读取事件研究目录（事件类型、窗口定义与 caveats）。",
            "lab",
            _schema(),
            self._lab_events,
        )
        self.register(
            "lab_experiments",
            "列出本机已保存的实验档案（可按 kind 过滤：factor/attribution/strategy/event）。",
            "lab",
            _schema(
                {
                    "kind": _str_prop("可选类型", enum=["factor", "attribution", "strategy", "event"]),
                    "limit": _int_prop("返回条数（1–30）", minimum=1, maximum=30, default=20),
                }
            ),
            self._lab_experiments,
        )
        self.register(
            "experiment_detail",
            "读取单个实验档案详情（参数、结果、样本外验证、警告与局限）。",
            "lab",
            _schema({"exp_id": _str_prop("实验档案 ID（exp-...）")}, ["exp_id"]),
            self._experiment_detail,
        )
        self.register(
            "lab_compare",
            "运行只读的多标的收益风险对比（1–6 个标的，默认 1 年，不能含港股）。",
            "lab",
            _schema(
                {
                    "symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 6,
                    },
                    "range": _str_prop("区间", enum=["1m", "3m", "6m", "1y", "3y", "5y"], default="1y"),
                    "risk_free_rate": _num_prop("无风险利率（0–0.2）", minimum=0.0, maximum=0.2, default=0.02),
                },
                ["symbols"],
            ),
            self._lab_compare,
        )
        self.register(
            "lab_attribution",
            "运行只读的 CAPM 收益归因（β、α、t、R²、跟踪误差、信息比率、回撤、分年度等；默认基准沪深300）。",
            "lab",
            _schema(
                {
                    "symbols": {
                        "type": "array",
                        "items": {"type": "string"},
                        "minItems": 1,
                        "maxItems": 6,
                    },
                    "benchmark": _str_prop("基准代码（默认 sh.000300）", default="sh.000300"),
                    "range": _str_prop("区间", enum=["1m", "3m", "6m", "1y", "3y", "5y"], default="3y"),
                    "risk_free_rate": _num_prop("无风险利率（0–0.2）", minimum=0.0, maximum=0.2, default=0.02),
                },
                ["symbols"],
            ),
            self._lab_attribution,
        )
        self.register(
            "lab_backtest",
            "运行只读的双均线教学回测（含错误示范对照；结果仅历史演示，不是策略推荐）。",
            "lab",
            _schema(
                {
                    "symbol": _str_prop("A 股/ETF 代码（港股不支持回测）"),
                    "range": _str_prop("区间", enum=["1y", "3y", "5y", "all"], default="3y"),
                    "fast_window": _int_prop("快线窗口（2–120）", minimum=2, maximum=120, default=20),
                    "slow_window": _int_prop("慢线窗口（3–250）", minimum=3, maximum=250, default=60),
                },
                ["symbol"],
            ),
            self._lab_backtest,
        )

        # daily loop
        self.register(
            "daily_review_draft",
            "读取每日复盘草稿（固定章节、每节来源/状态/演示标记；默认最近交易日，日期不可回溯历史）。",
            "daily",
            _schema({"date": _str_prop("YYYY-MM-DD，可省略")}),
            self._daily_review_draft,
        )
        self.register(
            "daily_review_list",
            "列出本机已保存的历史复盘日期与摘要。",
            "daily",
            _schema({"limit": _int_prop("返回条数（1–30）", minimum=1, maximum=30, default=10)}),
            self._daily_review_list,
        )
        self.register(
            "daily_review_get",
            "读取指定日期的已保存复盘全文（JSON/Markdown 摘要）。",
            "daily",
            _schema({"date": _str_prop("YYYY-MM-DD")}, ["date"]),
            self._daily_review_get,
        )
        self.register(
            "alerts_overview",
            "读取预警规则、桌面通知设置、未读数与今日触发统计（规则触发只表示条件满足，值得研究）。",
            "daily",
            _schema(),
            self._alerts_overview,
        )
        self.register(
            "alerts_log",
            "读取最近预警触发日志（可按规则 ID 过滤）。",
            "daily",
            _schema(
                {
                    "rule_id": _str_prop("可选规则 ID"),
                    "limit": _int_prop("返回条数（1–50）", minimum=1, maximum=50, default=20),
                }
            ),
            self._alerts_log,
        )
        self.register(
            "screener_fields",
            "读取条件选股的可用字段、操作符、单位与口径说明。",
            "daily",
            _schema(),
            self._screener_fields,
        )
        self.register(
            "screener_pool",
            "读取条件选股的手动关注池。",
            "daily",
            _schema(),
            self._screener_pool,
        )
        self.register(
            "screener_presets",
            "读取已保存的选股方案（只读，不会修改）。",
            "daily",
            _schema(),
            self._screener_presets,
        )
        self.register(
            "screener_run",
            "在候选池内运行条件选股（只读计算，不保存）。payload 需含 pool/conditions/sort/limit，字段与操作符先用 screener_fields 确认。",
            "daily",
            _schema(
                {
                    "payload": {
                        "type": "object",
                        "description": "Condition payload: {pool:{type:'watchlist'|'watchlist_group'|'custom',group?},conditions:[{field,op,value,value2?}],sort:{field,order},limit}",
                    }
                },
                ["payload"],
            ),
            self._screener_run,
        )
        self.register(
            "journal_entries",
            "读取本机决策/研究日志条目与 5 类规则型可复盘提示（不是评分/排名）。",
            "daily",
            _schema(
                {
                    "kind": _str_prop("可选类型", enum=["note", "trade_review", "decision"]),
                    "limit": _int_prop("返回条数（1–50）", minimum=1, maximum=50, default=20),
                }
            ),
            self._journal_entries,
        )

    # -- system / knowledge handlers --------------------------------------
    def _system_status(self, services, args):
        data = services.system_status()
        return data, _meta_from(data, default_source="local", default_label="本机系统")

    def _system_diagnostics(self, services, args):
        limit = _int_arg(args, "limit", 10, 1, 20)
        bundle = services.diagnostics_bundle(limit)
        return bundle, _meta(
            source="local",
            source_label="本机诊断",
            as_of=str(bundle.get("generated_at") or ""),
            note="脱敏诊断摘要；不含用户笔记/复盘/日志正文或 API Key。",
        )

    def _glossary_search(self, services, args):
        query = _str_arg(args, "query").lower()
        category = _str_arg(args, "category")
        limit = _int_arg(args, "limit", 4, 1, 8)
        payload = _glossary_payload()
        entries = payload.get("entries") or []
        if category:
            entries = [item for item in entries if item.get("category") == category]
        if query:
            tokens = [token for token in re.split(r"\s+", query) if token]

            def score(entry: dict[str, Any]) -> int:
                haystack = " ".join(
                    str(entry.get(key) or "")
                    for key in ("id", "term", "category", "short", "detail", "formula", "source")
                ).lower()
                value = 0
                if query in str(entry.get("term") or "").lower():
                    value += 20
                if query in str(entry.get("id") or "").lower():
                    value += 20
                if all(token in haystack for token in tokens):
                    value += 10 + sum(haystack.count(token) for token in tokens)
                return value

            ranked = sorted(entries, key=score, reverse=True)
            matched = [item for item in ranked if score(item) > 0][:limit]
            if not matched:
                data = {
                    "query": query,
                    "matches": [],
                    "note": f"词典中未找到匹配「{query}」的词条；可尝试更短的术语。",
                    "total_entries": payload.get("count", len(payload.get("entries") or [])),
                }
            else:
                data = {
                    "query": query,
                    "matches": [
                        {
                            "id": item.get("id"),
                            "term": item.get("term"),
                            "category": item.get("category"),
                            "short": item.get("short"),
                            "detail": item.get("detail"),
                            "formula": item.get("formula"),
                            "source": item.get("source"),
                            "caveats": item.get("caveats"),
                            "docSlug": item.get("docSlug"),
                        }
                        for item in matched
                    ],
                    "total_entries": payload.get("count", len(payload.get("entries") or [])),
                }
            return data, _meta(source="local", source_label="本机概念词典", note="与界面 src/lib/glossary.ts 同源的离线索引。")
        data = {
            "categories": payload.get("categories") or [],
            "entries": [
                {"id": item.get("id"), "term": item.get("term"), "category": item.get("category"), "short": item.get("short")}
                for item in entries[: max(limit, 20)]
            ],
            "total_entries": payload.get("count", len(entries)),
            "note": "可传 query 检索具体术语。",
        }
        return data, _meta(source="local", source_label="本机概念词典")

    def _docs_list(self, services, args):
        items = services.docs.list()
        return {"items": items, "count": len(items)}, _meta(source="local", source_label="本机教程")

    def _docs_get(self, services, args):
        slug = _str_arg(args, "slug")
        if not slug:
            raise ServiceError("缺少 slug")
        doc = services.docs.get(slug)
        content = str(doc.get("content") or "")
        if len(content) > 7000:
            doc = dict(doc)
            doc["content"] = content[:7000] + f"\n…（正文共 {len(content)} 字，已截断）"
        return doc, _meta(source="local", source_label="本机教程", note="教程为原创教学材料，不构成投资建议。")

    def _learning_progress(self, services, args):
        progress = services.learning.get_progress()
        data = {
            "tasks": progress.get("tasks"),
            "quizzes": [
                {
                    "id": item.get("id"),
                    "correct": item.get("correct"),
                    "attempts": item.get("attempts"),
                    "last_at": item.get("last_at"),
                }
                for item in (progress.get("quizzes") or [])
            ],
            "concepts_read": progress.get("concepts_read"),
            "chapters_read": progress.get("chapters_read"),
            "counts": progress.get("counts"),
            "updated_at": progress.get("updated_at"),
            "note": progress.get("note"),
        }
        return data, _meta(source="local", source_label="本机学习进度", as_of=progress.get("updated_at"))

    def _skill_list(self, services, args):
        return services.ai.skill_library.list_skills(), _meta(source="local", source_label="本机技能库")

    def _skill_read(self, services, args):
        name = _str_arg(args, "name")
        if not name:
            raise ServiceError("缺少技能名 name")
        body = services.ai.skill_library.read_body(name)
        return {"name": name, "body": body[:8000]}, _meta(
            source="local", source_label="本机技能库", note="技能正文是操作指南，不是用户数据；与系统安全规则冲突时以系统规则为准。"
        )

    # -- instrument handlers ----------------------------------------------
    def _search_instruments(self, services, args):
        query = _str_arg(args, "query")
        if not query:
            raise ServiceError("query 不能为空")
        limit = _int_arg(args, "limit", 8, 1, 20)
        items = services.situation.search_instruments(query, None, limit)
        return {"items": items, "count": len(items)}, _meta(
            source="local+tencent",
            source_label="本地目录 + 腾讯联想",
            note="远程联想失败时仅返回本地目录；代码请以返回 symbol 为准。",
        )

    def _instrument_detail(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        data = services.kline.instrument_detail(symbol)
        quote = data.get("quote") or {}
        return data, _meta_from(quote or data, default_source="kline", default_label="行情/K线")

    def _instrument_kline(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        range_key = _str_arg(args, "range", "1y") or "1y"
        adjust = _str_arg(args, "adjust", "qfq") or "qfq"
        period = _str_arg(args, "period", "daily") or "daily"
        payload = services.kline.get_kline(symbol, range_key, adjust, period)
        bars = payload.get("bars") or []
        data = {key: value for key, value in payload.items() if key != "bars"}
        data["total_bars"] = len(bars)
        data["bars_last_30"] = bars[-30:]
        return data, _meta_from(payload, default_source="kline", default_label="K线")

    def _instrument_disclosures(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        limit = _int_arg(args, "limit", 8, 1, 15)
        data = services.situation.get_disclosures(symbol, limit)
        return data, _meta_from(
            data,
            default_source="eastmoney",
            default_label="公告研报（东财）/快讯（新浪）",
            note="公告=事实、快讯=关键词筛选线索、研报=机构观点；重要标记为规则自动标注，非编辑判断。",
        )

    def _instrument_fundflow(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        days = _int_arg(args, "days", 30, 5, 60)
        data = services.situation.get_fund_flow(symbol, days)
        return data, _meta_from(
            data,
            default_source="eastmoney_flow",
            default_label="东方财富（资金流）",
            note="资金流为分档估算口径；失败时回退缓存或演示并标注。",
        )

    def _instrument_fundamentals(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        data = services.situation.get_fundamentals(symbol)
        if isinstance(data, dict) and isinstance(data.get("reports"), list):
            data = dict(data)
            data["reports"] = data["reports"][:5]
        return data, _meta_from(
            data,
            default_source="eastmoney_f10",
            default_label="东方财富 F10",
            note="财务指标为报告期累计口径、按公告日披露；估值快照来自腾讯行情，与财报期不同步。",
        )

    def _instrument_etf(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        data = services.etfs.get_etf(symbol)
        return data, _meta_from(
            data,
            default_source="eastmoney_fund",
            default_label="ETF 资料",
            note="IOPV 为行情源估算非官方净值；跟踪误差为简化历史统计；持仓为季报前十大、披露滞后。",
        )

    # -- market handlers ---------------------------------------------------
    def _market_status(self, services, args):
        data = services.situation.status()
        return data, _meta_from(data, default_source="tencent", default_label="腾讯行情/交易日历")

    def _market_indices(self, services, args):
        data = services.situation.get_index_strip()
        return data, _meta_from(data, default_source="tencent", default_label="腾讯行情")

    def _market_overview(self, services, args):
        data = services.market.overview()
        return data, _meta_from(data, default_source="kline", default_label="行情日线")

    def _market_breadth(self, services, args):
        data = services.situation.get_breadth()
        return data, _meta_from(data, default_source="eastmoney", default_label="东方财富（市场广度）")

    def _market_sectors(self, services, args):
        kind = _str_arg(args, "kind", "industry") or "industry"
        limit = _int_arg(args, "limit", 10, 1, 20)
        data = services.situation.get_sectors(kind, limit)
        return data, _meta_from(data, default_source="eastmoney", default_label="东方财富（板块）")

    def _sector_detail(self, services, args):
        code = _str_arg(args, "code")
        if not code:
            raise ServiceError("缺少板块 code")
        data = services.situation.get_sector(code)
        if isinstance(data, dict) and isinstance(data.get("members"), list):
            data = dict(data)
            data["members_preview"] = data["members"][:15]
            data["members_count"] = len(data["members"])
            data.pop("members", None)
        return data, _meta_from(
            data,
            default_source="eastmoney_sector",
            default_label="板块数据",
            note="部分统计会标明仅基于展示的前 N 只成分股，不代表全板块；市场有风险，不构成投资建议。",
        )

    def _sector_fundamentals(self, services, args):
        code = _str_arg(args, "code")
        if not code:
            raise ServiceError("缺少板块 code")
        limit = _int_arg(args, "limit", 5, 1, 10)
        data = services.situation.get_sector_fundamentals(code, limit)
        return data, _meta_from(
            data,
            default_source="eastmoney_f10",
            default_label="东方财富 F10",
            note="财务指标为报告期累计口径；可能混合报告期/演示行，请阅读返回的 basis/partial/caveats。",
        )

    def _market_movers(self, services, args):
        metric = _str_arg(args, "metric", "speed") or "speed"
        limit = _int_arg(args, "limit", 10, 1, 20)
        data = services.situation.get_movers(metric, limit)
        return data, _meta_from(
            data,
            default_source="eastmoney",
            default_label="东方财富（异动）",
            note="异动榜单只描述价格/成交变化，不是买卖信号。",
        )

    def _market_moneyflow(self, services, args):
        period = _str_arg(args, "period", "today") or "today"
        limit = _int_arg(args, "limit", 10, 1, 20)
        data = services.situation.get_moneyflow(limit, period)
        return data, _meta_from(
            data,
            default_source="eastmoney",
            default_label="东方财富（资金流）",
            note="资金流为估算口径；多日窗口是区间汇总，不是今日值外推；可能为缓存或演示数据。",
        )

    def _market_news(self, services, args):
        limit = _int_arg(args, "limit", 12, 1, 30)
        data = services.situation.get_news(limit)
        return data, _meta_from(
            data,
            default_source="sina",
            default_label="新浪财经（7×24 快讯）",
            note="快讯是线索，可能不完整，需核对公告原文。",
        )

    def _market_announcements(self, services, args):
        symbols_text = _str_arg(args, "symbols")
        limit = _int_arg(args, "limit", 10, 1, 20)
        if symbols_text:
            selected = [item.strip() for item in symbols_text.split(",") if item.strip()]
        else:
            selected = services.watchlist.symbols()
        data = services.situation.get_announcements(selected)
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            data = dict(data)
            data["items"] = data["items"][:limit]
            data["returned"] = len(data["items"])
        return data, _meta_from(
            data,
            default_source="eastmoney",
            default_label="东方财富（公告）",
            note="公告仅 A 股；重要标记为规则自动标注，非编辑判断。",
        )

    # -- watchlist / funds ------------------------------------------------
    def _watchlist(self, services, args):
        data = services.watchlist.list()
        return data, _meta(source="local", source_label="本机自选", note="自选行情字段可能缺失显示 —；不构成投资建议。")

    def _funds_overview(self, services, args):
        data = services.funds.overview()
        if isinstance(data, dict) and isinstance(data.get("funds"), list):
            trimmed_funds = []
            for fund in data["funds"]:
                if not isinstance(fund, dict):
                    continue
                copy = dict(fund)
                copy.pop("nav_series", None)
                trimmed_funds.append(copy)
            data = dict(data)
            data["funds"] = trimmed_funds
        return data, _meta_from(
            data,
            default_source="eastmoney_fund",
            default_label="东方财富（基金）",
            note="真实/混合/演示/缓存逐行标注；教学星级为样本内近 3 年夏普分位（非晨星官方）；费率/规模/经理以基金公司公告为准。",
        )

    def _funds_search(self, services, args):
        query = _str_arg(args, "query")
        if not query:
            raise ServiceError("query 不能为空")
        limit = _int_arg(args, "limit", 8, 1, 15)
        data = services.funds.search_funds(query, limit)
        return data, _meta_from(
            data,
            default_source="eastmoney_fund",
            default_label="东方财富（基金搜索）",
            note="远程搜索失败时仅返回本地样本/我的基金；ETF 标记 is_etf，不能加入我的基金。",
        )

    def _fund_research(self, services, args):
        code = _str_arg(args, "code")
        if not code:
            raise ServiceError("缺少基金 code")
        data = services.fund_research.research(code)
        return data, _meta_from(
            data,
            default_source="eastmoney_fund",
            default_label="基金深度研究",
            note="教学星级/简化风格箱为方法演示（非晨星官方）；经理/规模为披露数据；演示/缓存逐块标注。",
        )

    def _funds_compare(self, services, args):
        codes = args.get("codes")
        if not isinstance(codes, list) or not codes:
            raise ServiceError("codes 需为 2–4 个基金代码的数组")
        data = services.fund_research.compare([str(item) for item in codes])
        return data, _meta_from(
            data,
            default_source="eastmoney_fund",
            default_label="基金对比",
            note="并排对比只做数值对照，不构成推荐或买卖建议；教学星级随本页样本变化（非晨星官方）。",
        )

    # -- lab / experiments ------------------------------------------------
    def _lab_factors(self, services, args):
        return services.factor_lab.overview(), _meta(source="local", source_label="研究实验室")

    def _lab_strategies(self, services, args):
        return services.strategy_lab.catalog(), _meta(source="local", source_label="研究实验室")

    def _lab_events(self, services, args):
        return services.event_study.catalog(), _meta(source="local", source_label="研究实验室")

    def _lab_experiments(self, services, args):
        kind = _str_arg(args, "kind") or None
        limit = _int_arg(args, "limit", 20, 1, 30)
        data = services.experiments.list(kind, limit)
        return data, _meta(source="local", source_label="本机实验档案", note="实验档案为历史记录，不代表未来有效，不构成投资建议。")

    def _experiment_detail(self, services, args):
        exp_id = _str_arg(args, "exp_id")
        if not exp_id:
            raise ServiceError("缺少 exp_id")
        data = services.experiments.get(exp_id)
        return data, _meta(source="local", source_label="本机实验档案", note="实验结果包含局限与警告；历史结果不代表未来有效。")

    def _lab_compare(self, services, args):
        symbols = _symbols_arg(args, "symbols", 1, 6)
        range_key = _str_arg(args, "range", "1y") or "1y"
        risk_free = _num_arg(args, "risk_free_rate", 0.02, 0.0, 0.2)
        data = services.lab.compare(symbols, range_key, None, None, risk_free)
        return data, _meta_from(data, default_source="kline", default_label="本地计算（前复权日线）", note="历史统计基于所选区间与复权口径，不代表未来。")

    def _lab_attribution(self, services, args):
        symbols = _symbols_arg(args, "symbols", 1, 6)
        benchmark = _str_arg(args, "benchmark", "sh.000300") or "sh.000300"
        range_key = _str_arg(args, "range", "3y") or "3y"
        risk_free = _num_arg(args, "risk_free_rate", 0.02, 0.0, 0.2)
        data = services.lab.attribution(symbols, benchmark, range_key, None, None, risk_free, 60)
        return data, _meta_from(
            data,
            default_source="kline",
            default_label="本地计算（CAPM 归因）",
            note="α/β 为样本统计；基准为价格指数不含股息；不显著 α 不代表选股能力，历史不代表未来。",
        )

    def _lab_backtest(self, services, args):
        symbol = _str_arg(args, "symbol")
        if not symbol:
            raise ServiceError("缺少 symbol")
        range_key = _str_arg(args, "range", "3y") or "3y"
        fast_window = _int_arg(args, "fast_window", 20, 2, 120)
        slow_window = _int_arg(args, "slow_window", 60, 3, 250)
        data = services.backtest.run(
            symbol=symbol,
            range_key=range_key,
            fast_window=fast_window,
            slow_window=slow_window,
            initial_capital=100000.0,
            commission_rate=0.0003,
            stamp_duty_rate=0.0005,
            slippage_rate=0.001,
            respect_price_limits=True,
            include_mistake_comparison=True,
            risk_free_rate=0.02,
        )
        return data, _meta_from(
            data,
            default_source="kline",
            default_label="本地回测",
            note="双均线教学回测含成本/滑点/涨跌停/整手约束；错误示范仅作对照，不构成策略推荐。",
        )

    # -- daily loop -------------------------------------------------------
    def _daily_review_draft(self, services, args):
        date_text = _str_arg(args, "date") or None
        data = services.daily_review.draft(date_text)
        if isinstance(data, dict):
            data = dict(data)
            if isinstance(data.get("auto_markdown"), str) and len(data["auto_markdown"]) > 5000:
                data["auto_markdown"] = data["auto_markdown"][:5000] + "…（已截断）"
        return data, _meta_from(
            data,
            default_source="local",
            default_label="本机复盘草稿",
            note="草稿为自动汇总，各节来源/状态/演示标记见 sections；仅保存到本机由用户手动操作。",
        )

    def _daily_review_list(self, services, args):
        limit = _int_arg(args, "limit", 10, 1, 30)
        data = services.daily_review.list_saved(limit)
        return data, _meta(source="local", source_label="本机复盘")

    def _daily_review_get(self, services, args):
        date_text = _str_arg(args, "date")
        if not date_text:
            raise ServiceError("缺少 date（YYYY-MM-DD）")
        data = services.daily_review.get_saved(date_text)
        return data, _meta(source="local", source_label="本机复盘", as_of=str(data.get("updated_at") or date_text))

    def _alerts_overview(self, services, args):
        rules = services.alerts.list_rules()
        status = services.alerts.status()
        data = {
            "rules": rules.get("rules") or [],
            "settings": rules.get("settings"),
            "status": status,
        }
        return data, _meta(
            source="local",
            source_label="本机预警",
            as_of=str(status.get("updated_at") or ""),
            note="规则触发只提示条件满足、值得研究，不构成买卖建议；应用关闭后不会监控。",
        )

    def _alerts_log(self, services, args):
        limit = _int_arg(args, "limit", 20, 1, 50)
        rule_id = _str_arg(args, "rule_id") or None
        data = services.alerts.list_log(limit, rule_id)
        return data, _meta(source="local", source_label="本机预警日志", note="触发日志只记录规则条件满足；规则触发不等于投资信号。")

    def _screener_fields(self, services, args):
        data = services.screener.fields()
        return data, _meta(source="local", source_label="条件选股字段", note="仅 7 个腾讯快照字段；缺失字段不默认命中。")

    def _screener_pool(self, services, args):
        data = services.screener.get_pool()
        return data, _meta(source="local", source_label="本机关注池")

    def _screener_presets(self, services, args):
        data = services.screener.list_presets()
        return data, _meta(source="local", source_label="本机选股方案")

    def _screener_run(self, services, args):
        payload = args.get("payload")
        if not isinstance(payload, dict):
            raise ServiceError("payload 需为对象：{pool, conditions, sort, limit}")
        data = services.screener.run(payload)
        return data, _meta_from(
            data,
            default_source="tencent",
            default_label="腾讯行情（候选池）",
            note="仅在候选池内筛选，不覆盖全市场；缺失条件字段或无快照标的进入 skipped，不是不符合；非推荐、不构成买卖建议。",
        )

    def _journal_entries(self, services, args):
        kind = _str_arg(args, "kind") or None
        limit = _int_arg(args, "limit", 20, 1, 50)
        data = services.journal.list_entries(kind, limit)
        return data, _meta(
            source="local",
            source_label="本机决策/研究日志",
            note="规则型可复盘提示只是模式匹配，不是评判/评分/排名/心理测评；不涉及真实资金。",
        )


def _symbols_arg(args: dict[str, Any], key: str, minimum: int, maximum: int) -> list[str]:
    raw = args.get(key)
    if not isinstance(raw, list):
        raise ServiceError(f"{key} 需为数组")
    cleaned: list[str] = []
    for item in raw:
        text = str(item or "").strip()
        if text and text not in cleaned:
            cleaned.append(text)
    if len(cleaned) < minimum:
        raise ServiceError(f"{key} 至少需要 {minimum} 个标的")
    if len(cleaned) > maximum:
        raise ServiceError(f"{key} 最多 {maximum} 个标的")
    return cleaned
