"""Local decision / research journal and rule-based reflection tips (S4-006, Phase 4 M4).

Strictly a read-only personal learning log stored as JSONL under
``data/daily/journal.jsonl``. It never records real money, holdings or broker
transactions, never talks to a broker and never scores or ranks the user.
Reflection tips are deterministic, transparent keyword/count rules.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import uuid
from datetime import date as date_cls
from typing import Any

from ..config import Settings
from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from ..realtime import now_shanghai
from .store import write_text

JOURNAL_ID_RE = re.compile(r"^jrn_[a-z0-9]{6,}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
KINDS = ("note", "trade_review", "decision")
KIND_LABELS = {"note": "笔记 / 反思", "trade_review": "交易复盘", "decision": "决策记录"}
MAX_TITLE = 80
MAX_BODY = 10000
MAX_TAGS = 12
MAX_TAG_LEN = 20

EXIT_PLAN_KEYWORDS = ("止损", "止盈", "退出条件", "卖出条件", "离场条件")

TIP_RULES: list[dict[str, str]] = [
    {
        "rule": "chasing_streak",
        "label": "连续「追涨」标签",
        "basis": "按日期排序后连续 3 条及以上记录的标签包含“追涨”。",
    },
    {
        "rule": "high_emotion_no_reason",
        "label": "高情绪但理由不足",
        "basis": "类型为决策记录 / 交易复盘、情绪评分 5、正文去掉空白后少于 10 字。",
    },
    {
        "rule": "plan_not_followed",
        "label": "未按计划记录偏多",
        "basis": "标记了“是否按计划”的记录中，“否”达到 2 条及以上（仅计数，不评分）。",
    },
    {
        "rule": "missing_exit_plan",
        "label": "未提及退出条件",
        "basis": "决策记录 / 交易复盘的标题、正文与标签均未出现“止损 / 止盈 / 退出条件 / 卖出条件 / 离场条件”。",
    },
    {
        "rule": "frequent_edits",
        "label": "反复修改同一记录",
        "basis": "单条记录被修改 3 次及以上（仅计数修改次数，不评价修改内容）。",
    },
]


def _parse_date(value: Any, *, field: str = "date", allow_empty: bool = False) -> str:
    text = str(value or "").strip()
    if not text and allow_empty:
        return now_shanghai().date().isoformat()
    if not DATE_RE.fullmatch(text):
        raise ServiceError(f"{field} 格式应为 YYYY-MM-DD")
    try:
        parsed = date_cls.fromisoformat(text)
    except ValueError as exc:
        raise ServiceError(f"{field} 不是有效日期：{text}") from exc
    if parsed > now_shanghai().date():
        raise ServiceError(f"{field} 不能晚于今天")
    return parsed.isoformat()


def _normalize_tags(raw: Any) -> list[str]:
    if raw is None:
        return []
    if isinstance(raw, str):
        raw_items = re.split(r"[,，;；\s]+", raw)
    elif isinstance(raw, (list, tuple)):
        if any(not isinstance(item, str) for item in raw):
            raise ServiceError("tags 需为字符串数组")
        raw_items = list(raw)
    else:
        raise ServiceError("tags 需为字符串数组")
    tags: list[str] = []
    for item in raw_items:
        value = re.sub(r"\s+", " ", str(item or "")).strip().lstrip("#")
        if not value:
            continue
        if len(value) > MAX_TAG_LEN:
            raise ServiceError(f"单个标签不能超过 {MAX_TAG_LEN} 个字符")
        if value not in tags:
            tags.append(value)
    if len(tags) > MAX_TAGS:
        raise ServiceError(f"标签最多 {MAX_TAGS} 个")
    return tags


def _normalize_emotion(raw: Any) -> int | None:
    if raw is None or raw == "":
        return None
    if isinstance(raw, bool):
        raise ServiceError("情绪评分需为 1–5 的整数或留空")
    if isinstance(raw, float) and not raw.is_integer():
        raise ServiceError("情绪评分需为 1–5 的整数或留空")
    try:
        value = int(raw)
    except (TypeError, ValueError) as exc:
        raise ServiceError("情绪评分需为 1–5 的整数或留空") from exc
    if value < 1 or value > 5:
        raise ServiceError("情绪评分需为 1–5 的整数或留空")
    return value


def _normalize_followed(raw: Any) -> bool | None:
    if raw is None or raw == "":
        return None
    if not isinstance(raw, bool):
        raise ServiceError("followed_plan 需为 true、false 或留空")
    return raw


def _payload_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return dict(payload)
    if hasattr(payload, "model_dump"):
        try:
            return dict(payload.model_dump())
        except Exception:  # noqa: BLE001
            pass
    return {
        key: getattr(payload, key)
        for key in ("date", "kind", "title", "body", "emotion", "followed_plan", "tags")
        if hasattr(payload, key)
    }


def _provided(payload: Any) -> set[str]:
    if isinstance(payload, dict):
        return set(payload.keys())
    fields = getattr(payload, "model_fields_set", None)
    if fields is not None:
        return set(fields)
    return set(_payload_dict(payload).keys())


def _entry_text(entry: dict[str, Any]) -> str:
    tags = " ".join(str(tag) for tag in entry.get("tags") or [])
    return " ".join([str(entry.get("title") or ""), str(entry.get("body") or ""), tags])


def _has_chasing_tag(entry: dict[str, Any]) -> bool:
    return any("追涨" in str(tag) for tag in entry.get("tags") or [])


def _brief(entry: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": entry.get("id"),
        "date": entry.get("date"),
        "kind": entry.get("kind"),
        "title": entry.get("title"),
    }


def compute_journal_tips(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Deterministic rule-based reflection tips over all journal entries.

    Never returns a score or ranking. Each tip cites the rule, transparent
    basis and the entries that triggered it so the user can verify it.
    """
    ordered = sorted(
        entries,
        key=lambda entry: (str(entry.get("date") or ""), str(entry.get("created_at") or "")),
    )
    tips: list[dict[str, Any]] = []

    def add(rule: str, title: str, message: str, hits: list[dict[str, Any]]) -> None:
        meta = next((item for item in TIP_RULES if item["rule"] == rule), {})
        tips.append(
            {
                "rule": rule,
                "title": title,
                "message": message,
                "basis": meta.get("basis", ""),
                "hit_count": len(hits),
                "entries": [_brief(entry) for entry in hits[:8]],
            }
        )

    # 1. Consecutive chasing tag streak (>= 3).
    streak: list[dict[str, Any]] = []
    best: list[dict[str, Any]] = []
    for entry in ordered:
        if _has_chasing_tag(entry):
            streak.append(entry)
            if len(streak) > len(best):
                best = list(streak)
        else:
            streak = []
    if len(best) >= 3:
        add(
            "chasing_streak",
            "连续「追涨」标签",
            f"出现连续 {len(best)} 条带「追涨」标签的记录（{best[0].get('date')} ~ {best[-1].get('date')}）。"
            "可以回看当时的记录是否主要受短期上涨吸引；这只是复盘提示，不是评判。",
            best,
        )

    # 2. Decision / trade review with extreme emotion (5) and little reason text.
    high_emotion = [
        entry
        for entry in ordered
        if entry.get("kind") in {"decision", "trade_review"}
        and entry.get("emotion") == 5
        and len(str(entry.get("body") or "").strip()) < 10
    ]
    if high_emotion:
        add(
            "high_emotion_no_reason",
            "高情绪但理由不足",
            f"有 {len(high_emotion)} 条决策 / 交易复盘在情绪评分 5 时，正文理由不足 10 字。"
            "情绪强烈时更容易做出事后难以解释的决定，建议补记当时的理由与反方观点（仅提示）。",
            high_emotion,
        )

    # 3. Plan not followed count >= 2.
    tracked = [entry for entry in ordered if entry.get("followed_plan") is not None]
    not_followed = [entry for entry in tracked if entry.get("followed_plan") is False]
    if len(not_followed) >= 2:
        add(
            "plan_not_followed",
            "未按计划记录偏多",
            f"在 {len(tracked)} 条标注了是否按计划的记录中，有 {len(not_followed)} 条为「未按计划」。"
            "可以复盘是计划本身不清晰、仓位过大还是情绪干扰；仅计数提示，不作评判。",
            not_followed,
        )

    # 4. Decision / trade review missing exit-plan keywords.
    candidates = [entry for entry in ordered if entry.get("kind") in {"decision", "trade_review"}]
    missing_exit = [
        entry for entry in candidates if not any(keyword in _entry_text(entry) for keyword in EXIT_PLAN_KEYWORDS)
    ]
    if missing_exit:
        add(
            "missing_exit_plan",
            "未提及退出条件",
            f"有 {len(missing_exit)} 条决策 / 交易复盘的标题、正文与标签均未提到止损、止盈或退出条件（关键词检查）。"
            "这不等于你一定没有计划，只是提醒把退出条件写下来（仅提示）。",
            missing_exit,
        )

    # 5. Entries edited repeatedly (>= 3).
    edited = [entry for entry in ordered if int(entry.get("edit_count") or 0) >= 3]
    if edited:
        add(
            "frequent_edits",
            "反复修改同一记录",
            f"有 {len(edited)} 条记录被修改 3 次及以上。可以回看是否因情绪或行情变化反复调整了原来的理由与预期（仅计数）。",
            edited,
        )

    return tips


class JournalService:
    """Local JSONL journal CRUD, rule-based tips and export."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    @property
    def path(self):
        return self.settings.daily_dir / "journal.jsonl"

    def _load(self) -> list[dict[str, Any]]:
        path = self.path
        entries: list[dict[str, Any]] = []
        if not path.exists():
            return entries
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except Exception:  # noqa: BLE001
            return entries
        for line in lines:
            text = line.strip()
            if not text:
                continue
            try:
                raw = json.loads(text)
            except Exception:  # noqa: BLE001 - skip corrupt line, keep rest
                continue
            if not isinstance(raw, dict) or not raw.get("id"):
                continue
            entry = copy.deepcopy(raw)
            entry.setdefault("date", "")
            entry.setdefault("kind", "note")
            entry.setdefault("title", "")
            entry.setdefault("body", "")
            entry.setdefault("emotion", None)
            entry.setdefault("followed_plan", None)
            entry.setdefault("tags", [])
            entry.setdefault("edit_count", 0)
            entry.setdefault("created_at", "")
            entry.setdefault("updated_at", entry.get("created_at", ""))
            entries.append(entry)
        return entries

    def _save(self, entries: list[dict[str, Any]]) -> None:
        text = "".join(json.dumps(entry, ensure_ascii=False) + "\n" for entry in entries)
        write_text(self.path, text)

    def _find_index(self, entries: list[dict[str, Any]], entry_id: str) -> int:
        if not JOURNAL_ID_RE.fullmatch(str(entry_id or "")):
            raise NotFoundError(f"未找到日志条目：{entry_id}")
        for index, entry in enumerate(entries):
            if entry.get("id") == entry_id:
                return index
        raise NotFoundError(f"未找到日志条目：{entry_id}")

    def _normalize(
        self,
        raw: dict[str, Any],
        *,
        existing: dict[str, Any] | None = None,
        created_at: str | None = None,
    ) -> dict[str, Any]:
        date_str = _parse_date(raw.get("date"), allow_empty=True)
        kind = str(raw.get("kind") or "note").strip()
        if kind not in KINDS:
            raise ServiceError("kind 仅支持 note（笔记/反思）、trade_review（交易复盘）或 decision（决策记录）")
        title = str(raw.get("title") or "").strip()
        if not title:
            raise ServiceError("标题不能为空")
        if len(title) > MAX_TITLE:
            raise ServiceError(f"标题不能超过 {MAX_TITLE} 个字符")
        body = str(raw.get("body") or "")
        if len(body) > MAX_BODY:
            raise ServiceError(f"正文不能超过 {MAX_BODY} 个字符")
        emotion = _normalize_emotion(raw.get("emotion"))
        followed = _normalize_followed(raw.get("followed_plan"))
        tags = _normalize_tags(raw.get("tags"))
        now = iso_now()
        if existing is not None:
            changed = any(
                [
                    existing.get("date") != date_str,
                    existing.get("kind") != kind,
                    existing.get("title") != title,
                    existing.get("body") != body,
                    existing.get("emotion") != emotion,
                    existing.get("followed_plan") != followed,
                    existing.get("tags") != tags,
                ]
            )
            entry = copy.deepcopy(existing)
            entry.update(
                {
                    "date": date_str,
                    "kind": kind,
                    "title": title,
                    "body": body,
                    "emotion": emotion,
                    "followed_plan": followed,
                    "tags": tags,
                    "updated_at": now,
                }
            )
            if changed:
                entry["edit_count"] = int(existing.get("edit_count") or 0) + 1
            return entry
        return {
            "id": f"jrn_{uuid.uuid4().hex[:10]}",
            "date": date_str,
            "kind": kind,
            "title": title,
            "body": body,
            "emotion": emotion,
            "followed_plan": followed,
            "tags": tags,
            "edit_count": 0,
            "created_at": created_at or now,
            "updated_at": now,
        }

    @staticmethod
    def _sorted(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
        return sorted(
            entries,
            key=lambda entry: (str(entry.get("date") or ""), str(entry.get("created_at") or "")),
            reverse=True,
        )

    def export_entries(self) -> list[dict[str, Any]]:
        return copy.deepcopy(self._load())

    def import_data(self, raw: Any, mode: str = "merge") -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        if not isinstance(raw, dict) or not isinstance(raw.get("entries"), list):
            return {
                "imported": 0,
                "total": len(self._load()),
                "skipped": [{"item": "journal", "reason": "结构无效（entries 需为数组）"}],
            }
        entries_raw = raw.get("entries")[:2000]
        skipped: list[dict[str, str]] = []
        valid: list[dict[str, Any]] = []
        timestamp = iso_now()
        for index, item in enumerate(entries_raw):
            if not isinstance(item, dict):
                skipped.append({"item": f"journal#{index + 1}", "reason": "日志条目需为对象"})
                continue
            if not str(item.get("date") or "").strip():
                skipped.append({"item": f"journal#{index + 1}", "reason": "date 不能为空"})
                continue
            label = str(item.get("title") or item.get("id") or f"journal#{index + 1}")[:60]
            try:
                normalized = self._normalize(item)
            except ServiceError as exc:
                skipped.append({"item": label, "reason": str(exc)})
                continue
            incoming_id = str(item.get("id") or "").strip()
            entry_id = (
                incoming_id
                if JOURNAL_ID_RE.fullmatch(incoming_id) and not any(e.get("id") == incoming_id for e in valid)
                else f"jrn_{uuid.uuid4().hex[:10]}"
            )
            created_at = item.get("created_at")
            created_at = str(created_at)[:40] if isinstance(created_at, str) and created_at.strip() else timestamp
            updated_at = item.get("updated_at")
            updated_at = str(updated_at)[:40] if isinstance(updated_at, str) and updated_at.strip() else created_at
            edit_count_raw = item.get("edit_count", 0)
            edit_count = (
                edit_count_raw
                if isinstance(edit_count_raw, int) and not isinstance(edit_count_raw, bool) and 0 <= edit_count_raw <= 100000
                else 0
            )
            valid.append(
                {
                    **normalized,
                    "id": entry_id,
                    "edit_count": edit_count,
                    "created_at": created_at,
                    "updated_at": updated_at,
                }
            )
        with self._lock:
            existing = self._load()
            if mode == "replace":
                if entries_raw and not valid:
                    return {
                        "imported": 0,
                        "total": len(existing),
                        "skipped": skipped + [{"item": "journal", "reason": "替换列表全部无效，已保留原日志"}],
                        "preserved": True,
                    }
                existing_ids: set[str] = set()
                result = list(valid)
            else:
                existing_ids = {str(e.get("id")) for e in existing}
                result = list(existing)
                for entry in valid:
                    if entry["id"] in existing_ids:
                        skipped.append(
                            {"item": str(entry.get("title") or entry["id"])[:60], "reason": "已存在相同 ID（merge 不覆盖）"}
                        )
                        continue
                    existing_ids.add(entry["id"])
                    result.append(entry)
            self._save(result)
        applied = len(result) - len(existing) if mode == "merge" else len(result)
        return {"imported": max(0, applied), "total": len(result), "skipped": skipped}

    def list_entries(self, kind: str | None = None, limit: int = 200) -> dict[str, Any]:
        if kind and kind not in KINDS:
            raise ServiceError("kind 仅支持 note、trade_review 或 decision")
        try:
            limit_n = max(1, min(int(limit or 200), 300))
        except (TypeError, ValueError):
            limit_n = 200
        entries = self._load()
        sorted_all = self._sorted(entries)
        filtered = [entry for entry in sorted_all if entry.get("kind") == kind] if kind else sorted_all
        tips = compute_journal_tips(entries)
        return {
            "items": copy.deepcopy(filtered[:limit_n]),
            "total": len(filtered),
            "all_total": len(entries),
            "limit": limit_n,
            "kind": kind,
            "tips": tips,
            "tip_rules": copy.deepcopy(TIP_RULES),
            "counts": {key: sum(1 for entry in entries if entry.get("kind") == key) for key in KINDS},
            "updated_at": iso_now(),
            "note": "规则型提示（非评分、非评判、不排名）仅用于帮助复盘；日志不记录真实资金、不连接券商、不构成投资建议。",
        }

    def create_entry(self, payload: Any) -> dict[str, Any]:
        raw = _payload_dict(payload)
        with self._lock:
            entries = self._load()
            entry = self._normalize(raw)
            entries.append(entry)
            self._save(entries)
            return {"ok": True, "entry": copy.deepcopy(entry), "total": len(entries)}

    def update_entry(self, entry_id: str, payload: Any) -> dict[str, Any]:
        provided = _provided(payload)
        raw = _payload_dict(payload)
        with self._lock:
            entries = self._load()
            index = self._find_index(entries, entry_id)
            existing = entries[index]
            merged = copy.deepcopy(existing)
            for key in ("date", "kind", "title", "body", "emotion", "followed_plan", "tags"):
                if key in provided and key in raw:
                    merged[key] = raw[key]
            updated = self._normalize(merged, existing=existing, created_at=existing.get("created_at"))
            entries[index] = updated
            self._save(entries)
            return {"ok": True, "entry": copy.deepcopy(updated), "total": len(entries)}

    def delete_entry(self, entry_id: str) -> dict[str, Any]:
        with self._lock:
            entries = self._load()
            index = self._find_index(entries, entry_id)
            removed = entries.pop(index)
            self._save(entries)
            return {"ok": True, "id": removed.get("id"), "deleted": True, "total": len(entries)}

    @staticmethod
    def _render_markdown(entries: list[dict[str, Any]], tips: list[dict[str, Any]], exported_at: str) -> str:
        lines = [
            "# 决策 / 研究日志导出",
            "",
            f"> 导出时间：{exported_at} ｜ 共 {len(entries)} 条 ｜ 仅为个人学习复盘记录，不记录真实资金、不连接券商、不构成投资建议。",
            "",
        ]
        if tips:
            lines.extend(["## 规则型复盘提示（非评分、非评判）", ""])
            for tip in tips:
                lines.append(f"- **{tip.get('title')}**：{tip.get('message')}（依据：{tip.get('basis')}）")
            lines.append("")
        for entry in entries:
            lines.extend(
                [
                    f"## {entry.get('date')} · {entry.get('title')}",
                    "",
                    f"- **类型**：{KIND_LABELS.get(str(entry.get('kind')), entry.get('kind'))}",
                    f"- **情绪评分（1–5）**：{entry.get('emotion') if entry.get('emotion') is not None else '未记录'}",
                    "- **是否按计划**："
                    + ("未记录" if entry.get("followed_plan") is None else ("是" if entry.get("followed_plan") else "否")),
                    "- **标签**：" + ("、".join(str(tag) for tag in entry.get("tags") or []) or "无"),
                    f"- **记录时间**：{entry.get('created_at')}（最近更新 {entry.get('updated_at')}；修改 {entry.get('edit_count', 0)} 次）",
                    "",
                    str(entry.get("body") or "（正文为空）"),
                    "",
                ]
            )
        lines.extend(
            [
                "---",
                "",
                "以上为个人本地日志导出；规则提示只按公开关键词/计数规则触发，不评价个人、不排名、不构成投资建议。",
                "",
            ]
        )
        return "\n".join(lines)

    def export(self, fmt: str = "markdown") -> dict[str, Any]:
        fmt_norm = str(fmt or "markdown").strip().lower()
        if fmt_norm not in {"markdown", "md", "json"}:
            raise ServiceError("format 仅支持 markdown（或 md）或 json")
        entries = self._sorted(self._load())
        tips = compute_journal_tips(entries)
        exported_at = iso_now()
        stamp = now_shanghai().strftime("%Y%m%d-%H%M%S")
        if fmt_norm == "json":
            filename = f"journal-{stamp}.json"
            content = json.dumps(
                {
                    "version": 1,
                    "exported_at": exported_at,
                    "disclaimer": "个人学习研究日志；不记录真实资金、不连接券商、不构成投资建议。",
                    "entries": entries,
                    "tips": tips,
                    "tip_rules": TIP_RULES,
                },
                ensure_ascii=False,
                indent=2,
            )
            content_type = "application/json;charset=utf-8"
        else:
            filename = f"journal-{stamp}.md"
            content = self._render_markdown(entries, tips, exported_at)
            content_type = "text/markdown;charset=utf-8"
        return {
            "ok": True,
            "format": "json" if fmt_norm == "json" else "markdown",
            "filename": filename,
            "content_type": content_type,
            "content": content,
            "count": len(entries),
            "exported_at": exported_at,
        }
