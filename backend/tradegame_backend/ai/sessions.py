"""Local persistence for AI assistant chat sessions under data/ai/sessions/."""

from __future__ import annotations

import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now

SESSION_ID_RE = re.compile(r"^ais_[a-f0-9]{8,24}$")
MAX_MESSAGES = 200
MAX_SESSIONS = 80
MAX_CONTENT_CHARS = 30000


class SessionStore:
    def __init__(self, settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    @property
    def directory(self) -> Path:
        return Path(self.settings.data_dir) / "ai" / "sessions"

    def _path(self, session_id: str) -> Path:
        if not SESSION_ID_RE.fullmatch(session_id or ""):
            raise NotFoundError(f"未找到会话：{session_id}")
        return self.directory / f"{session_id}.json"

    @staticmethod
    def _clean_message(message: dict[str, Any]) -> dict[str, Any]:
        content = str(message.get("content") or "")
        if len(content) > MAX_CONTENT_CHARS:
            content = content[:MAX_CONTENT_CHARS] + "\n…（内容过长已截断）"
        cleaned: dict[str, Any] = {
            "id": str(message.get("id") or "msg_" + uuid.uuid4().hex[:10]),
            "role": str(message.get("role") or "user"),
            "content": content,
            "created_at": str(message.get("created_at") or iso_now()),
        }
        if message.get("tool_calls"):
            cleaned["tool_calls"] = message["tool_calls"]
        if message.get("tool_call_id"):
            cleaned["tool_call_id"] = str(message["tool_call_id"])
        if message.get("name"):
            cleaned["name"] = str(message["name"])
        if message.get("sources"):
            cleaned["sources"] = message["sources"]
        if message.get("meta"):
            cleaned["meta"] = message["meta"]
        return cleaned

    def _read_file(self, path: Path) -> dict[str, Any] | None:
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - tolerate corrupt session file
            return None
        if not isinstance(data, dict) or not SESSION_ID_RE.fullmatch(str(data.get("id") or "")):
            return None
        messages = data.get("messages")
        return {
            "id": str(data["id"]),
            "title": str(data.get("title") or "新对话")[:80],
            "created_at": str(data.get("created_at") or iso_now()),
            "updated_at": str(data.get("updated_at") or iso_now()),
            "profile_id": str(data.get("profile_id") or ""),
            "model": str(data.get("model") or ""),
            "messages": [
                self._clean_message(item)
                for item in (messages if isinstance(messages, list) else [])
                if isinstance(item, dict)
            ][-MAX_MESSAGES:],
        }

    def _write_file(self, session: dict[str, Any]) -> None:
        self.directory.mkdir(parents=True, exist_ok=True)
        session["updated_at"] = iso_now()
        session["messages"] = [
            self._clean_message(item) for item in session.get("messages", []) if isinstance(item, dict)
        ][-MAX_MESSAGES:]
        path = self.directory / f"{session['id']}.json"
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(session, ensure_ascii=False, indent=2), encoding="utf-8", newline="\n")
        tmp.replace(path)

    def create(self, *, title: str = "新对话", profile_id: str = "", model: str = "") -> dict[str, Any]:
        now = iso_now()
        session = {
            "id": "ais_" + uuid.uuid4().hex[:12],
            "title": (str(title or "新对话").strip() or "新对话")[:80],
            "created_at": now,
            "updated_at": now,
            "profile_id": profile_id,
            "model": model,
            "messages": [],
        }
        with self._lock:
            self.directory.mkdir(parents=True, exist_ok=True)
            # prune oldest sessions beyond MAX_SESSIONS
            existing = sorted(
                self.directory.glob("ais_*.json"), key=lambda p: p.stat().st_mtime, reverse=True
            )
            for stale in existing[MAX_SESSIONS - 1 :]:
                stale.unlink(missing_ok=True)
            self._write_file(session)
        return session

    def get(self, session_id: str) -> dict[str, Any]:
        path = self._path(session_id)
        if not path.exists():
            raise NotFoundError(f"未找到会话：{session_id}")
        data = self._read_file(path)
        if data is None:
            raise NotFoundError(f"未找到会话：{session_id}")
        return data

    def save(self, session: dict[str, Any]) -> None:
        with self._lock:
            self._write_file(session)

    def append(self, session: dict[str, Any], message: dict[str, Any]) -> dict[str, Any]:
        cleaned = self._clean_message(message)
        session.setdefault("messages", []).append(cleaned)
        session["messages"] = session["messages"][-MAX_MESSAGES:]
        self.save(session)
        return cleaned

    def list(self, limit: int = 30) -> dict[str, Any]:
        limit = max(1, min(int(limit or 30), 100))
        directory = self.directory
        if not directory.exists():
            return {"items": [], "total": 0}
        paths = sorted(directory.glob("ais_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
        items: list[dict[str, Any]] = []
        for path in paths:
            session = self._read_file(path)
            if session is None:
                continue
            messages = session["messages"]
            last_user = next(
                (item for item in reversed(messages) if item.get("role") == "user"), None
            )
            items.append(
                {
                    "id": session["id"],
                    "title": session["title"],
                    "created_at": session["created_at"],
                    "updated_at": session["updated_at"],
                    "message_count": len(messages),
                    "model": session.get("model") or "",
                    "profile_id": session.get("profile_id") or "",
                    "preview": (last_user.get("content") or "")[:80] if last_user else "",
                }
            )
            if len(items) >= limit:
                break
        return {"items": items, "total": len(paths)}

    def rename(self, session_id: str, title: str) -> dict[str, Any]:
        text = str(title or "").strip()
        if not text:
            raise ServiceError("会话标题不能为空")
        if len(text) > 80:
            raise ServiceError("会话标题最多 80 个字符")
        session = self.get(session_id)
        session["title"] = text
        self.save(session)
        return session

    def delete(self, session_id: str) -> dict[str, Any]:
        path = self._path(session_id)
        if not path.exists():
            raise NotFoundError(f"未找到会话：{session_id}")
        path.unlink(missing_ok=True)
        return {"removed": True, "id": session_id}

    def count(self) -> int:
        if not self.directory.exists():
            return 0
        return sum(1 for path in self.directory.glob("ais_*.json") if SESSION_ID_RE.fullmatch(path.stem))
