"""Daily review draft aggregation and local persistence (Phase 4 M1 / S4-005).

Read-only research helper: aggregates existing SituationService / Watchlist /
ExperimentService snapshots into a fixed-section Markdown draft, and stores the
user's final review locally under ``data/daily/reviews/YYYY-MM-DD.json|md``.
Never places orders, never talks to a broker, never fabricates unavailable data.
"""

from __future__ import annotations

import copy
import re
import threading
from datetime import date as date_cls
from datetime import datetime
from pathlib import Path
from typing import Any, Callable

from ..config import Settings
from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from ..realtime import get_market_status, now_shanghai
from .store import read_json, write_json, write_text

SECTION_ORDER = (
    "indices",
    "breadth",
    "sectors",
    "moneyflow",
    "watchlist",
    "alerts",
    "news",
    "experiments",
)

SECTION_TITLES = {
    "indices": "市场概览 · 指数快照",
    "breadth": "市场概览 · 广度与温度",
    "sectors": "板块主线",
    "moneyflow": "资金流（主力净流入 · 估算）",
    "watchlist": "自选与观察池",
    "alerts": "预警触发",
    "news": "公告与快讯",
    "experiments": "实验档案与学习",
}

EXPERIMENT_KIND_LABELS = {
    "factor": "因子检验",
    "attribution": "收益归因",
    "strategy": "策略回测",
    "event": "事件研究",
}

_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _err(exc: Exception, limit: int = 140) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return message[:limit]


def _parse_date(value: Any, *, field: str = "date") -> date_cls:
    text = str(value or "").strip()
    if not _DATE_RE.fullmatch(text):
        raise ServiceError(f"{field} 格式应为 YYYY-MM-DD")
    try:
        return date_cls.fromisoformat(text)
    except ValueError as exc:
        raise ServiceError(f"{field} 不是有效日期：{text}") from exc


def _cell(value: Any) -> str:
    text = str(value if value is not None else "").strip()
    if not text:
        return "—"
    return text.replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def _num(value: Any, digits: int = 2) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number:,.{digits}f}"


def _price(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    digits = 3 if abs(number) < 10 else 2
    return f"{number:,.{digits}f}"


def _pct(value: Any, digits: int = 2) -> str:
    """Format a value already expressed in percentage points (+1.23%)."""
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    return f"{number:+.{digits}f}%"


def _amount(value: Any) -> str:
    if value is None:
        return "—"
    try:
        number = float(value)
    except (TypeError, ValueError):
        return "—"
    abs_value = abs(number)
    if abs_value >= 1e12:
        return f"{number / 1e12:.2f} 万亿"
    if abs_value >= 1e8:
        return f"{number / 1e8:.2f} 亿"
    if abs_value >= 1e4:
        return f"{number / 1e4:.2f} 万"
    return f"{number:.0f} 元"


def _short(text: Any, limit: int) -> str:
    value = str(text or "").strip().replace("\n", " ")
    if len(value) <= limit:
        return value
    return value[: limit - 1] + "…"


class DailyReviewService:
    """Aggregate the daily review draft and persist saved reviews locally."""

    def __init__(self, settings: Settings, situation, watchlist, experiments=None, alerts=None) -> None:
        self.settings = settings
        self.situation = situation
        self.watchlist = watchlist
        self.experiments = experiments
        self.alerts = alerts
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ paths
    @property
    def reviews_dir(self) -> Path:
        return self.settings.daily_reviews_dir

    def _json_path(self, date_str: str) -> Path:
        return self.reviews_dir / f"{date_str}.json"

    def _md_path(self, date_str: str) -> Path:
        return self.reviews_dir / f"{date_str}.md"

    # ------------------------------------------------------------- provenance
    @staticmethod
    def _prov(payload: dict[str, Any] | None) -> dict[str, Any]:
        data = payload or {}
        return {
            "source": str(data.get("source") or ""),
            "source_label": str(data.get("source_label") or ""),
            "is_demo": bool(data.get("is_demo")),
            "stale": bool(data.get("stale")),
            "as_of": str(data.get("as_of") or ""),
            "trade_date": str(data.get("trade_date") or ""),
        }

    @classmethod
    def _merge_prov(cls, payloads: list[dict[str, Any]]) -> dict[str, Any]:
        if not payloads:
            return {
                "source": "",
                "source_label": "",
                "is_demo": False,
                "stale": False,
                "as_of": "",
                "trade_date": "",
            }
        provs = [cls._prov(item) for item in payloads]
        sources = list(dict.fromkeys(p["source"] for p in provs if p["source"]))
        labels = list(dict.fromkeys(p["source_label"] for p in provs if p["source_label"]))
        as_ofs = [p["as_of"] for p in provs if p["as_of"]]
        trade_dates = [p["trade_date"] for p in provs if p["trade_date"]]
        return {
            "source": sources[0] if len(sources) == 1 else ("mixed" if sources else ""),
            "source_label": " / ".join(labels),
            "is_demo": any(p["is_demo"] for p in provs),
            "stale": any(p["stale"] for p in provs),
            "as_of": max(as_ofs) if as_ofs else "",
            "trade_date": max(trade_dates) if trade_dates else "",
        }

    # --------------------------------------------------------------- sections
    def _build_indices(self) -> dict[str, Any]:
        payload = self.situation.get_index_strip()
        raw_items = list(payload.get("items") or [])
        if not raw_items:
            raise ServiceError("指数快照为空")
        items = [
            {
                "symbol": item.get("symbol"),
                "name": item.get("name"),
                "price": item.get("price"),
                "pct_chg": item.get("pct_chg"),
                "amount": item.get("amount"),
                "time": item.get("time"),
            }
            for item in raw_items
        ]
        lines = [
            "| 指数 | 最新 | 涨跌幅 | 成交额 | 时间 |",
            "|---|---:|---:|---:|---|",
        ]
        for item in items:
            lines.append(
                f"| {_cell(item['name'])} | {_price(item['price'])} | {_pct(item['pct_chg'])} "
                f"| {_amount(item['amount'])} | {_cell(str(item.get('time') or '')[:16])} |"
            )
        return {
            "key": "indices",
            "title": SECTION_TITLES["indices"],
            "status": "ok",
            "markdown": "\n".join(lines),
            "items": items,
            "note": "指数快照来自免费公开行情（腾讯行情，失败时回退缓存或演示）；成交额已换算为亿元/万亿元；休市时显示最近交易日收盘。",
            **self._prov(payload),
        }

    def _build_breadth(self) -> dict[str, Any]:
        payload = self.situation.get_breadth()
        temperature = payload.get("temperature") or {}
        items = {
            "up": payload.get("up"),
            "down": payload.get("down"),
            "flat": payload.get("flat"),
            "limit_up": payload.get("limit_up"),
            "limit_down": payload.get("limit_down"),
            "broken_limit_up": payload.get("broken_limit_up"),
            "multi_board": payload.get("multi_board"),
            "max_board": payload.get("max_board"),
            "amount_total": payload.get("amount_total"),
            "index_pct_avg": payload.get("index_pct_avg"),
            "by_market": payload.get("by_market") or [],
            "temperature": temperature,
        }
        lines = [
            f"- 上涨 / 下跌 / 平盘：{items['up'] if items['up'] is not None else '—'} / "
            f"{items['down'] if items['down'] is not None else '—'} / "
            f"{items['flat'] if items['flat'] is not None else '—'} 家",
            f"- 涨停 / 跌停 / 炸板：{items['limit_up'] if items['limit_up'] is not None else '—'} / "
            f"{items['limit_down'] if items['limit_down'] is not None else '—'} / "
            f"{items['broken_limit_up'] if items['broken_limit_up'] is not None else '—'} 家；"
            f"连板（≥2 板）{items['multi_board'] if items['multi_board'] is not None else '—'} 家，"
            f"最高 {items['max_board'] if items['max_board'] is not None else '—'} 板",
            f"- 两市成交额：{_amount(items['amount_total'])}（数据源口径：沪深两市合计）",
        ]
        by_market = items["by_market"]
        if by_market:
            market_bits = [
                f"{_cell(m.get('name'))} 涨 {m.get('up', '—')} / 跌 {m.get('down', '—')} / 平 {m.get('flat', '—')}"
                for m in by_market
                if isinstance(m, dict)
            ]
            if market_bits:
                lines.append("- 分市场：" + "；".join(market_bits))
        if temperature:
            lines.append(
                f"- 市场温度：{temperature.get('score', '—')}（{temperature.get('label', '—')}）"
                f" — 公式：{temperature.get('formula', '—')}"
            )
            if temperature.get("note"):
                lines.append(f"  - 说明：{temperature['note']}")
        return {
            "key": "breadth",
            "title": SECTION_TITLES["breadth"],
            "status": "ok",
            "markdown": "\n".join(lines),
            "items": items,
            "note": "涨跌家数、涨跌停/炸板/连板与成交额来自东方财富公开接口（限流/失败时回退缓存或演示）；市场温度只由真实行情统计计算，不含社区舆情。",
            **self._prov(payload),
        }

    def _build_sectors(self) -> dict[str, Any]:
        kinds = (("industry", "行业板块"), ("concept", "概念板块"), ("region", "地区板块"))
        parts: list[str] = []
        details: dict[str, Any] = {}
        payloads: list[dict[str, Any]] = []
        failed: list[str] = []
        demo_flags: list[bool] = []
        for kind, fallback_label in kinds:
            try:
                payload = self.situation.get_sectors(kind, 8)
            except Exception as exc:  # noqa: BLE001 - isolate each board kind
                message = _err(exc)
                failed.append(f"{fallback_label}：{message}")
                details[kind] = {"status": "unavailable", "label": fallback_label, "note": message}
                parts.append(f"**{fallback_label}**：暂不可用（{message}）")
                continue
            raw_items = list(payload.get("items") or [])[:6]
            payloads.append(payload)
            demo_flags.append(bool(payload.get("is_demo")))
            source_label = str(payload.get("source_label") or "—")
            label = str(payload.get("label") or fallback_label)
            header = f"**{label}**（来源：{source_label}）"
            lines = [
                header,
                "",
                "| 板块 | 涨跌幅 | 主力净流入（估算） | 领涨股 |",
                "|---|---:|---:|---|",
            ]
            compact_items: list[dict[str, Any]] = []
            for item in raw_items:
                lead = item.get("lead_stock") or {}
                lead_text = "—"
                if isinstance(lead, dict) and lead.get("name"):
                    lead_text = f"{lead.get('name')} {_pct(lead.get('pct_chg'))}".strip()
                lines.append(
                    f"| {_cell(item.get('name'))} | {_pct(item.get('pct_chg'))} "
                    f"| {_amount(item.get('main_inflow'))} | {_cell(lead_text)} |"
                )
                compact_items.append(
                    {
                        "code": item.get("code"),
                        "name": item.get("name"),
                        "pct_chg": item.get("pct_chg"),
                        "main_inflow": item.get("main_inflow"),
                        "lead_stock": lead if isinstance(lead, dict) else None,
                    }
                )
            if not compact_items:
                lines.append("| — | — | — | — |")
            parts.append("\n".join(lines))
            details[kind] = {
                "status": "ok",
                "label": label,
                "source_label": source_label,
                "is_demo": bool(payload.get("is_demo")),
                "items": compact_items,
            }
        if not payloads:
            return {
                "key": "sectors",
                "title": SECTION_TITLES["sectors"],
                "status": "unavailable",
                "markdown": "> 本节暂不可用（板块数据）：" + "；".join(failed),
                "items": details,
                "note": "；".join(failed),
                "source": "",
                "source_label": "",
                "is_demo": False,
                "stale": False,
                "as_of": "",
                "trade_date": "",
            }
        prov = self._merge_prov(payloads)
        mixed = any(demo_flags) and not all(demo_flags)
        status = "partial" if failed or mixed else "ok"
        note_parts = [
            "板块主力净流入为按成交单笔金额分档的估算指标，不代表真实机构资金账户。",
            "行业 / 概念 / 地区板块优先东财 clist，限流时都回退新浪财经备用源（不提供主力净流入，显示 —）；均失败时回退明确标注的演示数据；各列表来源逐项标注。",
        ]
        if failed:
            note_parts.append("不可用：" + "；".join(failed))
        return {
            "key": "sectors",
            "title": SECTION_TITLES["sectors"],
            "status": status,
            "markdown": "\n\n".join(parts),
            "items": details,
            "note": " ".join(note_parts),
            **prov,
        }

    def _build_moneyflow(self) -> dict[str, Any]:
        payload = self.situation.get_moneyflow(10)
        inflow = list(payload.get("inflow") or [])[:5]
        outflow = list(payload.get("outflow") or [])[:5]

        def render_rows(rows: list[dict[str, Any]]) -> list[str]:
            lines = [
                "| 名称 | 代码 | 涨跌幅 | 主力净流入（估算） | 占成交额比 |",
                "|---|---|---:|---:|---:|",
            ]
            for item in rows:
                ratio = item.get("main_inflow_ratio")
                lines.append(
                    f"| {_cell(item.get('name'))} | {_cell(item.get('code'))} | {_pct(item.get('pct_chg'))} "
                    f"| {_amount(item.get('main_inflow'))} | {_pct(ratio) if ratio is not None else '—'} |"
                )
            if not rows:
                lines.append("| — | — | — | — | — |")
            return lines

        markdown = "\n".join(
            ["**主力净流入居前**", "", *render_rows(inflow), "", "**主力净流出居前**", "", *render_rows(outflow)]
        )
        return {
            "key": "moneyflow",
            "title": SECTION_TITLES["moneyflow"],
            "status": "ok",
            "markdown": markdown,
            "items": {"inflow": inflow, "outflow": outflow},
            "note": "主力净流入为按成交单笔金额分档的估算指标，不是真实机构账户资金；东方财富 clist 限流时回退缓存或明确标注的演示数据。",
            **self._prov(payload),
        }

    def _build_watchlist(self) -> dict[str, Any]:
        payload = self.watchlist.list()
        raw_items = list(payload.get("items") or [])
        items = [
            {
                key: item.get(key)
                for key in (
                    "symbol",
                    "code",
                    "name",
                    "type",
                    "currency",
                    "price",
                    "pct_chg",
                    "amount",
                    "turnover",
                    "group",
                    "note",
                    "tags",
                    "is_demo",
                    "source_label",
                )
            }
            for item in raw_items[:20]
        ]
        if not items:
            markdown = "> 暂无自选标的。可在态势全景或行情页添加自选；观察池规则将在 M2 上线。"
        else:
            lines = [
                "| 名称 | 代码 | 最新价 | 涨跌幅 | 成交额 | 分组 | 备注 |",
                "|---|---|---:|---:|---:|---|---|",
            ]
            for item in items:
                price_text = _price(item.get("price"))
                if item.get("currency") == "HKD":
                    price_text = f"{price_text} 港元"
                lines.append(
                    f"| {_cell(item.get('name'))} | {_cell(item.get('code'))} | {price_text} "
                    f"| {_pct(item.get('pct_chg'))} | {_amount(item.get('amount'))} "
                    f"| {_cell(item.get('group') or '默认分组')} | {_cell(item.get('note') or '')} |"
                )
            markdown = "\n".join(lines) + "\n\n> 港股价格与成交额以港元计价；行情为生成时快照（休市为最近收盘）。"
        return {
            "key": "watchlist",
            "title": SECTION_TITLES["watchlist"],
            "status": "ok",
            "markdown": markdown,
            "items": items,
            "note": "自选行情来自腾讯行情（失败时回退缓存/演示）；分组、标签与备注来自本机 data/watchlist.json。",
            **self._prov(payload),
        }

    def _build_alerts(self, snapshot_trade_date: str) -> dict[str, Any]:
        if self.alerts is None:
            return {
                "key": "alerts",
                "title": SECTION_TITLES["alerts"],
                "status": "placeholder",
                "markdown": "> 预警服务暂不可用；请到「日常 → 预警中心」查看。",
                "items": [],
                "note": "预警服务未初始化。",
                "source": "",
                "source_label": "",
                "is_demo": False,
                "stale": False,
                "as_of": "",
                "trade_date": snapshot_trade_date,
            }
        rules_payload = self.alerts.list_rules()
        log_payload = self.alerts.list_log(limit=20)
        rules = list(rules_payload.get("rules") or [])
        enabled_rules = [rule for rule in rules if rule.get("enabled")]
        today = now_shanghai().date().isoformat()
        today_triggers: list[dict[str, Any]] = []
        for entry in log_payload.get("items") or []:
            raw_time = str(entry.get("triggered_at") or "")
            try:
                parsed = datetime.fromisoformat(raw_time)
                if parsed.tzinfo is None:
                    parsed = parsed.replace(tzinfo=now_shanghai().tzinfo)
                local_day = parsed.astimezone(now_shanghai().tzinfo).date().isoformat()
            except ValueError:
                local_day = raw_time[:10]
            if local_day == today:
                today_triggers.append(entry)
        today_count = int(log_payload.get("today_trigger_count") or len(today_triggers))
        type_labels = {item["type"]: item["label"] for item in rules_payload.get("rule_types") or [] if isinstance(item, dict)}
        if not rules:
            markdown = (
                "> 尚未设置预警规则。可在「日常 → 预警中心」为自选创建价格 / 涨跌幅 / 振幅 / 量比 / 新公告 / 快讯关键词规则；"
                "规则触发只表示值得研究，不构成买卖建议，仅应用运行时评估。"
            )
        else:
            lines = [
                f"已启用 {len(enabled_rules)} / 共 {len(rules)} 条预警规则；今日触发 {today_count} 次（展示最近 {len(today_triggers[:10])} 条）。",
            ]
            if today_triggers:
                lines.extend(
                    [
                        "",
                        "| 触发时间 | 规则 | 标的 | 触发原因 | 来源 |",
                        "|---|---|---|---|---|",
                    ]
                )
                for entry in today_triggers[:10]:
                    lines.append(
                        f"| {_cell(str(entry.get('triggered_at') or '')[:16])} | {_cell(entry.get('rule_name'))} "
                        f"| {_cell(entry.get('name'))}（{_cell(entry.get('symbol'))}） | {_cell(entry.get('reason'))} "
                        f"| {_cell(entry.get('source_label') or '—')} |"
                    )
                lines.extend(["", "> 触发日志只表示规则条件被满足，值得进一步研究，不构成买卖建议。"])
            else:
                lines.extend(["", "今日暂无规则触发（或规则处于冷却期 / 跳过状态；详情见「日常 → 预警中心」）。"])
                lines.extend(["> 规则触发只表示值得研究，不构成买卖建议。"])
            markdown = "\n".join(lines)
        any_demo = any(bool(entry.get("is_demo")) for entry in today_triggers)
        return {
            "key": "alerts",
            "title": SECTION_TITLES["alerts"],
            "status": "ok",
            "markdown": markdown,
            "items": {
                "rules_total": len(rules),
                "rules_enabled": len(enabled_rules),
                "today_trigger_count": today_count,
                "triggers": [
                    {
                        "id": entry.get("id"),
                        "rule_name": entry.get("rule_name"),
                        "rule_type": entry.get("rule_type"),
                        "symbol": entry.get("symbol"),
                        "name": entry.get("name"),
                        "triggered_at": entry.get("triggered_at"),
                        "reason": entry.get("reason"),
                        "source_label": entry.get("source_label"),
                        "is_demo": bool(entry.get("is_demo")),
                    }
                    for entry in today_triggers[:10]
                ],
                "rule_type_labels": type_labels,
            },
            "note": "预警规则与日志保存在本机 data/daily/alerts.json 与 alert_log.json；规则仅应用运行时评估（页面可见且交易时段），触发只提示值得研究，不构成买卖建议。",
            "source": "local",
            "source_label": "本机预警日志",
            "is_demo": any_demo,
            "stale": False,
            "as_of": iso_now(),
            "trade_date": snapshot_trade_date,
        }

    def _build_news(self) -> dict[str, Any]:
        issues: list[str] = []
        payloads: list[dict[str, Any]] = []
        ann_payload: dict[str, Any] | None = None
        feed_payload: dict[str, Any] | None = None
        watch_items: list[dict[str, Any]] = []
        try:
            watch_payload = self.watchlist.list()
            watch_items = list(watch_payload.get("items") or [])
        except Exception:  # noqa: BLE001 - watchlist failure should not block news
            watch_items = []
        symbols = [str(item.get("symbol")) for item in watch_items if item.get("symbol")]
        keywords: list[str] = []
        for item in watch_items:
            for key in ("name", "code"):
                value = str(item.get(key) or "").strip()
                if value and value not in keywords:
                    keywords.append(value)

        ann_items: list[dict[str, Any]] = []
        ann_ok = False
        ann_err = ""
        try:
            ann_payload = self.situation.get_announcements(symbols, page=1, page_size=8)
            ann_items = list(ann_payload.get("items") or [])[:8]
            ann_ok = True
            payloads.append(ann_payload)
        except Exception as exc:  # noqa: BLE001
            ann_err = _err(exc)
            issues.append(f"公告：{ann_err}")

        news_items: list[dict[str, Any]] = []
        news_ok = False
        news_err = ""
        news_note = ""
        if keywords:
            news_note = (
                f"仅按自选名称/代码（{len(keywords)} 个关键词）在最近 50 条 7×24 快讯中做关键词筛选，"
                "可能不完整，不代表全部相关新闻。"
            )
        else:
            news_note = "当前自选为空，展示最近 8 条 7×24 快讯（未按自选筛选）。"
        try:
            feed_payload = self.situation.get_news(50)
            feed_items = list(feed_payload.get("items") or [])
            if keywords:
                matched = self.situation.filter_news_items(feed_items, keywords, 8)
                if matched:
                    news_items = [self.situation.classify_news_item(item) for item in matched]
                else:
                    news_items = [self.situation.classify_news_item(item) for item in feed_items[:5]]
                    news_note = (
                        f"仅按自选名称/代码（{len(keywords)} 个关键词）筛选最近 50 条 7×24 快讯，未匹配到；"
                        "以下展示最新 5 条全市场快讯（未按自选筛选），可能不完整。"
                    )
            else:
                news_items = [self.situation.classify_news_item(item) for item in feed_items[:8]]
            news_ok = True
            payloads.append(feed_payload)
        except Exception as exc:  # noqa: BLE001
            news_err = _err(exc)
            issues.append(f"快讯：{news_err}")

        parts: list[str] = []
        ann_label = str((ann_payload or {}).get("source_label") or "—")
        if ann_ok:
            parts.append(f"**自选相关公告**（来源：{ann_label}；仅查询 A 股股票代码）")
            if ann_items:
                parts.extend(
                    [
                        "",
                        "| 时间 | 标题 | 类别 | 重要性 |",
                        "|---|---|---|---|",
                    ]
                )
                for item in ann_items:
                    time_text = str(item.get("published_at") or item.get("display_time") or "")[:16]
                    importance = "重要" if item.get("importance") == "high" else "普通"
                    reason = item.get("importance_reason")
                    importance_text = f"{importance}（{reason}）" if reason else importance
                    parts.append(
                        f"| {_cell(time_text)} | {_cell(item.get('title'))} "
                        f"| {_cell(item.get('category') or '公告')} | {_cell(importance_text)} |"
                    )
                parts.extend(["", "> 重要性为标题关键词规则自动标注（非编辑判断）。"])
            else:
                parts.extend(["", f"暂无自选相关公告。{(ann_payload or {}).get('note') or ''}".strip()])
        else:
            parts.append(f"**自选相关公告**：暂不可用（{ann_err or '生成失败'}）")

        parts.append("")
        feed_label = str((feed_payload or {}).get("source_label") or "—")
        if news_ok:
            parts.append(f"**快讯摘要**（来源：{feed_label}；{news_note}）")
            if news_items:
                parts.append("")
                for item in news_items:
                    time_text = str(item.get("published_at") or "")[:16]
                    importance = "【重要】" if item.get("importance") == "high" else ""
                    title = _short(item.get("title"), 80)
                    summary = _short(item.get("summary"), 100)
                    suffix = f"：{summary}" if summary else ""
                    parts.append(f"- {_cell(time_text)} {importance}{_cell(title)}{suffix}")
            else:
                parts.extend(["", "暂无匹配快讯。"])
        else:
            parts.append(f"**快讯摘要**：暂不可用（{news_err or '生成失败'}）")

        if ann_ok and news_ok:
            status = "ok"
        elif ann_ok or news_ok:
            status = "partial"
        else:
            status = "unavailable"
        prov = self._merge_prov(payloads)
        notes = [news_note, "公告为事实、快讯为线索；快讯仅关键词匹配、可能不完整；重要性为规则自动标注。"]
        if ann_ok and ann_payload and ann_payload.get("note"):
            notes.append(str(ann_payload["note"]))
        if issues:
            notes.append("不可用：" + "；".join(issues))
        return {
            "key": "news",
            "title": SECTION_TITLES["news"],
            "status": status,
            "markdown": "\n".join(parts).strip(),
            "items": {"announcements": ann_items, "news": news_items},
            "note": " ".join(notes),
            **prov,
        }

    def _build_experiments(self, snapshot_trade_date: str) -> dict[str, Any]:
        learning_note = (
            "学习进度：章节已读进度保存在本机学习中心（localStorage）；"
            "后端学习任务清单、自测作答与概念卡已读将在 Phase 4 M5（S4-007）接入，本阶段不伪造完成度。"
        )
        issues: list[str] = []
        items: list[dict[str, Any]] = []
        total = 0
        if self.experiments is None:
            issues.append("实验档案服务不可用")
        else:
            try:
                payload = self.experiments.list(limit=5)
                items = list(payload.get("items") or [])[:5]
                total = int(payload.get("total") or len(items))
            except Exception as exc:  # noqa: BLE001
                issues.append(_err(exc))

        parts: list[str] = []
        if issues:
            parts.append(f"> 实验档案暂不可用：{'；'.join(issues)}")
        elif items:
            parts.extend(
                [
                    f"最近实验档案（共 {total} 条，展示最近 {len(items)} 条；完整列表见研究实验室「实验档案」）：",
                    "",
                    "| 保存时间 | 类型 | 标题 | 数据 | 档案 ID |",
                    "|---|---|---|---|---|",
                ]
            )
            for item in items:
                kind_label = EXPERIMENT_KIND_LABELS.get(str(item.get("kind")), str(item.get("kind") or "实验"))
                data_text = "演示数据" if item.get("is_demo") else "真实/本地"
                parts.append(
                    f"| {_cell(str(item.get('created_at') or '')[:16])} | {_cell(kind_label)} "
                    f"| {_cell(item.get('title'))} | {_cell(data_text)} | {_cell(item.get('id'))} |"
                )
        else:
            parts.append("尚无实验档案。可在研究实验室保存因子检验、收益归因、策略回测或事件研究到「实验档案」。")
        parts.extend(["", learning_note])

        return {
            "key": "experiments",
            "title": SECTION_TITLES["experiments"],
            "status": "ok" if not issues else "partial",
            "markdown": "\n".join(parts).strip(),
            "items": {
                "experiments": items,
                "total": total,
                "learning": {"status": "placeholder", "note": learning_note},
            },
            "note": "实验档案来自本机 data/experiments/；学习进度为占位说明（M5 接入后端）。",
            "source": "local",
            "source_label": "本机实验档案",
            "is_demo": any(bool(item.get("is_demo")) for item in items),
            "stale": False,
            "as_of": iso_now(),
            "trade_date": snapshot_trade_date,
        }

    # ------------------------------------------------------------------ draft
    def _aggregate_prov(self, sections: dict[str, dict[str, Any]]) -> dict[str, Any]:
        labels: list[str] = []
        sources: list[str] = []
        is_demo = False
        stale = False
        as_ofs: list[str] = []
        for key in SECTION_ORDER:
            section = sections.get(key) or {}
            if section.get("status") == "placeholder":
                continue
            label = str(section.get("source_label") or "")
            source = str(section.get("source") or "")
            if label and label not in labels:
                labels.append(label)
            if source and source != "local" and source not in sources:
                sources.append(source)
            if section.get("is_demo"):
                is_demo = True
            if section.get("stale"):
                stale = True
            if section.get("as_of"):
                as_ofs.append(str(section["as_of"]))
        label_parts: list[str] = []
        for label in labels:
            for part in str(label).split(" / "):
                cleaned = part.strip()
                if cleaned and cleaned not in label_parts:
                    label_parts.append(cleaned)
        return {
            "source": sources[0] if len(sources) == 1 else ("mixed" if sources else "none"),
            "source_label": " / ".join(label_parts) if label_parts else "暂无可用数据",
            "is_demo": is_demo,
            "stale": stale,
            "as_of": max(as_ofs) if as_ofs else iso_now(),
        }

    def _render_auto_markdown(
        self,
        *,
        date_str: str,
        generated_at: str,
        market_status: dict[str, Any],
        sections: dict[str, dict[str, Any]],
        is_demo: bool,
        caveats: list[str],
    ) -> str:
        status_label = str(market_status.get("label") or "未知")
        suffix = "（盘中快照）" if market_status.get("is_trading") else ""
        lines = [
            f"# 每日复盘草稿 · {date_str}",
            "",
            f"> 自动生成：{generated_at} ｜ 数据交易日：{market_status.get('trade_date') or '—'} "
            f"｜ 市场状态：{status_label}{suffix}",
            "> 本稿由 Trade Game 自动汇总公开行情与本地记录，仅用于学习复盘，不构成投资建议；"
            "「我的记录 / 明日关注」由你手写，刷新草稿不会覆盖。",
        ]
        if is_demo:
            lines.append("> 【提示】含演示数据：演示数据仅用于界面演示与流程验证，不得用于真实投资判断。")
        for key in SECTION_ORDER:
            section = sections.get(key)
            if not section:
                continue
            lines.extend(["", f"## {section.get('title') or SECTION_TITLES.get(key, key)}", ""])
            bits: list[str] = []
            if section.get("source_label"):
                bits.append(f"来源：{section['source_label']}")
            if section.get("is_demo") and "演示" not in str(section.get("source_label") or ""):
                bits.append("演示数据")
            if section.get("stale"):
                bits.append("缓存/过期数据")
            if section.get("as_of"):
                bits.append(f"数据时间：{section['as_of']}")
            if section.get("status") == "placeholder":
                bits.append("占位")
            if bits:
                lines.extend(["> " + " ｜ ".join(bits), ""])
            lines.append(str(section.get("markdown") or "").strip())
            if section.get("note"):
                lines.extend(["", f"> 说明：{section['note']}"])
        lines.extend(["", "## 数据来源与局限", ""])
        lines.extend(f"- {item}" for item in caveats)
        return "\n".join(lines).strip() + "\n"

    def draft(self, date: str | None = None) -> dict[str, Any]:
        now = iso_now()
        market_status = get_market_status()
        snapshot_trade_date = str(market_status.get("trade_date") or "")
        today = now_shanghai().date()
        if date is None or not str(date).strip():
            target_date = snapshot_trade_date or today.isoformat()
        else:
            parsed = _parse_date(date)
            # Future dates are treated as today (per daily-loop-plan.md contract).
            target_date = min(parsed, today).isoformat()

        builders: list[tuple[str, Callable[[], dict[str, Any]]]] = [
            ("indices", self._build_indices),
            ("breadth", self._build_breadth),
            ("sectors", self._build_sectors),
            ("moneyflow", self._build_moneyflow),
            ("watchlist", self._build_watchlist),
            ("alerts", lambda: self._build_alerts(snapshot_trade_date)),
            ("news", self._build_news),
            ("experiments", lambda: self._build_experiments(snapshot_trade_date)),
        ]
        sections: dict[str, dict[str, Any]] = {}
        for key, builder in builders:
            title = SECTION_TITLES.get(key, key)
            try:
                section = builder()
                section.setdefault("key", key)
                section.setdefault("title", title)
                section.setdefault("status", "ok")
                section.setdefault("markdown", "")
                section.setdefault("items", [])
                section.setdefault("note", "")
                section.setdefault("source", "")
                section.setdefault("source_label", "")
                section.setdefault("is_demo", False)
                section.setdefault("stale", False)
                section.setdefault("as_of", now)
                section.setdefault("trade_date", snapshot_trade_date)
            except Exception as exc:  # noqa: BLE001 - one failed section must not break the draft
                message = _err(exc)
                section = {
                    "key": key,
                    "title": title,
                    "status": "unavailable",
                    "markdown": f"> 本节暂不可用：{message}",
                    "items": [],
                    "note": f"生成失败：{message}",
                    "source": "",
                    "source_label": "",
                    "is_demo": False,
                    "stale": False,
                    "as_of": now,
                    "trade_date": snapshot_trade_date,
                }
            sections[key] = section

        agg = self._aggregate_prov(sections)
        is_demo = bool(agg["is_demo"])
        caveats: list[str] = []
        if market_status.get("is_trading"):
            caveats.append(
                f"当前处于交易时段（{market_status.get('label')}），草稿为盘中快照，不是收盘后的最终复盘数据；"
                "收盘后可点击「生成/刷新草稿」更新自动章节（手写记录保留）。"
            )
        else:
            caveats.append(
                f"草稿生成时的市场状态为「{market_status.get('label')}」，数据为生成时快照，不代表之后的变化。"
            )
        if target_date != snapshot_trade_date:
            caveats.append(
                f"所选日期 {target_date} 与最新数据交易日 {snapshot_trade_date} 不同："
                "草稿内容来自最新快照，不会回溯历史某日数据。"
            )
        caveats.extend(
            [
                "指数、广度、板块、资金流来自免费公开接口，可能延迟或限流；某节不可用或回退备用源/演示数据时已单独标注，不补 0、不悄悄省略。",
                "主力净流入为按成交单笔金额分档的估算指标，不代表真实机构资金账户，不应作为确定事实。",
                "快讯仅按自选名称/代码在最近 50 条 7×24 快讯中做关键词筛选，可能不完整；公告仅覆盖 A 股股票；重要性为关键词规则自动标注（非编辑判断）。",
                "预警规则仅应用运行时评估；触发只表示规则条件被满足，值得进一步研究，不构成买卖建议。",
                "本复盘为个人学习记录，不构成投资建议，不预测涨跌；演示数据不得用于任何真实投资决策。",
            ]
        )
        if is_demo:
            caveats.append("含演示数据：对应章节已标注，演示数据仅用于界面演示与流程验证。")

        auto_markdown = self._render_auto_markdown(
            date_str=target_date,
            generated_at=now,
            market_status=market_status,
            sections=sections,
            is_demo=is_demo,
            caveats=caveats,
        )
        markdown = (
            auto_markdown
            + "\n\n## 我的记录 / 明日关注\n\n"
            + "（在这里写下今日观察、执行记录与明日关注；该部分不会随草稿刷新覆盖。）\n"
        )
        data_meta = {
            "generated_at": now,
            "as_of": agg["as_of"],
            "trade_date": snapshot_trade_date,
            "snapshot_trade_date": snapshot_trade_date,
            "source": agg["source"],
            "source_label": agg["source_label"],
            "is_demo": is_demo,
            "stale": bool(agg["stale"]),
            "sources": [part.strip() for part in str(agg["source_label"]).split(" / ") if part.strip()],
            "market_status": market_status.get("label"),
            "is_trading": bool(market_status.get("is_trading")),
        }
        return {
            "date": target_date,
            "generated_at": now,
            "trade_date": snapshot_trade_date,
            "snapshot_trade_date": snapshot_trade_date,
            "market_status": market_status,
            "sections": sections,
            "markdown": markdown,
            "auto_markdown": auto_markdown,
            "data_meta": data_meta,
            "caveats": caveats,
            "is_demo": is_demo,
            "stale": bool(agg["stale"]),
            "as_of": agg["as_of"],
            "source": agg["source"],
            "source_label": agg["source_label"],
        }

    # ------------------------------------------------------------ persistence
    @staticmethod
    def _sanitize_notes(value: Any, max_len: int = 50000) -> str:
        text = str(value or "")
        if len(text) > max_len:
            raise ServiceError(f"手写记录过长（上限 {max_len} 字符）")
        return text

    @staticmethod
    def _sanitize_markdown(value: Any, field: str = "markdown", max_len: int = 200000) -> str:
        text = str(value or "")
        if not text.strip():
            raise ServiceError("复盘内容不能为空")
        if len(text) > max_len:
            raise ServiceError(f"{field} 过长（上限 {max_len} 字符）")
        return text

    def save(self, payload: Any) -> dict[str, Any]:
        date_value = getattr(payload, "date", None)
        parsed = _parse_date(date_value)
        today = now_shanghai().date()
        if parsed > today:
            raise ServiceError("保存日期不能晚于今天")
        date_str = parsed.isoformat()
        markdown = self._sanitize_markdown(getattr(payload, "markdown", ""), "markdown")
        auto_markdown = str(getattr(payload, "auto_markdown", "") or "")
        if len(auto_markdown) > 200000:
            raise ServiceError("auto_markdown 过长（上限 200000 字符）")
        if not auto_markdown.strip():
            auto_markdown = markdown
        my_notes = self._sanitize_notes(getattr(payload, "my_notes", ""))
        sections = getattr(payload, "sections", None)
        if not isinstance(sections, dict):
            sections = {}
        data_meta = getattr(payload, "data_meta", None)
        if not isinstance(data_meta, dict):
            data_meta = {}
        raw_caveats = getattr(payload, "caveats", None)
        caveats = [str(item) for item in raw_caveats] if isinstance(raw_caveats, list) else []
        saved_at = iso_now()
        is_demo = bool(getattr(payload, "is_demo", False))
        stale = bool(getattr(payload, "stale", False))
        trade_date = str(getattr(payload, "trade_date", None) or date_str)
        source = str(getattr(payload, "source", None) or "local")
        source_label = str(getattr(payload, "source_label", None) or "本机复盘")
        record = {
            "date": date_str,
            "title": f"每日复盘 · {date_str}",
            "saved_at": saved_at,
            "markdown": markdown,
            "auto_markdown": auto_markdown,
            "my_notes": my_notes,
            "sections": sections,
            "data_meta": data_meta,
            "caveats": caveats,
            "is_demo": is_demo,
            "stale": stale,
            "trade_date": trade_date,
            "source": source,
            "source_label": source_label,
        }
        json_path = self._json_path(date_str)
        md_path = self._md_path(date_str)
        with self._lock:
            write_json(json_path, record)
            write_text(md_path, markdown)
        return {
            "ok": True,
            "date": date_str,
            "path": str(md_path),
            "json_path": str(json_path),
            "saved_at": saved_at,
            "is_demo": is_demo,
            "source_label": source_label,
            "bytes": len(markdown.encode("utf-8")),
        }

    def get_saved(self, date: str) -> dict[str, Any]:
        date_str = _parse_date(date).isoformat()
        path = self._json_path(date_str)
        record = read_json(path, None)
        if not isinstance(record, dict):
            raise NotFoundError(f"未找到该日期的复盘：{date_str}")
        record.setdefault("date", date_str)
        record.setdefault("title", f"每日复盘 · {date_str}")
        record.setdefault("markdown", "")
        record.setdefault("auto_markdown", record.get("markdown", ""))
        record.setdefault("my_notes", "")
        record.setdefault("sections", {})
        record.setdefault("data_meta", {})
        record.setdefault("caveats", [])
        record.setdefault("is_demo", False)
        return record

    # ---------------------------------------------------------- backup helpers
    def export_records(self) -> list[dict[str, Any]]:
        records: list[dict[str, Any]] = []
        directory = self.reviews_dir
        if not directory.exists():
            return records
        for path in sorted(directory.glob("*.json")):
            if not _DATE_RE.fullmatch(path.stem):
                continue
            record = read_json(path, None)
            if isinstance(record, dict):
                record.setdefault("date", path.stem)
                records.append(record)
        return records

    def import_data(self, raw: Any, mode: str = "merge") -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        if not isinstance(raw, dict) or not isinstance(raw.get("records"), list):
            return {
                "imported": 0,
                "skipped": [{"item": "reviews", "reason": "结构无效（records 需为数组）"}],
                "total": len(self.export_records()),
            }
        records_raw = raw.get("records")[:500]
        skipped: list[dict[str, str]] = []
        valid: dict[str, dict[str, Any]] = {}
        today = now_shanghai().date()
        timestamp = iso_now()
        for index, item in enumerate(records_raw):
            if not isinstance(item, dict):
                skipped.append({"item": f"review#{index + 1}", "reason": "复盘记录需为对象"})
                continue
            raw_date = item.get("date")
            try:
                date_str = _parse_date(raw_date).isoformat()
            except ServiceError as exc:
                skipped.append({"item": f"review:{str(raw_date)[:30] or index + 1}", "reason": str(exc)})
                continue
            if date_cls.fromisoformat(date_str) > today:
                skipped.append({"item": date_str, "reason": "复盘日期不能晚于今天"})
                continue
            markdown = item.get("markdown")
            if not isinstance(markdown, str) or not markdown.strip():
                skipped.append({"item": date_str, "reason": "markdown 为空"})
                continue
            if len(markdown) > 200000:
                skipped.append({"item": date_str, "reason": "markdown 过长（上限 200000 字符）"})
                continue
            my_notes = item.get("my_notes")
            my_notes = my_notes[:50000] if isinstance(my_notes, str) else ""
            auto_markdown = item.get("auto_markdown")
            auto_markdown = auto_markdown[:200000] if isinstance(auto_markdown, str) and auto_markdown.strip() else markdown
            sections = item.get("sections") if isinstance(item.get("sections"), dict) else {}
            data_meta = item.get("data_meta") if isinstance(item.get("data_meta"), dict) else {}
            caveats_raw = item.get("caveats") if isinstance(item.get("caveats"), list) else []
            caveats = [str(entry)[:500] for entry in caveats_raw[:50]]
            saved_at = item.get("saved_at")
            record = {
                "date": date_str,
                "title": str(item.get("title") or f"每日复盘 · {date_str}")[:120],
                "saved_at": str(saved_at)[:40] if isinstance(saved_at, str) and saved_at.strip() else timestamp,
                "markdown": markdown,
                "auto_markdown": auto_markdown,
                "my_notes": my_notes,
                "sections": copy.deepcopy(sections),
                "data_meta": copy.deepcopy(data_meta),
                "caveats": caveats,
                "is_demo": bool(item.get("is_demo")),
                "stale": bool(item.get("stale")),
                "trade_date": str(item.get("trade_date") or date_str)[:10],
                "source": str(item.get("source") or "local")[:40],
                "source_label": str(item.get("source_label") or "本机复盘")[:80],
            }
            valid[date_str] = record
        with self._lock:
            directory = self.reviews_dir
            directory.mkdir(parents=True, exist_ok=True)
            existing_dates = {path.stem for path in directory.glob("*.json") if _DATE_RE.fullmatch(path.stem)}
            if mode == "replace":
                if records_raw and not valid:
                    return {
                        "imported": 0,
                        "skipped": skipped + [{"item": "reviews", "reason": "替换列表全部无效，已保留原复盘"}],
                        "total": len(existing_dates),
                        "preserved": True,
                    }
                for path in list(directory.glob("*")):
                    if path.is_file() and path.suffix in {".json", ".md"} and _DATE_RE.fullmatch(path.stem):
                        path.unlink(missing_ok=True)
                target_dates = list(valid.keys())
            else:
                target_dates = []
                for date_str in valid:
                    if date_str in existing_dates:
                        skipped.append({"item": date_str, "reason": "已存在该日期复盘（merge 不覆盖）"})
                    else:
                        target_dates.append(date_str)
            for date_str in target_dates:
                record = valid[date_str]
                write_json(self._json_path(date_str), record)
                write_text(self._md_path(date_str), record["markdown"])
            total = len({p.stem for p in directory.glob("*.json") if _DATE_RE.fullmatch(p.stem)})
        # count only records actually applied (valid excluding merge collisions)
        return {"imported": len(target_dates), "skipped": skipped, "total": total}

    def list_saved(self, limit: int = 30) -> dict[str, Any]:
        try:
            limit_n = max(1, min(int(limit or 30), 90))
        except (TypeError, ValueError):
            limit_n = 30
        items: list[dict[str, Any]] = []
        total = 0
        directory = self.reviews_dir
        if not directory.exists():
            return {"items": [], "total": 0, "root": str(directory)}
        files = sorted(directory.glob("*.json"), key=lambda p: p.stem, reverse=True)
        for path in files:
            if not _DATE_RE.fullmatch(path.stem):
                continue
            record = read_json(path, None)
            if not isinstance(record, dict):
                continue
            total += 1
            if len(items) >= limit_n:
                continue
            whether_notes = bool(str(record.get("my_notes") or "").strip())
            markdown = str(record.get("markdown") or "")
            items.append(
                {
                    "date": record.get("date") or path.stem,
                    "title": record.get("title") or f"每日复盘 · {path.stem}",
                    "saved_at": record.get("saved_at") or "",
                    "is_demo": bool(record.get("is_demo")),
                    "source_label": record.get("source_label") or "",
                    "has_notes": whether_notes,
                    "bytes": len(markdown.encode("utf-8")),
                }
            )
        return {"items": items, "total": total, "root": str(directory)}

    def delete_saved(self, date: str) -> dict[str, Any]:
        date_str = _parse_date(date).isoformat()
        json_path = self._json_path(date_str)
        md_path = self._md_path(date_str)
        if not json_path.exists() and not md_path.exists():
            raise NotFoundError(f"未找到该日期的复盘：{date_str}")
        with self._lock:
            json_path.unlink(missing_ok=True)
            md_path.unlink(missing_ok=True)
        return {"ok": True, "date": date_str, "deleted": True}
