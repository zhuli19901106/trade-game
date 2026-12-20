"""Local learning progress (S4-007, Phase 4 M5).

Stores the learner's self-tracked progress under
``data/daily/learning_progress.json``: first-week task checklist, chapter
self-test records, glossary concepts read and chapter read marks. This is a
self-tracking helper only -- it never grades the learner beyond their own
self-assessment, never uploads data and never claims completion on its own.
"""

from __future__ import annotations

import copy
import re
import threading
from typing import Any

from ..config import Settings
from ..errors import ServiceError
from ..providers import iso_now
from .store import read_json, write_json

TASK_IDS = (
    "week1-day1",
    "week1-day2",
    "week1-day3",
    "week1-day4",
    "week1-day5",
    "week1-day6",
)
QUIZ_ID_RE = re.compile(r"^[a-z0-9-]+#q\d{1,2}$")
SLUG_RE = re.compile(r"^[a-z0-9-]{1,80}$")
MAX_ANSWER = 2000
MAX_CONCEPTS = 500
MAX_CHAPTERS = 100
MAX_QUIZZES = 1000

PROGRESS_NOTE = (
    "学习进度仅保存在本机 data/daily/learning_progress.json；已读/完成仅用于自我跟踪，"
    "不代表掌握；自测题为自评记录，不构成投资建议。"
)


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
        for key in ("tasks", "quizzes", "concepts_read", "chapters_read")
        if hasattr(payload, key)
    }


def _provided_fields(payload: Any) -> set[str]:
    if isinstance(payload, dict):
        return set(payload.keys())
    fields = getattr(payload, "model_fields_set", None)
    if fields is not None:
        return set(fields)
    return set(_payload_to_dict(payload).keys())


def _normalize_task_entry(raw: Any, now: str) -> dict[str, Any]:
    if isinstance(raw, str):
        raw = {"id": raw}
    if not isinstance(raw, dict):
        raise ServiceError("tasks 每项需为对象或任务 ID")
    task_id = str(raw.get("id") or "").strip()
    if task_id not in TASK_IDS:
        raise ServiceError(f"未知学习任务：{task_id or '（空）'}")
    done_at = raw.get("done_at")
    if done_at is None or str(done_at).strip() == "":
        done_at = now
    if not isinstance(done_at, str) or len(done_at) > 40:
        raise ServiceError("done_at 需为不超过 40 个字符的字符串")
    return {"id": task_id, "done_at": done_at.strip()}


def _normalize_tasks(raw: Any, now: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ServiceError("tasks 需为数组")
    result: list[dict[str, Any]] = []
    positions: dict[str, int] = {}
    for item in raw[: len(TASK_IDS)]:
        entry = _normalize_task_entry(item, now)
        if entry["id"] in positions:
            result[positions[entry["id"]]] = entry
        else:
            positions[entry["id"]] = len(result)
            result.append(entry)
    result.sort(key=lambda entry: TASK_IDS.index(entry["id"]))
    return result


def _normalize_quiz_entry(raw: Any, now: str) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise ServiceError("quizzes 每项需为对象")
    quiz_id = str(raw.get("id") or "").strip()
    if not QUIZ_ID_RE.fullmatch(quiz_id) or len(quiz_id) > 80:
        raise ServiceError(f"自测题 ID 格式无效：{quiz_id or '（空）'}")
    answer = raw.get("answer")
    if answer is not None:
        if not isinstance(answer, str):
            raise ServiceError("answer 需为字符串或 null")
        if len(answer) > MAX_ANSWER:
            raise ServiceError(f"自测答案不能超过 {MAX_ANSWER} 个字符")
    correct = raw.get("correct")
    if correct is not None and not isinstance(correct, bool):
        raise ServiceError("correct 需为 true、false 或 null")
    attempts = raw.get("attempts", 1)
    if isinstance(attempts, bool) or not isinstance(attempts, int):
        raise ServiceError("attempts 需为非负整数")
    if attempts < 0 or attempts > 10000:
        raise ServiceError("attempts 需在 0 到 10000 之间")
    last_at = raw.get("last_at")
    if last_at is None or str(last_at).strip() == "":
        last_at = now
    if not isinstance(last_at, str) or len(last_at) > 40:
        raise ServiceError("last_at 需为不超过 40 个字符的字符串")
    return {
        "id": quiz_id,
        "answer": answer,
        "correct": correct,
        "attempts": attempts,
        "last_at": last_at.strip(),
    }


def _normalize_quizzes(raw: Any, now: str) -> list[dict[str, Any]]:
    if not isinstance(raw, list):
        raise ServiceError("quizzes 需为数组")
    result: list[dict[str, Any]] = []
    positions: dict[str, int] = {}
    for item in raw[:MAX_QUIZZES]:
        entry = _normalize_quiz_entry(item, now)
        if entry["id"] in positions:
            result[positions[entry["id"]]] = entry
        else:
            if len(result) >= MAX_QUIZZES:
                break
            positions[entry["id"]] = len(result)
            result.append(entry)
    return result


def _normalize_slugs(raw: Any, field: str, limit: int) -> list[str]:
    if not isinstance(raw, list):
        raise ServiceError(f"{field} 需为字符串数组")
    result: list[str] = []
    for item in raw:
        if not isinstance(item, str):
            raise ServiceError(f"{field} 每项需为字符串 ID")
        value = item.strip()
        if not value:
            continue
        if not SLUG_RE.fullmatch(value):
            raise ServiceError(f"{field} 含无效 ID：{value[:40]}")
        if value not in result:
            result.append(value)
        if len(result) >= limit:
            break
    return result


def _empty_progress(updated_at: str = "") -> dict[str, Any]:
    return {
        "version": 1,
        "tasks": [],
        "quizzes": [],
        "concepts_read": [],
        "chapters_read": [],
        "updated_at": updated_at,
    }


def _lenient_tasks(raw: Any, now: str, skipped: list[dict[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        skipped.append({"item": "tasks", "reason": "需为数组"})
        return out
    positions: dict[str, int] = {}
    for item in raw[:100]:
        try:
            entry = _normalize_task_entry(item, now)
        except ServiceError as exc:
            skipped.append({"item": f"tasks:{str(item)[:60]}", "reason": str(exc)})
            continue
        if entry["id"] in positions:
            out[positions[entry["id"]]] = entry
        else:
            positions[entry["id"]] = len(out)
            out.append(entry)
    out.sort(key=lambda entry: TASK_IDS.index(entry["id"]))
    return out


def _lenient_quizzes(raw: Any, now: str, skipped: list[dict[str, str]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    if not isinstance(raw, list):
        skipped.append({"item": "quizzes", "reason": "需为数组"})
        return out
    positions: dict[str, int] = {}
    for item in raw[:MAX_QUIZZES]:
        try:
            entry = _normalize_quiz_entry(item, now)
        except ServiceError as exc:
            skipped.append({"item": f"quizzes:{str(item)[:60]}", "reason": str(exc)})
            continue
        if entry["id"] in positions:
            out[positions[entry["id"]]] = entry
        else:
            if len(out) >= MAX_QUIZZES:
                continue
            positions[entry["id"]] = len(out)
            out.append(entry)
    return out


def _lenient_slugs(
    raw: Any, field: str, limit: int, skipped: list[dict[str, str]]
) -> list[str]:
    out: list[str] = []
    if not isinstance(raw, list):
        skipped.append({"item": field, "reason": "需为字符串数组"})
        return out
    for item in raw:
        if not isinstance(item, str) or not item.strip():
            skipped.append({"item": f"{field}:{str(item)[:60]}", "reason": "需为非空字符串 ID"})
            continue
        value = item.strip()
        if not SLUG_RE.fullmatch(value):
            skipped.append({"item": f"{field}:{value[:60]}", "reason": "ID 格式无效"})
            continue
        if value not in out:
            out.append(value)
        if len(out) >= limit:
            break
    return out


class LearningService:
    """Local learning progress persistence and backup helpers."""

    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    @property
    def path(self):
        return self.settings.daily_dir / "learning_progress.json"

    def _load(self) -> dict[str, Any]:
        raw = read_json(self.path, {})
        progress = _empty_progress(str(raw.get("updated_at") or "") if isinstance(raw, dict) else "")
        if not isinstance(raw, dict):
            return progress
        now = iso_now()
        # Tolerant read: keep valid shape, ignore malformed entries/files.
        for item in raw.get("tasks") if isinstance(raw.get("tasks"), list) else []:
            try:
                entry = _normalize_task_entry(item, now)
            except ServiceError:
                continue
            if entry["id"] not in {t["id"] for t in progress["tasks"]}:
                progress["tasks"].append(entry)
        progress["tasks"].sort(key=lambda entry: TASK_IDS.index(entry["id"]))
        for item in raw.get("quizzes") if isinstance(raw.get("quizzes"), list) else []:
            try:
                entry = _normalize_quiz_entry(item, now)
            except ServiceError:
                continue
            if entry["id"] not in {q["id"] for q in progress["quizzes"]}:
                progress["quizzes"].append(entry)
        for field, limit in (("concepts_read", MAX_CONCEPTS), ("chapters_read", MAX_CHAPTERS)):
            values = raw.get(field) if isinstance(raw.get(field), list) else []
            clean: list[str] = []
            for item in values:
                if isinstance(item, str) and SLUG_RE.fullmatch(item.strip()) and item.strip() not in clean:
                    clean.append(item.strip())
                if len(clean) >= limit:
                    break
            progress[field] = clean
        return progress

    def _save(self, progress: dict[str, Any]) -> None:
        progress["version"] = 1
        progress["updated_at"] = iso_now()
        write_json(self.path, progress)

    def get_progress(self) -> dict[str, Any]:
        progress = self._load()
        counts = {
            "tasks_done": len(progress["tasks"]),
            "tasks_total": len(TASK_IDS),
            "quizzes_recorded": len(progress["quizzes"]),
            "quizzes_correct": sum(1 for q in progress["quizzes"] if q.get("correct") is True),
            "concepts_read": len(progress["concepts_read"]),
            "chapters_read": len(progress["chapters_read"]),
        }
        return {
            **copy.deepcopy(progress),
            "task_ids": list(TASK_IDS),
            "counts": counts,
            "note": PROGRESS_NOTE,
        }

    def update_progress(self, payload: Any) -> dict[str, Any]:
        raw = _payload_to_dict(payload)
        provided = _provided_fields(payload)
        now = iso_now()
        updates: dict[str, Any] = {}
        if "tasks" in provided:
            updates["tasks"] = _normalize_tasks(raw.get("tasks"), now)
        if "quizzes" in provided:
            updates["quizzes"] = _normalize_quizzes(raw.get("quizzes"), now)
        if "concepts_read" in provided:
            updates["concepts_read"] = _normalize_slugs(raw.get("concepts_read"), "concepts_read", MAX_CONCEPTS)
        if "chapters_read" in provided:
            updates["chapters_read"] = _normalize_slugs(raw.get("chapters_read"), "chapters_read", MAX_CHAPTERS)
        with self._lock:
            progress = self._load()
            progress.update(updates)
            self._save(progress)
        return self.get_progress()

    def export_data(self) -> dict[str, Any]:
        progress = self._load()
        return {
            "version": 1,
            "updated_at": progress.get("updated_at") or "",
            "tasks": copy.deepcopy(progress["tasks"]),
            "quizzes": copy.deepcopy(progress["quizzes"]),
            "concepts_read": list(progress["concepts_read"]),
            "chapters_read": list(progress["chapters_read"]),
        }

    def import_data(self, raw: Any, mode: str = "merge") -> dict[str, Any]:
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        if not isinstance(raw, dict):
            return {"imported": {}, "skipped": [{"item": "learning", "reason": "结构无效"}]}
        now = iso_now()
        skipped: list[dict[str, str]] = []
        incoming_tasks = _lenient_tasks(raw.get("tasks"), now, skipped)
        incoming_quizzes = _lenient_quizzes(raw.get("quizzes"), now, skipped)
        incoming_concepts = _lenient_slugs(raw.get("concepts_read"), "concepts_read", MAX_CONCEPTS, skipped)
        incoming_chapters = _lenient_slugs(raw.get("chapters_read"), "chapters_read", MAX_CHAPTERS, skipped)
        with self._lock:
            existing = self._load()
            if mode == "replace":
                base = _empty_progress()
                # Keep existing field if a section field was present but entirely malformed.
                if "tasks" not in raw:
                    base["tasks"] = existing["tasks"]
                if "quizzes" not in raw:
                    base["quizzes"] = existing["quizzes"]
                if "concepts_read" not in raw:
                    base["concepts_read"] = existing["concepts_read"]
                if "chapters_read" not in raw:
                    base["chapters_read"] = existing["chapters_read"]
            else:
                base = existing
            # tasks merge (incoming wins by id)
            task_map = {t["id"]: t for t in base["tasks"]}
            for entry in incoming_tasks:
                task_map[entry["id"]] = entry
            tasks = sorted(task_map.values(), key=lambda entry: TASK_IDS.index(entry["id"]))
            # quizzes merge (incoming wins by id)
            quiz_list = [copy.deepcopy(q) for q in base["quizzes"]]
            quiz_pos = {q["id"]: i for i, q in enumerate(quiz_list)}
            for entry in incoming_quizzes:
                if entry["id"] in quiz_pos:
                    quiz_list[quiz_pos[entry["id"]]] = entry
                else:
                    quiz_pos[entry["id"]] = len(quiz_list)
                    quiz_list.append(entry)
            quiz_list = quiz_list[:MAX_QUIZZES]
            concepts: list[str] = []
            for item in list(base["concepts_read"]) + incoming_concepts:
                if item not in concepts:
                    concepts.append(item)
            chapters: list[str] = []
            for item in list(base["chapters_read"]) + incoming_chapters:
                if item not in chapters:
                    chapters.append(item)
            progress = {
                "version": 1,
                "tasks": tasks,
                "quizzes": quiz_list,
                "concepts_read": concepts[:MAX_CONCEPTS],
                "chapters_read": chapters[:MAX_CHAPTERS],
                "updated_at": now,
            }
            self._save(progress)
        return {
            "imported": {
                "tasks": len(progress["tasks"]),
                "quizzes": len(progress["quizzes"]),
                "concepts_read": len(progress["concepts_read"]),
                "chapters_read": len(progress["chapters_read"]),
            },
            "skipped": skipped,
        }
