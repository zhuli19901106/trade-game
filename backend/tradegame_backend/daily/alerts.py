"""Watchlist alert rules, evaluation, cooldown and local trigger log (Phase 4 M2).

Read-only research helper. Rules, settings and logs live under ``data/daily/``;
nothing is sent anywhere and no orders are ever placed. Every trigger states
"rule triggered, worth a look" and records the snapshot/provenance used.
"""

from __future__ import annotations

import copy
import math
import re
import threading
import uuid
from datetime import datetime
from typing import Any

from ..catalog import get_raw_instrument, guess_instrument
from ..config import Settings
from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from ..realtime import get_market_status, now_shanghai
from .store import read_json, write_json

MAX_LOG_ITEMS = 1000
DEFAULT_COOLDOWN_MINUTES = 60
RULE_ID_RE = re.compile(r"^rule_[a-z0-9]{6,}$")

RULE_TYPE_DEFS: list[dict[str, Any]] = [
    {
        "type": "price_above",
        "label": "价格 ≥ 阈值（上穿提示）",
        "field": "price",
        "param_label": "价格阈值",
        "unit": "元 / 港元",
        "min": 0.001,
        "max": 1000000.0,
        "step": 0.01,
        "needs_value": True,
        "description": "最新价大于等于阈值时触发；港股价格单位为港元。",
    },
    {
        "type": "price_below",
        "label": "价格 ≤ 阈值（下破提示）",
        "field": "price",
        "param_label": "价格阈值",
        "unit": "元 / 港元",
        "min": 0.001,
        "max": 1000000.0,
        "step": 0.01,
        "needs_value": True,
        "description": "最新价小于等于阈值时触发；港股价格单位为港元。",
    },
    {
        "type": "pct_change_up",
        "label": "涨幅 ≥ 阈值",
        "field": "pct_chg",
        "param_label": "涨幅阈值",
        "unit": "%",
        "min": 0.1,
        "max": 100.0,
        "step": 0.1,
        "needs_value": True,
        "description": "当日涨跌幅（百分点）大于等于阈值时触发。",
    },
    {
        "type": "pct_change_down",
        "label": "跌幅 ≥ 阈值",
        "field": "pct_chg",
        "param_label": "跌幅阈值",
        "unit": "%",
        "min": 0.1,
        "max": 100.0,
        "step": 0.1,
        "needs_value": True,
        "description": "当日跌幅达到阈值（涨跌幅 ≤ −阈值）时触发。",
    },
    {
        "type": "amplitude_above",
        "label": "振幅 ≥ 阈值",
        "field": "amplitude",
        "param_label": "振幅阈值",
        "unit": "%",
        "min": 0.1,
        "max": 100.0,
        "step": 0.1,
        "needs_value": True,
        "description": "当日振幅达到阈值时触发；若快照缺少振幅字段，评估会跳过并说明，不伪造。",
    },
    {
        "type": "volume_ratio_above",
        "label": "量比 ≥ 阈值",
        "field": "volume_ratio",
        "param_label": "量比阈值",
        "unit": "倍",
        "min": 0.1,
        "max": 100.0,
        "step": 0.1,
        "needs_value": True,
        "description": "量比达到阈值时触发；若快照缺少量比字段，评估会跳过并说明，不伪造。",
    },
    {
        "type": "new_announcement",
        "label": "自选新公告",
        "field": "announcements",
        "param_label": None,
        "unit": "",
        "min": None,
        "max": None,
        "step": None,
        "needs_value": False,
        "description": "作用域内 A 股股票出现新公告时提示（与上次评估已见公告 ID 去重；首次评估建立基线不触发；冷却至少 60 分钟）。",
    },
    {
        "type": "news_keyword",
        "label": "快讯命中自选关键词",
        "field": "news",
        "param_label": None,
        "unit": "",
        "min": None,
        "max": None,
        "step": None,
        "needs_value": False,
        "description": "7×24 快讯标题/摘要/标签命中作用域内标的名称或代码时提示（仅关键词匹配、可能不完整；首次评估建立基线；冷却至少 5 分钟）。",
    },
]

_RULE_TYPE_MAP = {item["type"]: item for item in RULE_TYPE_DEFS}
_NUMERIC_TYPES = {key for key, item in _RULE_TYPE_MAP.items() if item["needs_value"]}
_QUOTE_RULE_TYPES = {
    "price_above",
    "price_below",
    "pct_change_up",
    "pct_change_down",
    "amplitude_above",
    "volume_ratio_above",
}


def _err(exc: Exception, limit: int = 140) -> str:
    message = str(exc).strip() or exc.__class__.__name__
    return message[:limit]


def _payload_to_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return dict(payload)
    if hasattr(payload, "model_dump"):
        try:
            return dict(payload.model_dump())
        except Exception:  # noqa: BLE001
            pass
    return {
        key: getattr(payload, key)
        for key in ("name", "enabled", "scope", "type", "params", "cooldown_minutes", "note", "desktop_notify")
        if hasattr(payload, key)
    }


def _provided_fields(payload: Any) -> set[str]:
    if isinstance(payload, dict):
        return set(payload.keys())
    fields = getattr(payload, "model_fields_set", None)
    if fields is not None:
        return set(fields)
    return set(_payload_to_dict(payload).keys())


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or value is None:
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(result):
        return None
    return result


def _local_date(iso_text: Any) -> str | None:
    raw = str(iso_text or "").strip()
    if not raw:
        return None
    try:
        parsed = datetime.fromisoformat(raw)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=now_shanghai().tzinfo)
        return parsed.astimezone(now_shanghai().tzinfo).date().isoformat()
    except ValueError:
        return raw[:10] if len(raw) >= 10 else None


class AlertService:
    """Local alert rules, evaluation, cooldown and trigger log."""

    def __init__(self, settings: Settings, situation, watchlist) -> None:
        self.settings = settings
        self.situation = situation
        self.watchlist = watchlist
        self._lock = threading.Lock()

    # ------------------------------------------------------------------ paths
    @property
    def alerts_path(self):
        return self.settings.daily_dir / "alerts.json"

    @property
    def log_path(self):
        return self.settings.daily_dir / "alert_log.json"

    # ---------------------------------------------------------------- storage
    def _load_store(self) -> dict[str, Any]:
        raw = read_json(self.alerts_path, {})
        if not isinstance(raw, dict):
            raw = {}
        rules_raw = raw.get("rules")
        rules = [copy.deepcopy(item) for item in rules_raw if isinstance(item, dict) and item.get("id")] if isinstance(rules_raw, list) else []
        settings_raw = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
        settings = {
            "desktop_notify": bool(settings_raw.get("desktop_notify", False)),
            "poll_seconds": 25,
        }
        return {
            "version": 1,
            "updated_at": str(raw.get("updated_at") or ""),
            "settings": settings,
            "rules": rules,
        }

    def _save_store(self, store: dict[str, Any]) -> None:
        store["version"] = 1
        store["updated_at"] = iso_now()
        write_json(self.alerts_path, store)

    def _load_log(self) -> dict[str, Any]:
        raw = read_json(self.log_path, {})
        items = raw.get("items") if isinstance(raw, dict) and isinstance(raw.get("items"), list) else []
        clean: list[dict[str, Any]] = []
        for item in items:
            if isinstance(item, dict) and item.get("id"):
                entry = copy.deepcopy(item)
                entry["read"] = bool(entry.get("read", False))
                clean.append(entry)
        return {"items": clean[:MAX_LOG_ITEMS], "updated_at": str(raw.get("updated_at") or "") if isinstance(raw, dict) else ""}

    def _save_log(self, log_state: dict[str, Any]) -> None:
        payload = {"version": 1, "updated_at": iso_now(), "items": log_state.get("items", [])[:MAX_LOG_ITEMS]}
        write_json(self.log_path, payload)

    @staticmethod
    def _public_rule(rule: dict[str, Any]) -> dict[str, Any]:
        return {key: copy.deepcopy(value) for key, value in rule.items() if not key.startswith("_")}

    def _find_rule(self, store: dict[str, Any], rule_id: str) -> int:
        if not RULE_ID_RE.fullmatch(str(rule_id or "")):
            raise NotFoundError(f"未找到预警规则：{rule_id}")
        for index, rule in enumerate(store["rules"]):
            if rule.get("id") == rule_id:
                return index
        raise NotFoundError(f"未找到预警规则：{rule_id}")

    # -------------------------------------------------------------- validation
    def _watchlist_snapshot(self) -> tuple[list[str], dict[str, dict[str, Any]], list[str]]:
        try:
            exported = self.watchlist.export_data()
        except Exception:  # noqa: BLE001
            exported = {}
        symbols = [str(item) for item in (exported.get("symbols") or []) if isinstance(item, str)]
        meta_raw = exported.get("meta") if isinstance(exported.get("meta"), dict) else {}
        meta: dict[str, dict[str, Any]] = {}
        groups: list[str] = []
        for symbol in symbols:
            entry = meta_raw.get(symbol) if isinstance(meta_raw.get(symbol), dict) else {}
            meta[symbol] = entry
            group = str(entry.get("group") or "默认分组")
            if group not in groups:
                groups.append(group)
        return symbols, meta, groups

    def _normalize_rule(
        self,
        raw: dict[str, Any],
        *,
        existing: dict[str, Any] | None = None,
        rule_id: str | None = None,
    ) -> dict[str, Any]:
        name = str(raw.get("name") or "").strip()
        if not name:
            raise ServiceError("规则名称不能为空")
        if len(name) > 40:
            raise ServiceError("规则名称不能超过 40 个字符")
        note = str(raw.get("note") or "").strip()
        if len(note) > 300:
            raise ServiceError("备注不能超过 300 个字符")
        enabled = raw.get("enabled", True)
        if not isinstance(enabled, bool):
            raise ServiceError("enabled 需为布尔值")

        rule_type = str(raw.get("type") or "").strip()
        if rule_type not in _RULE_TYPE_MAP:
            raise ServiceError(f"未知规则类型：{rule_type or '（空）'}")
        type_def = _RULE_TYPE_MAP[rule_type]

        raw_scope = raw.get("scope")
        if isinstance(raw_scope, dict):
            scope_data = raw_scope
        elif raw_scope is not None:
            scope_data = _payload_to_dict(raw_scope)
        else:
            scope_data = {}
        scope_type = str(scope_data.get("type") or "").strip()
        if scope_type not in {"symbol", "watchlist"}:
            raise ServiceError("作用域类型仅支持 symbol（指定标的）或 watchlist（自选/分组）")
        raw_symbols = scope_data.get("symbols") or []
        raw_groups = scope_data.get("groups") or []
        if not isinstance(raw_symbols, list) or not isinstance(raw_groups, list):
            raise ServiceError("作用域 symbols / groups 需为数组")
        symbols: list[str] = []
        for symbol in raw_symbols:
            value = str(symbol or "").strip()
            if value and value not in symbols:
                symbols.append(value)
        groups: list[str] = []
        for group in raw_groups:
            value = str(group or "").strip()
            if value and value not in groups:
                groups.append(value)
        if scope_type == "symbol":
            if not symbols:
                raise ServiceError("指定标的规则至少需要一个标的")
            if len(symbols) > 20:
                raise ServiceError("指定标的规则最多 20 个标的")
            for symbol in symbols:
                if not (get_raw_instrument(symbol) or guess_instrument(symbol)):
                    raise ServiceError(f"未识别的标的：{symbol}")
            groups = []
            scope = {"type": "symbol", "symbols": symbols, "groups": []}
        else:
            watch_symbols, meta, existing_groups = self._watchlist_snapshot()
            if not watch_symbols:
                raise ServiceError("自选列表为空，无法创建自选作用域规则")
            if len(groups) > 10:
                raise ServiceError("分组筛选最多 10 个分组")
            for group in groups:
                if group not in existing_groups:
                    raise ServiceError(f"分组不存在：{group}")
            target = (
                watch_symbols
                if not groups
                else [s for s in watch_symbols if str((meta.get(s) or {}).get("group") or "默认分组") in groups]
            )
            if not target:
                raise ServiceError("作用域内没有可评估的自选标的")
            symbols = []
            scope = {"type": "watchlist", "symbols": [], "groups": groups}

        raw_params = raw.get("params") if isinstance(raw.get("params"), dict) else {}
        params: dict[str, Any] = {}
        if type_def["needs_value"]:
            value = _number(raw_params.get("value"))
            if value is None:
                raise ServiceError("阈值需为有效数字")
            minimum = float(type_def["min"])
            maximum = float(type_def["max"])
            if value < minimum or value > maximum:
                raise ServiceError(f"{type_def['param_label']}需在 {minimum} 到 {maximum} 之间")
            params = {"value": value}

        raw_cooldown = raw.get("cooldown_minutes", DEFAULT_COOLDOWN_MINUTES)
        if isinstance(raw_cooldown, bool) or raw_cooldown is None:
            raise ServiceError("冷却时间需为 1–1440 分钟的整数")
        try:
            cooldown = int(raw_cooldown)
        except (TypeError, ValueError) as exc:
            raise ServiceError("冷却时间需为 1–1440 分钟的整数") from exc
        if cooldown != raw_cooldown and not (isinstance(raw_cooldown, float) and raw_cooldown.is_integer()):
            raise ServiceError("冷却时间需为 1–1440 分钟的整数")
        if cooldown < 1 or cooldown > 1440:
            raise ServiceError("冷却时间需在 1–1440 分钟之间")
        if rule_type == "new_announcement" and cooldown < 60:
            raise ServiceError("新公告规则冷却时间至少 60 分钟")
        if rule_type == "news_keyword" and cooldown < 5:
            raise ServiceError("快讯关键词规则冷却时间至少 5 分钟")

        now = iso_now()
        if existing:
            rule = copy.deepcopy(existing)
            rule.update(
                {
                    "name": name,
                    "enabled": enabled,
                    "scope": scope,
                    "type": rule_type,
                    "params": params,
                    "cooldown_minutes": cooldown,
                    "note": note,
                    "updated_at": now,
                }
            )
            semantic_changed = (
                existing.get("type") != rule_type
                or existing.get("scope") != scope
                or existing.get("params") != params
            )
            if semantic_changed:
                rule["_cooldown"] = {}
                rule.pop("_seen_announcements", None)
                rule.pop("_seen_news", None)
            rule["id"] = existing.get("id")
            return rule

        new_id = rule_id or f"rule_{uuid.uuid4().hex[:10]}"
        return {
            "id": new_id,
            "name": name,
            "enabled": enabled,
            "scope": scope,
            "type": rule_type,
            "params": params,
            "cooldown_minutes": cooldown,
            "note": note,
            "created_at": now,
            "updated_at": now,
            "last_triggered_at": None,
            "last_triggered_day": None,
        }

    # ------------------------------------------------------------------- CRUD
    def export_data(self) -> dict[str, Any]:
        store = self._load_store()
        return {
            "version": 1,
            "updated_at": store.get("updated_at") or "",
            "settings": copy.deepcopy(store["settings"]),
            "rules": [self._public_rule(rule) for rule in store["rules"]],
        }

    def import_data(self, raw: Any, mode: str = "merge") -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        if not isinstance(raw, dict) or not isinstance(raw.get("rules"), list):
            return {
                "imported": 0,
                "total_rules": len(self._load_store()["rules"]),
                "skipped": [{"item": "alerts", "reason": "结构无效（rules 需为数组）"}],
            }
        rules_raw = raw.get("rules")[:200]
        skipped: list[dict[str, str]] = []
        validated: list[dict[str, Any]] = []
        with self._lock:
            store = self._load_store()
            base_rules = [] if mode == "replace" else list(store["rules"])
            used_ids = {rule.get("id") for rule in base_rules}
            for index, item in enumerate(rules_raw):
                if not isinstance(item, dict):
                    skipped.append({"item": f"rule#{index + 1}", "reason": "规则需为对象"})
                    continue
                candidate_id = str(item.get("id") or "").strip()
                rule_id = (
                    candidate_id
                    if RULE_ID_RE.fullmatch(candidate_id) and candidate_id not in used_ids
                    else None
                )
                try:
                    rule = self._normalize_rule(dict(item), rule_id=rule_id)
                except ServiceError as exc:
                    label = str(item.get("name") or candidate_id or f"rule#{index + 1}")[:60]
                    skipped.append({"item": label, "reason": str(exc)})
                    continue
                used_ids.add(rule["id"])
                validated.append(rule)
            if mode == "replace" and rules_raw and not validated:
                # Invalid-only incoming list must not wipe existing rules.
                return {
                    "imported": 0,
                    "total_rules": len(store["rules"]),
                    "skipped": skipped,
                    "preserved": True,
                }
            if mode == "replace":
                store["rules"] = validated
            else:
                store["rules"] = base_rules + validated
            raw_settings = raw.get("settings") if isinstance(raw.get("settings"), dict) else {}
            if isinstance(raw_settings.get("desktop_notify"), bool):
                store["settings"]["desktop_notify"] = raw_settings["desktop_notify"]
            self._save_store(store)
            total_rules = len(store["rules"])
        return {"imported": len(validated), "total_rules": total_rules, "skipped": skipped}

    def list_rules(self) -> dict[str, Any]:
        store = self._load_store()
        return {
            "rules": [self._public_rule(rule) for rule in store["rules"]],
            "settings": copy.deepcopy(store["settings"]),
            "rule_types": copy.deepcopy(RULE_TYPE_DEFS),
            "updated_at": store.get("updated_at") or "",
            "note": "规则与日志仅保存在本机 data/daily/alerts.json 与 alert_log.json；仅应用运行时（页面可见且交易时段）自动评估，应用关闭后不会监控；规则触发只表示“值得看一眼”，不构成买卖建议。",
        }

    def create_rule(self, payload: Any) -> dict[str, Any]:
        raw = _payload_to_dict(payload)
        with self._lock:
            store = self._load_store()
            rule = self._normalize_rule(raw)
            store["rules"].append(rule)
            self._save_store(store)
            return {"ok": True, "rule": self._public_rule(rule)}

    def update_rule(self, rule_id: str, payload: Any) -> dict[str, Any]:
        provided = _provided_fields(payload)
        raw = _payload_to_dict(payload)
        with self._lock:
            store = self._load_store()
            index = self._find_rule(store, rule_id)
            existing = store["rules"][index]
            merged = self._public_rule(existing)
            for key in ("name", "enabled", "scope", "type", "params", "cooldown_minutes", "note"):
                if key in provided and key in raw:
                    merged[key] = raw[key]
            updated = self._normalize_rule(merged, existing=existing)
            store["rules"][index] = updated
            self._save_store(store)
            return {"ok": True, "rule": self._public_rule(updated)}

    def delete_rule(self, rule_id: str) -> dict[str, Any]:
        with self._lock:
            store = self._load_store()
            index = self._find_rule(store, rule_id)
            removed = store["rules"].pop(index)
            self._save_store(store)
            return {"ok": True, "id": removed.get("id"), "deleted": True}

    def update_settings(self, payload: Any) -> dict[str, Any]:
        raw = _payload_to_dict(payload)
        with self._lock:
            store = self._load_store()
            if "desktop_notify" in raw and raw.get("desktop_notify") is not None:
                value = raw.get("desktop_notify")
                if not isinstance(value, bool):
                    raise ServiceError("desktop_notify 需为布尔值")
                store["settings"]["desktop_notify"] = value
            self._save_store(store)
            return {"ok": True, "settings": copy.deepcopy(store["settings"])}

    # -------------------------------------------------------------- evaluation
    @staticmethod
    def _seconds_since(iso_text: str | None, now_iso: str) -> float | None:
        if not iso_text:
            return None
        try:
            last = datetime.fromisoformat(str(iso_text))
            now = datetime.fromisoformat(now_iso)
            if last.tzinfo is None:
                last = last.replace(tzinfo=now.tzinfo)
            return max(0.0, (now - last).total_seconds())
        except ValueError:
            return None

    def _evaluate_quote_condition(self, rule_type: str, value: float, item: dict[str, Any]) -> tuple[str, str, str, Any]:
        """Return (state, reason, field, value_used) with state in trigger/none/skip."""
        price = item.get("price")
        pct = item.get("pct_chg")
        amplitude = item.get("amplitude")
        volume_ratio = item.get("volume_ratio")
        if rule_type == "price_above":
            if price is None:
                return "skip", "快照缺少最新价（字段暂不可用）", "price", None
            if float(price) >= value:
                return "trigger", f"最新价 {float(price):.3f} ≥ 阈值 {value:g}", "price", price
            return "none", "", "price", price
        if rule_type == "price_below":
            if price is None:
                return "skip", "快照缺少最新价（字段暂不可用）", "price", None
            if float(price) <= value:
                return "trigger", f"最新价 {float(price):.3f} ≤ 阈值 {value:g}", "price", price
            return "none", "", "price", price
        if rule_type == "pct_change_up":
            if pct is None:
                return "skip", "快照缺少涨跌幅（字段暂不可用）", "pct_chg", None
            if float(pct) >= value:
                return "trigger", f"涨跌幅 {float(pct):+.2f}% ≥ +{value:g}%", "pct_chg", pct
            return "none", "", "pct_chg", pct
        if rule_type == "pct_change_down":
            if pct is None:
                return "skip", "快照缺少涨跌幅（字段暂不可用）", "pct_chg", None
            if float(pct) <= -value:
                return "trigger", f"涨跌幅 {float(pct):+.2f}% ≤ -{value:g}%（跌幅达到阈值）", "pct_chg", pct
            return "none", "", "pct_chg", pct
        if rule_type == "amplitude_above":
            if amplitude is None:
                return "skip", "快照缺少振幅字段（字段暂不可用，不伪造触发）", "amplitude", None
            if float(amplitude) >= value:
                return "trigger", f"振幅 {float(amplitude):.2f}% ≥ {value:g}%", "amplitude", amplitude
            return "none", "", "amplitude", amplitude
        if rule_type == "volume_ratio_above":
            if volume_ratio is None:
                return "skip", "快照缺少量比字段（字段暂不可用，不伪造触发）", "volume_ratio", None
            if float(volume_ratio) >= value:
                return "trigger", f"量比 {float(volume_ratio):.2f} ≥ {value:g}", "volume_ratio", volume_ratio
            return "none", "", "volume_ratio", volume_ratio
        return "skip", f"不支持的行情规则类型：{rule_type}", "", None

    def evaluate(self) -> dict[str, Any]:
        now_iso = iso_now()
        market_status = get_market_status()
        today = now_shanghai().date().isoformat()
        snapshot_trade_date = str(market_status.get("trade_date") or today)

        with self._lock:
            store = self._load_store()
            rules = store["rules"]
            log_state = self._load_log()
            logs = log_state["items"]
            new_logs: list[dict[str, Any]] = []
            skipped: list[dict[str, Any]] = []
            notes: list[str] = []
            stats = {"suppressed": 0}
            payloads_used: list[dict[str, Any]] = []

            if not market_status.get("is_trading"):
                notes.append(
                    f"当前市场状态为「{market_status.get('label')}」：本次按最近交易日（{snapshot_trade_date}）快照手动评估，不是实时盘中触发；应用不会在休市时自动轮询。"
                )

            watch_symbols, watch_meta, _groups = self._watchlist_snapshot()
            enabled_rules = [rule for rule in rules if rule.get("enabled")]
            evaluated_rules = 0

            def resolve_scope(rule: dict[str, Any]) -> list[str]:
                scope = rule.get("scope") or {}
                if scope.get("type") == "symbol":
                    return [str(item) for item in (scope.get("symbols") or []) if str(item)]
                groups = [str(item) for item in (scope.get("groups") or [])]
                result: list[str] = []
                for symbol in watch_symbols:
                    group = str((watch_meta.get(symbol) or {}).get("group") or "默认分组")
                    if not groups or group in groups:
                        result.append(symbol)
                return result

            needed_symbols: list[str] = []
            for rule in enabled_rules:
                for symbol in resolve_scope(rule):
                    if symbol not in needed_symbols:
                        needed_symbols.append(symbol)

            watch_payload: dict[str, Any] | None = None
            quotes: dict[str, dict[str, Any]] = {}
            if needed_symbols:
                try:
                    watch_payload = self.situation.watchlist_payload(needed_symbols, watch_meta)
                    payloads_used.append(watch_payload)
                    for item in watch_payload.get("items") or []:
                        symbol = str(item.get("symbol") or "")
                        if symbol:
                            quotes[symbol] = item
                except Exception as exc:  # noqa: BLE001
                    notes.append(f"自选行情快照暂不可用：{_err(exc)}")

            ann_cache: dict[str, Any] | None = None
            ann_error: str | None = None

            def ensure_announcements() -> list[dict[str, Any]]:
                nonlocal ann_cache, ann_error
                if ann_cache is not None:
                    return list(ann_cache.get("items") or [])
                if ann_error is not None:
                    return []
                try:
                    payload = self.situation.get_announcements(needed_symbols, page=1, page_size=20)
                    ann_cache = payload
                    payloads_used.append(payload)
                    return list(payload.get("items") or [])
                except Exception as exc:  # noqa: BLE001
                    ann_error = _err(exc)
                    return []

            news_cache: dict[str, Any] | None = None
            news_error: str | None = None

            def ensure_news() -> list[dict[str, Any]]:
                nonlocal news_cache, news_error
                if news_cache is not None:
                    return list(news_cache.get("items") or [])
                if news_error is not None:
                    return []
                try:
                    payload = self.situation.get_news(50)
                    news_cache = payload
                    payloads_used.append(payload)
                    return list(payload.get("items") or [])
                except Exception as exc:  # noqa: BLE001
                    news_error = _err(exc)
                    return []

            def symbol_name(symbol: str, item: dict[str, Any] | None = None) -> str:
                if item and item.get("name"):
                    return str(item["name"])
                inst = get_raw_instrument(symbol) or guess_instrument(symbol) or {}
                return str(inst.get("name") or symbol)

            def trigger_rule(
                rule: dict[str, Any],
                *,
                symbol: str,
                name: str,
                reason: str,
                snapshot: dict[str, Any],
                prov: dict[str, Any],
            ) -> None:
                cooldown_minutes = int(rule.get("cooldown_minutes") or DEFAULT_COOLDOWN_MINUTES)
                cooldown_state = rule.setdefault("_cooldown", {})
                elapsed = self._seconds_since(cooldown_state.get(symbol), now_iso)
                if elapsed is not None and elapsed < cooldown_minutes * 60:
                    stats["suppressed"] += 1
                    return
                entry = {
                    "id": f"log_{now_shanghai().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}",
                    "rule_id": rule.get("id"),
                    "rule_name": rule.get("name"),
                    "rule_type": rule.get("type"),
                    "symbol": symbol,
                    "name": name,
                    "triggered_at": now_iso,
                    "reason": reason,
                    "snapshot": snapshot,
                    "source": str(prov.get("source") or ""),
                    "source_label": str(prov.get("source_label") or ""),
                    "is_demo": bool(prov.get("is_demo")),
                    "stale": bool(prov.get("stale")),
                    "data_time": str(prov.get("data_time") or prov.get("trade_date") or snapshot_trade_date),
                    "trade_date": str(prov.get("trade_date") or snapshot_trade_date),
                    "read": False,
                }
                new_logs.append(entry)
                cooldown_state[symbol] = now_iso
                rule["last_triggered_at"] = now_iso
                rule["last_triggered_day"] = today

            for rule in enabled_rules:
                evaluated_rules += 1
                rule_id = rule.get("id")
                rule_name = str(rule.get("name") or "")
                rule_type = str(rule.get("type") or "")
                params = rule.get("params") if isinstance(rule.get("params"), dict) else {}
                scope_symbols = resolve_scope(rule)
                if not scope_symbols:
                    skipped.append(
                        {
                            "rule_id": rule_id,
                            "rule_name": rule_name,
                            "symbol": "",
                            "reason": "作用域内没有可评估的标的（自选为空或分组已变化）",
                        }
                    )
                    continue

                if rule_type in _QUOTE_RULE_TYPES:
                    value = _number(params.get("value"))
                    if value is None:
                        skipped.append({"rule_id": rule_id, "rule_name": rule_name, "symbol": "", "reason": "规则阈值缺失"})
                        continue
                    for symbol in scope_symbols:
                        item = quotes.get(symbol)
                        if item is None:
                            skipped.append(
                                {
                                    "rule_id": rule_id,
                                    "rule_name": rule_name,
                                    "symbol": symbol,
                                    "reason": "无行情快照（数据源不可用或标的不在快照）",
                                }
                            )
                            continue
                        state, reason, field_name, value_used = self._evaluate_quote_condition(rule_type, value, item)
                        if state == "skip":
                            skipped.append(
                                {
                                    "rule_id": rule_id,
                                    "rule_name": rule_name,
                                    "symbol": symbol,
                                    "name": symbol_name(symbol, item),
                                    "reason": reason,
                                }
                            )
                            continue
                        if state != "trigger":
                            continue
                        prov = {
                            "source": item.get("source") or (watch_payload or {}).get("source"),
                            "source_label": item.get("source_label") or (watch_payload or {}).get("source_label"),
                            "is_demo": bool(item.get("is_demo", (watch_payload or {}).get("is_demo"))),
                            "stale": bool((watch_payload or {}).get("stale")),
                            "data_time": item.get("date") or (watch_payload or {}).get("trade_date") or snapshot_trade_date,
                            "trade_date": (watch_payload or {}).get("trade_date") or snapshot_trade_date,
                        }
                        snapshot = {
                            "price": item.get("price"),
                            "pct_chg": item.get("pct_chg"),
                            "amplitude": item.get("amplitude"),
                            "volume_ratio": item.get("volume_ratio"),
                            "threshold": value,
                            "field": field_name,
                            "value_used": value_used,
                            "currency": item.get("currency") or "CNY",
                        }
                        trigger_rule(
                            rule,
                            symbol=symbol,
                            name=symbol_name(symbol, item),
                            reason=reason,
                            snapshot=snapshot,
                            prov=prov,
                        )
                    continue

                if rule_type == "new_announcement":
                    stock_codes = self.situation.stock_codes_from_symbols(scope_symbols)
                    if not stock_codes:
                        skipped.append(
                            {
                                "rule_id": rule_id,
                                "rule_name": rule_name,
                                "symbol": "",
                                "reason": "作用域内没有 A 股股票（公告规则仅支持 A 股）",
                            }
                        )
                        continue
                    ann_items = ensure_announcements()
                    if ann_error is not None:
                        skipped.append(
                            {"rule_id": rule_id, "rule_name": rule_name, "symbol": "", "reason": f"公告暂不可用：{ann_error}"}
                        )
                        continue
                    code_to_symbol = {}
                    for symbol in scope_symbols:
                        inst = get_raw_instrument(symbol) or guess_instrument(symbol) or {}
                        if inst.get("type") == "stock" and str(inst.get("code")) in stock_codes:
                            code_to_symbol[str(inst.get("code"))] = symbol
                    scoped: list[tuple[str, str, dict[str, Any]]] = []
                    for item in ann_items:
                        matched_symbol = None
                        for stock in item.get("stocks") or []:
                            if not isinstance(stock, dict):
                                continue
                            code = str(stock.get("code") or "")
                            target_symbol = code_to_symbol.get(code)
                            if target_symbol:
                                matched_symbol = target_symbol
                                break
                        if matched_symbol is None:
                            title = str(item.get("title") or "")
                            for code, symbol in code_to_symbol.items():
                                name = symbol_name(symbol)
                                if code and code in title or (name and name in title):
                                    matched_symbol = symbol
                                    break
                        if matched_symbol is None:
                            continue
                        ann_id = str(item.get("id") or item.get("title") or "")
                        if ann_id:
                            scoped.append((ann_id, matched_symbol, item))
                    current_ids = sorted({ann_id for ann_id, _symbol, _item in scoped})
                    seen = rule.get("_seen_announcements")
                    if seen is None:
                        rule["_seen_announcements"] = current_ids
                        notes.append(
                            f"规则「{rule_name}」首次评估：已建立公告基线（{len(current_ids)} 条），后续出现新公告时才会触发。"
                        )
                        continue
                    seen_set = {str(value) for value in seen} if isinstance(seen, list) else set()
                    new_items = [(ann_id, symbol, item) for ann_id, symbol, item in scoped if ann_id not in seen_set]
                    for ann_id, symbol, item in new_items:
                        prov_payload = ann_cache or {}
                        prov = {
                            "source": prov_payload.get("source"),
                            "source_label": prov_payload.get("source_label"),
                            "is_demo": bool(prov_payload.get("is_demo")),
                            "stale": bool(prov_payload.get("stale")),
                            "data_time": item.get("published_at") or prov_payload.get("trade_date") or snapshot_trade_date,
                            "trade_date": prov_payload.get("trade_date") or snapshot_trade_date,
                        }
                        snapshot = {
                            "announcement_id": ann_id,
                            "title": item.get("title"),
                            "category": item.get("category"),
                            "importance": item.get("importance"),
                            "importance_reason": item.get("importance_reason"),
                            "published_at": item.get("published_at"),
                        }
                        trigger_rule(
                            rule,
                            symbol=symbol,
                            name=symbol_name(symbol),
                            reason=f"自选新公告：{item.get('title') or ann_id}",
                            snapshot=snapshot,
                            prov=prov,
                        )
                    rule["_seen_announcements"] = sorted(seen_set | set(current_ids))[:300]
                    continue

                if rule_type == "news_keyword":
                    feed_items = ensure_news()
                    if news_error is not None:
                        skipped.append(
                            {"rule_id": rule_id, "rule_name": rule_name, "symbol": "", "reason": f"快讯暂不可用：{news_error}"}
                        )
                        continue
                    keyword_map: dict[str, list[str]] = {}
                    for symbol in scope_symbols:
                        inst = get_raw_instrument(symbol) or guess_instrument(symbol) or {}
                        words = []
                        name = str(inst.get("name") or "").strip()
                        code = str(inst.get("code") or "").strip()
                        if name:
                            words.append(name.lower())
                        if code:
                            words.append(code.lower())
                        keyword_map[symbol] = words
                    matches: list[tuple[str, str, dict[str, Any]]] = []
                    for item in feed_items:
                        text = " ".join(
                            [
                                str(item.get("title") or ""),
                                str(item.get("summary") or ""),
                                " ".join(str(tag) for tag in (item.get("tags") or [])),
                            ]
                        ).lower()
                        for symbol in scope_symbols:
                            if any(word and word in text for word in keyword_map.get(symbol, [])):
                                news_id = str(item.get("id") or item.get("title") or "")
                                if news_id:
                                    matches.append((news_id, symbol, item))
                                break
                    current_ids = sorted({news_id for news_id, _symbol, _item in matches})
                    seen = rule.get("_seen_news")
                    if seen is None:
                        rule["_seen_news"] = current_ids[:300]
                        notes.append(
                            f"规则「{rule_name}」首次评估：已建立快讯基线（匹配 {len(current_ids)} 条），后续出现新快讯时才会触发。"
                        )
                        continue
                    seen_set = {str(value) for value in seen} if isinstance(seen, list) else set()
                    for news_id, symbol, item in matches:
                        if news_id in seen_set:
                            continue
                        prov_payload = news_cache or {}
                        prov = {
                            "source": prov_payload.get("source"),
                            "source_label": prov_payload.get("source_label"),
                            "is_demo": bool(prov_payload.get("is_demo")),
                            "stale": bool(prov_payload.get("stale")),
                            "data_time": item.get("published_at") or snapshot_trade_date,
                            "trade_date": prov_payload.get("trade_date") or snapshot_trade_date,
                        }
                        snapshot = {
                            "news_id": news_id,
                            "title": item.get("title"),
                            "summary": item.get("summary"),
                            "published_at": item.get("published_at"),
                            "tags": item.get("tags") or [],
                        }
                        trigger_rule(
                            rule,
                            symbol=symbol,
                            name=symbol_name(symbol),
                            reason=f"快讯关键词命中：{item.get('title') or news_id}",
                            snapshot=snapshot,
                            prov=prov,
                        )
                    rule["_seen_news"] = sorted(seen_set | set(current_ids))[:300]
                    continue

                skipped.append(
                    {"rule_id": rule_id, "rule_name": rule_name, "symbol": "", "reason": f"未知规则类型：{rule_type}"}
                )

            # Persist rule state (cooldown, baselines, last_triggered) even when no new logs.
            self._save_store(store)
            if new_logs:
                logs = list(reversed(new_logs)) + logs
                logs = logs[:MAX_LOG_ITEMS]
                log_state["items"] = logs
                self._save_log(log_state)
            self._save_log(log_state) if not new_logs and not self.log_path.exists() else None

            sources: list[str] = []
            labels: list[str] = []
            is_demo = False
            stale = False
            as_of = ""
            trade_dates: list[str] = []
            for payload in payloads_used:
                source = str(payload.get("source") or "")
                label = str(payload.get("source_label") or "")
                if source and source not in sources:
                    sources.append(source)
                if label and label not in labels:
                    labels.append(label)
                if payload.get("is_demo"):
                    is_demo = True
                if payload.get("stale"):
                    stale = True
                if payload.get("as_of") and str(payload["as_of"]) > as_of:
                    as_of = str(payload["as_of"])
                if payload.get("trade_date"):
                    trade_dates.append(str(payload["trade_date"]))
            if not payloads_used:
                source = "none"
                source_label = "未请求行情数据"
                as_of = now_iso
            else:
                source = sources[0] if len(sources) == 1 else ("mixed" if sources else "none")
                source_label = " / ".join(labels) if labels else "暂无可用数据"

            unread_count = sum(1 for item in logs if not item.get("read"))
            today_trigger_count = sum(1 for item in logs if _local_date(item.get("triggered_at")) == today)
            data_meta = {
                "source": source,
                "source_label": source_label,
                "is_demo": is_demo,
                "stale": stale,
                "as_of": as_of or now_iso,
                "trade_date": max(trade_dates) if trade_dates else snapshot_trade_date,
                "market_status": market_status.get("label"),
                "is_trading": bool(market_status.get("is_trading")),
            }
            return {
                "evaluated_at": now_iso,
                "market_status": market_status,
                "trade_date": snapshot_trade_date,
                "rules_total": len(rules),
                "rules_enabled": len(enabled_rules),
                "evaluated_rules": evaluated_rules,
                "triggers": new_logs,
                "suppressed_cooldown": stats["suppressed"],
                "skipped": skipped,
                "notes": notes,
                "data_meta": data_meta,
                "unread_count": unread_count,
                "today_trigger_count": today_trigger_count,
                "log_total": len(logs),
                "source": source,
                "source_label": source_label,
                "is_demo": is_demo,
                "stale": stale,
                "as_of": data_meta["as_of"],
            }

    # -------------------------------------------------------------------- logs
    def list_log(self, limit: int = 100, rule_id: str | None = None) -> dict[str, Any]:
        try:
            limit_n = max(1, min(int(limit or 100), MAX_LOG_ITEMS))
        except (TypeError, ValueError):
            limit_n = 100
        log_state = self._load_log()
        items = log_state["items"]
        all_total = len(items)
        if rule_id:
            filtered = [item for item in items if item.get("rule_id") == rule_id]
        else:
            filtered = items
        today = now_shanghai().date().isoformat()
        return {
            "items": copy.deepcopy(filtered[:limit_n]),
            "total": len(filtered),
            "all_total": all_total,
            "limit": limit_n,
            "rule_id": rule_id,
            "unread_count": sum(1 for item in items if not item.get("read")),
            "today_trigger_count": sum(1 for item in items if _local_date(item.get("triggered_at")) == today),
            "updated_at": log_state.get("updated_at") or "",
            "note": "触发日志只表示你设置的规则被满足，值得进一步研究；不构成买卖建议或价格预测。",
        }

    def mark_log_read(self) -> dict[str, Any]:
        with self._lock:
            log_state = self._load_log()
            marked = 0
            for item in log_state["items"]:
                if not item.get("read"):
                    item["read"] = True
                    marked += 1
            if marked:
                self._save_log(log_state)
            return {"ok": True, "marked": marked, "unread_count": 0}

    def clear_log(self) -> dict[str, Any]:
        with self._lock:
            log_state = self._load_log()
            cleared = len(log_state["items"])
            log_state["items"] = []
            self._save_log(log_state)
            return {"ok": True, "cleared": cleared, "items": [], "unread_count": 0, "today_trigger_count": 0}

    def status(self) -> dict[str, Any]:
        store = self._load_store()
        log_state = self._load_log()
        today = now_shanghai().date().isoformat()
        items = log_state["items"]
        rules = store["rules"]
        return {
            "unread_count": sum(1 for item in items if not item.get("read")),
            "today_trigger_count": sum(1 for item in items if _local_date(item.get("triggered_at")) == today),
            "total_rules": len(rules),
            "enabled_rules": sum(1 for rule in rules if rule.get("enabled")),
            "desktop_notify": bool(store["settings"].get("desktop_notify", False)),
            "market_status": get_market_status(),
            "updated_at": iso_now(),
        }
