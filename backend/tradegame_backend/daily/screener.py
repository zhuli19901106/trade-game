"""Conditional screener over local candidate pools (Phase 4 M3 / S4-001).

Read-only research helper. Screens only explicit candidate pools (watchlist,
watchlist group or manual pool); never scans the whole market and never
produces recommendations. Every hit records the snapshot values and
recomputable hit reasons; missing fields go to ``skipped`` instead of matching.
"""

from __future__ import annotations

import copy
import math
import re
import threading
import uuid
from typing import Any

from ..catalog import get_raw_instrument, guess_instrument
from ..config import Settings
from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from .store import read_json, write_json

MAX_POOL = 100
MAX_CONDITIONS = 8
DEFAULT_LIMIT = 50
MAX_LIMIT = 100
MAX_PRESETS = 30
PRESET_ID_RE = re.compile(r"^preset_[a-z0-9]{6,}$")

FIELDS: list[dict[str, Any]] = [
    {
        "key": "price",
        "label": "最新价",
        "unit": "元/港元",
        "precision": 3,
        "needs_extra": False,
        "available": True,
        "note": "腾讯行情快照最新价；港股按港元计价。",
    },
    {
        "key": "pct_chg",
        "label": "涨跌幅",
        "unit": "%",
        "precision": 2,
        "needs_extra": False,
        "available": True,
        "note": "当日涨跌幅（百分点）；休市为最近交易日收盘涨跌幅。",
    },
    {
        "key": "amplitude",
        "label": "振幅",
        "unit": "%",
        "precision": 2,
        "needs_extra": False,
        "available": True,
        "note": "当日振幅 = (最高 − 最低) / 昨收 × 100；快照缺少该字段时标的进入 skipped。",
    },
    {
        "key": "volume_ratio",
        "label": "量比",
        "unit": "倍",
        "precision": 2,
        "needs_extra": False,
        "available": True,
        "note": "量比来自行情快照；部分标的/数据源可能缺失，缺失时进入 skipped 而不默认命中。",
    },
    {
        "key": "turnover",
        "label": "换手率",
        "unit": "%",
        "precision": 2,
        "needs_extra": False,
        "available": True,
        "note": "换手率来自行情快照；缺失时进入 skipped。",
    },
    {
        "key": "amount",
        "label": "成交额",
        "unit": "元/港元",
        "precision": 0,
        "needs_extra": False,
        "available": True,
        "note": "成交额（人民币元；港元标的为港元）；比较时注意币种不同不可直接横比。",
    },
    {
        "key": "pe",
        "label": "市盈率（PE）",
        "unit": "倍",
        "precision": 2,
        "needs_extra": False,
        "available": True,
        "note": "快照市盈率，亏损公司可能为负或缺失；指数/部分 ETF/港股通常无 PE，缺失时进入 skipped。",
    },
]
FIELD_MAP = {item["key"]: item for item in FIELDS}

OPS: list[dict[str, Any]] = [
    {"key": ">", "label": "大于 >", "needs_value2": False},
    {"key": ">=", "label": "大于等于 ≥", "needs_value2": False},
    {"key": "<", "label": "小于 <", "needs_value2": False},
    {"key": "<=", "label": "小于等于 ≤", "needs_value2": False},
    {"key": "between", "label": "介于（含边界）", "needs_value2": True},
]
OP_LABELS = {item["key"]: item["label"] for item in OPS}

POOLS: list[dict[str, Any]] = [
    {
        "type": "watchlist",
        "label": "全部自选",
        "available": True,
        "note": "当前自选观察池中的全部标的（最多评估全部自选）。",
    },
    {
        "type": "watchlist_group",
        "label": "自选分组",
        "available": True,
        "note": "仅评估所选自选分组内的标的。",
    },
    {
        "type": "custom",
        "label": "手动关注池",
        "available": True,
        "note": "本机 data/daily/screener_pool.json 中手动维护的关注池（≤100 只）。",
    },
    {
        "type": "sector",
        "label": "板块成分（P1）",
        "available": False,
        "note": "v1 暂不支持：板块成分接口可用性与覆盖范围需先确认，当前不承诺。",
    },
]


def _err(exc: Exception, limit: int = 140) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return message[:limit]


def _to_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return dict(payload)
    if hasattr(payload, "model_dump"):
        try:
            return dict(payload.model_dump())
        except Exception:  # noqa: BLE001
            pass
    result: dict[str, Any] = {}
    for key in ("action", "symbols", "name", "note", "pool", "conditions", "sort", "limit"):
        if hasattr(payload, key):
            value = getattr(payload, key)
            result[key] = _to_dict(value) if hasattr(value, "model_dump") else value
    return result


def _num(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _fmt_field(field_key: str, value: float | None) -> str:
    if value is None:
        return "—"
    info = FIELD_MAP.get(field_key) or {}
    unit = str(info.get("unit") or "")
    precision = int(info.get("precision") or 2)
    if field_key in {"pct_chg"}:
        return f"{value:+.{precision}f}%"
    if field_key in {"amplitude", "turnover"}:
        return f"{value:.{precision}f}%"
    if field_key == "amount":
        if abs(value) >= 1e12:
            return f"{value / 1e12:.2f} 万亿{(' ' + unit) if unit else ''}"
        if abs(value) >= 1e8:
            return f"{value / 1e8:.2f} 亿{(' ' + unit) if unit else ''}"
        if abs(value) >= 1e4:
            return f"{value / 1e4:.2f} 万{(' ' + unit) if unit else ''}"
        return f"{value:.0f} {unit}".strip()
    if field_key == "price":
        return f"{value:.{precision}f} {unit}".strip()
    return f"{value:.{precision}f} {unit}".strip()


def _condition_text(field_key: str, op: str, value: float, value2: float | None, actual: float) -> str:
    label = str((FIELD_MAP.get(field_key) or {}).get("label") or field_key)
    actual_text = _fmt_field(field_key, actual)
    if op == "between":
        return f"{label} {actual_text} 介于 {_fmt_field(field_key, value)} ~ {_fmt_field(field_key, value2)}"
    op_symbol = {" >": ">", ">=": "≥", "<": "<", "<=": "≤"}.get(op, op)
    return f"{label} {actual_text} {op_symbol} {_fmt_field(field_key, value)}"


class ScreenerService:
    """Local conditional screener with candidate pools and saved presets."""

    def __init__(self, settings: Settings, situation, watchlist) -> None:
        self.settings = settings
        self.situation = situation
        self.watchlist = watchlist
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ paths
    @property
    def pool_path(self):
        return self.settings.daily_dir / "screener_pool.json"

    @property
    def presets_path(self):
        return self.settings.daily_dir / "screener_presets.json"

    # ---------------------------------------------------------------- catalog
    def fields(self) -> dict[str, Any]:
        return {
            "fields": copy.deepcopy(FIELDS),
            "ops": copy.deepcopy(OPS),
            "pools": copy.deepcopy(POOLS),
            "limits": {
                "max_pool": MAX_POOL,
                "max_conditions": MAX_CONDITIONS,
                "default_limit": DEFAULT_LIMIT,
                "max_limit": MAX_LIMIT,
                "max_presets": MAX_PRESETS,
            },
            "note": "字段均来自腾讯行情批量快照（港股按港元计价）；快照缺失字段的标的进入 skipped，不默认命中。技术/基本面/资金/涨跌停等 P1 字段尚未纳入。",
        }

    @staticmethod
    def _instrument_brief(symbol: str, inst: dict[str, Any] | None = None) -> dict[str, Any] | None:
        data = inst or get_raw_instrument(symbol) or guess_instrument(symbol)
        if not data:
            return None
        info = copy.deepcopy(data)
        info.pop("_base_price", None)
        info.pop("_demo_vol", None)
        info.pop("_demo_drift", None)
        info.pop("description", None)
        return info

    # ------------------------------------------------------------------- pool
    def _load_pool(self) -> dict[str, Any]:
        raw = read_json(self.pool_path, {})
        if not isinstance(raw, dict):
            raw = {}
        symbols_raw = raw.get("symbols") if isinstance(raw.get("symbols"), list) else []
        symbols: list[str] = []
        for item in symbols_raw:
            symbol = str(item or "").strip()
            if not symbol or symbol in symbols:
                continue
            if get_raw_instrument(symbol) or guess_instrument(symbol):
                symbols.append(symbol)
            if len(symbols) >= MAX_POOL:
                break
        return {"version": 1, "symbols": symbols, "updated_at": str(raw.get("updated_at") or "")}

    def _pool_payload(self, data: dict[str, Any], skipped: list[dict[str, str]] | None = None) -> dict[str, Any]:
        items: list[dict[str, Any]] = []
        for symbol in data["symbols"]:
            inst = get_raw_instrument(symbol) or guess_instrument(symbol)
            if not inst:
                continue
            items.append(
                {
                    "symbol": symbol,
                    "code": inst.get("code"),
                    "name": inst.get("name") or inst.get("code") or symbol,
                    "type": inst.get("type"),
                    "exchange": inst.get("exchange") or "",
                    "asset_class": inst.get("asset_class") or "",
                    "currency": inst.get("currency") or "CNY",
                }
            )
        payload: dict[str, Any] = {
            "symbols": list(data["symbols"]),
            "items": items,
            "updated_at": data.get("updated_at") or "",
            "max": MAX_POOL,
            "limit": MAX_POOL,
            "note": "手动关注池仅保存在本机 data/daily/screener_pool.json，不连接券商、不代表推荐。",
        }
        if skipped is not None:
            payload["ok"] = True
            payload["skipped"] = skipped
        return payload

    def get_pool(self) -> dict[str, Any]:
        return self._pool_payload(self._load_pool())

    def update_pool(self, payload: Any) -> dict[str, Any]:
        raw = _to_dict(payload)
        action = str(raw.get("action") or "add").strip().lower()
        if action not in {"add", "remove", "clear"}:
            raise ServiceError("action 仅支持 add（添加）、remove（移除）或 clear（清空）")
        skipped: list[dict[str, str]] = []
        raw_symbols = raw.get("symbols") or []
        if not isinstance(raw_symbols, list):
            raise ServiceError("symbols 需为数组")
        symbols_to_apply: list[str] = []
        for item in raw_symbols[:300]:
            symbol = str(item or "").strip()
            if symbol and symbol not in symbols_to_apply:
                symbols_to_apply.append(symbol)
        with self._lock:
            data = self._load_pool()
            current = list(data["symbols"])
            if action == "clear":
                current = []
            elif action == "remove":
                for symbol in symbols_to_apply:
                    if symbol in current:
                        current = [entry for entry in current if entry != symbol]
                    else:
                        skipped.append({"symbol": symbol, "reason": "关注池中没有该标的"})
            else:
                for symbol in symbols_to_apply:
                    if not (get_raw_instrument(symbol) or guess_instrument(symbol)):
                        skipped.append({"symbol": symbol, "reason": "未识别的标的"})
                        continue
                    if symbol in current:
                        continue
                    if len(current) >= MAX_POOL:
                        raise ServiceError(f"手动关注池最多 {MAX_POOL} 只标的")
                    current.append(symbol)
            data = {"version": 1, "symbols": current, "updated_at": iso_now()}
            write_json(self.pool_path, data)
        return self._pool_payload(data, skipped=skipped)

    # --------------------------------------------------------------- validates
    @staticmethod
    def _normalize_sort(raw_sort: Any) -> dict[str, str]:
        data = _to_dict(raw_sort) if raw_sort is not None else {}
        field = str(data.get("field") or "pct_chg").strip()
        order = str(data.get("order") or "desc").strip().lower()
        if field not in FIELD_MAP:
            raise ServiceError(f"排序字段不支持：{field}")
        if order not in {"asc", "desc"}:
            raise ServiceError("排序方向仅支持 asc（升序）或 desc（降序）")
        return {"field": field, "order": order}

    @staticmethod
    def _normalize_conditions(raw_conditions: Any) -> list[dict[str, Any]]:
        if not isinstance(raw_conditions, list):
            raise ServiceError("conditions 需为非空数组（1–8 个条件）")
        if len(raw_conditions) < 1:
            raise ServiceError("请至少添加 1 个筛选条件")
        if len(raw_conditions) > MAX_CONDITIONS:
            raise ServiceError(f"筛选条件最多 {MAX_CONDITIONS} 个")
        normalized: list[dict[str, Any]] = []
        for index, raw in enumerate(raw_conditions, 1):
            item = _to_dict(raw) if not isinstance(raw, dict) else raw
            field_key = str(item.get("field") or "").strip()
            if field_key not in FIELD_MAP:
                raise ServiceError(f"第 {index} 个条件字段不支持：{field_key or '（空）'}")
            field_info = FIELD_MAP[field_key]
            if not field_info.get("available", True):
                raise ServiceError(f"字段 {field_key} 当前不可用")
            op = str(item.get("op") or "").strip()
            if op not in OP_LABELS:
                raise ServiceError(f"第 {index} 个条件运算符不支持：{op or '（空）'}")
            value = _num(item.get("value"))
            if value is None:
                raise ServiceError(f"第 {index} 个条件缺少有效数值阈值")
            value2: float | None = None
            if op == "between":
                value2 = _num(item.get("value2"))
                if value2 is None:
                    raise ServiceError(f"第 {index} 个条件（between）需同时提供 value 和 value2")
                if value > value2:
                    raise ServiceError(f"第 {index} 个条件（between）要求 value ≤ value2")
            normalized.append(
                {
                    "field": field_key,
                    "op": op,
                    "value": value,
                    "value2": value2,
                }
            )
        return normalized

    @staticmethod
    def _normalize_limit(value: Any) -> int:
        if isinstance(value, bool) or value is None:
            return DEFAULT_LIMIT
        try:
            number = int(value)
        except (TypeError, ValueError) as exc:
            raise ServiceError("limit 需为 1–100 的整数") from exc
        if number < 1 or number > MAX_LIMIT:
            raise ServiceError(f"limit 需在 1–{MAX_LIMIT} 之间")
        return number

    def _normalize_pool(self, raw_pool: Any) -> dict[str, Any]:
        pool = _to_dict(raw_pool) if not isinstance(raw_pool, dict) else raw_pool
        if not isinstance(pool, dict) or not pool:
            pool = {"type": "watchlist"}
        pool_type = str(pool.get("type") or "watchlist").strip()
        group = str(pool.get("group") or "").strip()
        sector_code = str(pool.get("sector_code") or "").strip()
        if pool_type == "sector":
            raise ServiceError("v1 条件选股暂不支持板块成分池（板块接口可用性与覆盖范围待确认）")
        if pool_type not in {"watchlist", "watchlist_group", "custom"}:
            raise ServiceError("pool.type 仅支持 watchlist、watchlist_group 或 custom（v1 不提供全市场池）")
        if pool_type == "watchlist_group":
            if not group:
                raise ServiceError("自选分组池需提供 group")
        else:
            group = ""
        return {"type": pool_type, "group": group, "sector_code": sector_code}

    # -------------------------------------------------------------------- run
    def _resolve_candidates(
        self, pool: dict[str, Any], export: dict[str, Any] | None = None
    ) -> tuple[list[str], dict[str, dict[str, Any]], str]:
        pool_type = pool["type"]
        if pool_type in {"watchlist", "watchlist_group"}:
            exported = export if export is not None else self.watchlist.export_data()
            symbols = [str(item) for item in (exported.get("symbols") or []) if isinstance(item, str)]
            meta_raw = exported.get("meta") if isinstance(exported.get("meta"), dict) else {}
            meta = {
                symbol: (meta_raw.get(symbol) if isinstance(meta_raw.get(symbol), dict) else {})
                for symbol in symbols
            }
            if pool_type == "watchlist":
                return symbols, meta, f"全部自选（{len(symbols)} 只）"
            group = pool.get("group") or ""
            target = [
                symbol
                for symbol in symbols
                if str((meta.get(symbol) or {}).get("group") or "默认分组") == group
            ]
            if not target:
                raise ServiceError(f"自选分组不存在或为空：{group}")
            return target, meta, f"自选分组：{group}（{len(target)} 只）"
        custom = self._load_pool()
        symbols = list(custom["symbols"])
        if not symbols:
            raise ServiceError("手动关注池为空，请先在「条件选股」中添加关注池标的")
        return symbols, {}, f"手动关注池（{len(symbols)} 只）"

    def run(self, payload: Any) -> dict[str, Any]:
        raw = _to_dict(payload)
        pool = self._normalize_pool(raw.get("pool"))
        conditions = self._normalize_conditions(raw.get("conditions"))
        sort = self._normalize_sort(raw.get("sort"))
        limit_n = self._normalize_limit(raw.get("limit", DEFAULT_LIMIT))
        generated_at = iso_now()
        export = self.watchlist.export_data() if pool["type"] in {"watchlist", "watchlist_group"} else None
        symbols, meta, pool_label = self._resolve_candidates(pool, export)

        payload_used: dict[str, Any] | None = None
        quote_items: dict[str, dict[str, Any]] = {}
        skipped: list[dict[str, Any]] = []
        try:
            if symbols:
                payload_used = self.situation.watchlist_payload(symbols, meta)
                for item in payload_used.get("items") or []:
                    symbol = str(item.get("symbol") or "")
                    if symbol:
                        quote_items[symbol] = item
        except Exception as exc:  # noqa: BLE001
            raise ServiceError(f"行情快照获取失败：{_err(exc)}") from exc

        fields_used = {cond["field"] for cond in conditions}
        sort_field = sort["field"]
        matched: list[dict[str, Any]] = []
        evaluated_count = 0
        for symbol in symbols:
            item = quote_items.get(symbol)
            inst = get_raw_instrument(symbol) or guess_instrument(symbol) or {}
            name = str((item or {}).get("name") or inst.get("name") or symbol)
            if not item:
                skipped.append({"symbol": symbol, "name": name, "reason": "未获取到行情快照"})
                continue
            missing_field: str | None = None
            actual_values: dict[str, float] = {}
            for field_key in fields_used:
                value = _num(item.get(field_key))
                if value is None:
                    missing_field = field_key
                    break
                actual_values[field_key] = value
            if missing_field is not None:
                field_label = str((FIELD_MAP.get(missing_field) or {}).get("label") or missing_field)
                skipped.append(
                    {
                        "symbol": symbol,
                        "name": name,
                        "field": missing_field,
                        "reason": f"字段缺失：{field_label}（{missing_field}），不默认命中",
                    }
                )
                continue
            sort_actual = _num(item.get(sort_field))
            if sort_field not in actual_values and sort_actual is not None:
                actual_values[sort_field] = sort_actual
            evaluated_count += 1
            hit = True
            reasons: list[dict[str, Any]] = []
            for cond in conditions:
                field_key = cond["field"]
                actual = actual_values[field_key]
                op = cond["op"]
                value = cond["value"]
                value2 = cond["value2"]
                if op == ">" and not (actual > value):
                    hit = False
                elif op == ">=" and not (actual >= value):
                    hit = False
                elif op == "<" and not (actual < value):
                    hit = False
                elif op == "<=" and not (actual <= value):
                    hit = False
                elif op == "between" and not (value <= actual <= (value2 if value2 is not None else value)):
                    hit = False
                if not hit:
                    break
                reasons.append(
                    {
                        "field": field_key,
                        "label": (FIELD_MAP.get(field_key) or {}).get("label", field_key),
                        "op": op,
                        "value": value,
                        "value2": value2,
                        "actual": actual,
                        "text": _condition_text(field_key, op, value, value2 if value2 is not None else value, actual),
                    }
                )
            if not hit:
                continue
            field_values = {key: actual_values[key] for key in sorted(actual_values)}
            matched.append(
                {
                    "symbol": symbol,
                    "code": item.get("code") or inst.get("code") or symbol.split(".")[-1],
                    "name": name,
                    "type": item.get("type") or inst.get("type") or "stock",
                    "exchange": item.get("exchange") or inst.get("exchange") or "",
                    "asset_class": item.get("asset_class") or inst.get("asset_class") or "",
                    "currency": item.get("currency") or inst.get("currency") or "CNY",
                    "group": item.get("group") or (meta.get(symbol) or {}).get("group") or ("默认分组" if pool["type"] != "custom" else ""),
                    "note": item.get("note") or "",
                    "tags": item.get("tags") or [],
                    "price": item.get("price"),
                    "pct_chg": item.get("pct_chg"),
                    "fields": field_values,
                    "hit_reasons": reasons,
                    "trade_date": (item.get("date") or (payload_used or {}).get("trade_date")),
                    "source": item.get("source") or (payload_used or {}).get("source"),
                    "source_label": item.get("source_label") or (payload_used or {}).get("source_label"),
                    "is_demo": bool(item.get("is_demo", (payload_used or {}).get("is_demo"))),
                    "stale": bool((payload_used or {}).get("stale")),
                }
            )

        def sort_value(row: dict[str, Any]) -> float | None:
            value = row["fields"].get(sort_field)
            return _num(value)

        present = [row for row in matched if sort_value(row) is not None]
        missing = [row for row in matched if sort_value(row) is None]
        present.sort(key=lambda row: sort_value(row) or 0.0, reverse=(sort["order"] == "desc"))
        # Market order (not fuzzy): values were computed; missing sort values always last.
        matched_sorted = present + missing
        matched_count = len(matched_sorted)
        limited = matched_sorted[:limit_n]

        source = str((payload_used or {}).get("source") or "none")
        source_label = str((payload_used or {}).get("source_label") or "未获取到行情数据")
        is_demo = bool((payload_used or {}).get("is_demo"))
        stale = bool((payload_used or {}).get("stale"))
        trade_date = str((payload_used or {}).get("trade_date") or "")
        as_of = str((payload_used or {}).get("as_of") or generated_at)
        coverage_note = (
            f"本次仅评估候选池「{pool_label}」中的 {len(symbols)} 只标的（实际评估 {evaluated_count} 只，跳过 {len(skipped)} 只）；"
            "不覆盖全市场，缺失字段/无行情的标的进入 skipped，不代表其不符合条件。"
        )
        caveats = [
            "筛选结果仅表示命中你设定的条件，是研究线索而非推荐，不构成买卖建议；未做历史收益外推。",
            coverage_note,
            "行情快照为生成时数据，可能延迟或回退缓存/演示数据；演示数据只用于流程验证。",
            "字段缺失（如部分 ETF/港股的 PE、部分快照的量比）不会默认命中，会列入 skipped。",
            "v1 未包含技术指标、基本面财务、资金流与涨跌停状态等 P1 字段；候选池范围决定结果，不代表全市场统计。",
        ]
        if is_demo:
            caveats.append("含演示数据：对应行来源为演示数据，仅用于界面演示与流程验证。")
        data_meta = {
            "source": source,
            "source_label": source_label,
            "is_demo": is_demo,
            "stale": stale,
            "as_of": as_of,
            "trade_date": trade_date,
            "pool_type": pool["type"],
            "pool_label": pool_label,
            "coverage_note": coverage_note,
            "candidate_count": len(symbols),
            "evaluated_count": evaluated_count,
            "matched_count": matched_count,
            "skipped_count": len(skipped),
        }
        return {
            "generated_at": generated_at,
            "pool": pool,
            "pool_label": pool_label,
            "conditions": conditions,
            "sort": sort,
            "limit": limit_n,
            "candidate_count": len(symbols),
            "evaluated_count": evaluated_count,
            "matched_count": matched_count,
            "skipped": skipped,
            "items": limited,
            "coverage_note": coverage_note,
            "caveats": caveats,
            "data_meta": data_meta,
            "source": source,
            "source_label": source_label,
            "is_demo": is_demo,
            "stale": stale,
            "as_of": as_of,
            "trade_date": trade_date,
        }

    # ---------------------------------------------------------- backup helpers
    def export_data(self) -> dict[str, Any]:
        return {
            "pool": {"symbols": list(self._load_pool()["symbols"])},
            "presets": copy.deepcopy(self._load_presets()["presets"]),
        }

    def import_data(self, raw: Any, mode: str = "merge") -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        if not isinstance(raw, dict):
            return {
                "imported": {"pool": 0, "presets": 0},
                "skipped": [{"item": "screener", "reason": "结构无效"}],
                "total_pool": len(self._load_pool()["symbols"]),
                "total_presets": len(self._load_presets()["presets"]),
            }
        skipped: list[dict[str, str]] = []
        raw_pool = raw.get("pool") if isinstance(raw.get("pool"), dict) else {}
        raw_symbols = raw_pool.get("symbols") if isinstance(raw_pool.get("symbols"), list) else []
        # --- pool
        with self._lock:
            pool_data = self._load_pool()
            current = [] if mode == "replace" else list(pool_data["symbols"])
            base_pool = list(current)
            for item in raw_symbols[:300]:
                symbol = str(item or "").strip()
                if not symbol:
                    continue
                if not (get_raw_instrument(symbol) or guess_instrument(symbol)):
                    skipped.append({"item": symbol, "reason": "关注池：未识别的标的"})
                    continue
                if symbol in current:
                    continue
                if len(current) >= MAX_POOL:
                    skipped.append({"item": symbol, "reason": f"关注池已达上限 {MAX_POOL} 只"})
                    continue
                current.append(symbol)
            if mode == "replace" and raw_symbols and not current:
                current = base_pool
                skipped.append({"item": "screener.pool", "reason": "替换列表全部无效，已保留原关注池"})
            pool_data = {"version": 1, "symbols": current, "updated_at": iso_now()}
            write_json(self.pool_path, pool_data)
            imported_pool = len([s for s in current if s not in base_pool]) if mode == "merge" else len(current)

        # --- presets
        raw_presets = raw.get("presets") if isinstance(raw.get("presets"), list) else []
        with self._lock:
            preset_data = self._load_presets()
            base_presets = [] if mode == "replace" else list(preset_data["presets"])
            existing_ids = {item.get("id") for item in base_presets}
            validated: list[dict[str, Any]] = []
            now = iso_now()
            for index, item in enumerate(raw_presets[:MAX_PRESETS + 5]):
                if not isinstance(item, dict):
                    skipped.append({"item": f"preset#{index + 1}", "reason": "方案需为对象"})
                    continue
                label = str(item.get("name") or f"preset#{index + 1}")[:60]
                try:
                    name = str(item.get("name") or "").strip()
                    if not name:
                        raise ServiceError("方案名称不能为空")
                    if len(name) > 40:
                        raise ServiceError("方案名称不能超过 40 个字符")
                    note = str(item.get("note") or "").strip()
                    if len(note) > 300:
                        raise ServiceError("方案备注不能超过 300 个字符")
                    pool = self._normalize_pool(item.get("pool"))
                    conditions = self._normalize_conditions(item.get("conditions"))
                    sort = self._normalize_sort(item.get("sort"))
                    limit_n = self._normalize_limit(item.get("limit", DEFAULT_LIMIT))
                    if pool["type"] in {"watchlist", "watchlist_group"}:
                        self._resolve_candidates(pool, self.watchlist.export_data())
                except ServiceError as exc:
                    skipped.append({"item": label, "reason": str(exc)})
                    continue
                if len(base_presets) + len(validated) >= MAX_PRESETS:
                    skipped.append({"item": label, "reason": f"筛选方案已达上限 {MAX_PRESETS} 个"})
                    continue
                candidate_id = str(item.get("id") or "").strip()
                preset_id = (
                    candidate_id
                    if PRESET_ID_RE.fullmatch(candidate_id) and candidate_id not in existing_ids
                    else f"preset_{uuid.uuid4().hex[:10]}"
                )
                existing_ids.add(preset_id)
                created = item.get("created_at")
                created_at = str(created) if isinstance(created, str) and created.strip() else now
                validated.append(
                    {
                        "id": preset_id,
                        "name": name,
                        "note": note,
                        "pool": pool,
                        "conditions": conditions,
                        "sort": sort,
                        "limit": limit_n,
                        "created_at": created_at[:40],
                        "updated_at": now,
                    }
                )
            if mode == "replace" and raw_presets and not validated:
                result_presets = base_presets
                skipped.append({"item": "screener.presets", "reason": "替换列表全部无效，已保留原方案"})
            else:
                result_presets = validated if mode == "replace" else base_presets + validated
                preset_data = {"version": 1, "updated_at": now, "presets": result_presets}
                write_json(self.presets_path, preset_data)
            total_presets = len(result_presets)
        return {
            "imported": {"pool": imported_pool, "presets": len(validated)},
            "skipped": skipped,
            "total_pool": len(pool_data["symbols"]),
            "total_presets": total_presets,
        }

    # ---------------------------------------------------------------- presets
    def _load_presets(self) -> dict[str, Any]:
        raw = read_json(self.presets_path, {})
        if not isinstance(raw, dict):
            raw = {}
        presets = raw.get("presets") if isinstance(raw.get("presets"), list) else []
        clean = [copy.deepcopy(item) for item in presets if isinstance(item, dict) and item.get("id")]
        return {"version": 1, "updated_at": str(raw.get("updated_at") or ""), "presets": clean}

    def list_presets(self) -> dict[str, Any]:
        data = self._load_presets()
        return {"presets": data["presets"], "total": len(data["presets"]), "updated_at": data["updated_at"], "max": MAX_PRESETS}

    def save_preset(self, payload: Any) -> dict[str, Any]:
        raw = _to_dict(payload)
        name = str(raw.get("name") or "").strip()
        if not name:
            raise ServiceError("方案名称不能为空")
        if len(name) > 40:
            raise ServiceError("方案名称不能超过 40 个字符")
        note = str(raw.get("note") or "").strip()
        if len(note) > 300:
            raise ServiceError("方案备注不能超过 300 个字符")
        pool = self._normalize_pool(raw.get("pool"))
        conditions = self._normalize_conditions(raw.get("conditions"))
        sort = self._normalize_sort(raw.get("sort"))
        limit_n = self._normalize_limit(raw.get("limit", DEFAULT_LIMIT))
        # Validate candidate pool shape without requiring data to be available now.
        if pool["type"] in {"watchlist", "watchlist_group"}:
            try:
                self._resolve_candidates(pool, self.watchlist.export_data())
            except ServiceError:
                if pool["type"] == "watchlist_group":
                    # Group might be created later; only verify format/name exists now? Keep strict.
                    raise
        now = iso_now()
        with self._lock:
            data = self._load_presets()
            if len(data["presets"]) >= MAX_PRESETS:
                raise ServiceError(f"最多保存 {MAX_PRESETS} 个筛选方案，请先删除不用的方案")
            preset = {
                "id": f"preset_{uuid.uuid4().hex[:10]}",
                "name": name,
                "note": note,
                "pool": pool,
                "conditions": conditions,
                "sort": sort,
                "limit": limit_n,
                "created_at": now,
                "updated_at": now,
            }
            data["presets"].append(preset)
            data["updated_at"] = now
            write_json(self.presets_path, data)
            return {"ok": True, "preset": copy.deepcopy(preset), "total": len(data["presets"])}

    def delete_preset(self, preset_id: str) -> dict[str, Any]:
        if not PRESET_ID_RE.fullmatch(str(preset_id or "")):
            raise NotFoundError(f"未找到筛选方案：{preset_id}")
        with self._lock:
            data = self._load_presets()
            index = next((i for i, item in enumerate(data["presets"]) if item.get("id") == preset_id), None)
            if index is None:
                raise NotFoundError(f"未找到筛选方案：{preset_id}")
            removed = data["presets"].pop(index)
            data["updated_at"] = iso_now()
            write_json(self.presets_path, data)
            return {"ok": True, "id": removed.get("id"), "deleted": True}
