"""AI model profiles and preferences stored locally under data/ai/config.json.

Only OpenAI-compatible chat endpoints are supported (base_url + api_key +
model). API keys are encrypted via DPAPI on Windows and never returned raw.
"""

from __future__ import annotations

import copy
import json
import re
import threading
import uuid
from pathlib import Path
from typing import Any

from ..errors import NotFoundError, ServiceError
from ..providers import iso_now
from .secrets import mask_secret, protect_secret, unprotect_secret

AI_CONFIG_VERSION = 1
DEFAULT_BASE_URL = "https://api.openai.com/v1"
DEFAULT_MAX_STEPS = 8
MAX_STEPS_LIMIT = 12
MAX_PROFILES = 8


def normalize_base_url(value: Any) -> str:
    text = str(value or "").strip()
    if not text:
        return ""
    if not re.match(r"^https?://", text, re.I):
        raise ServiceError("API Base 需以 http:// 或 https:// 开头")
    text = text.rstrip("/")
    for suffix in ("/chat/completions", "/models"):
        if text.lower().endswith(suffix):
            text = text[: -len(suffix)].rstrip("/")
    if len(text) > 300:
        raise ServiceError("API Base 过长（最多 300 字符）")
    return text


def _clean_name(value: Any, field: str, max_len: int = 60) -> str:
    text = str(value or "").strip()
    if not text:
        raise ServiceError(f"{field}不能为空")
    if len(text) > max_len:
        raise ServiceError(f"{field}最多 {max_len} 个字符")
    return text


def _clean_float(value: Any, field: str, minimum: float, maximum: float, default: float) -> float:
    if value is None or value == "":
        return default
    try:
        number = float(value)
    except (TypeError, ValueError):
        raise ServiceError(f"{field} 需为数字")
    if not (minimum <= number <= maximum):
        raise ServiceError(f"{field} 需在 {minimum}–{maximum} 之间")
    return number


def _clean_int(value: Any, field: str, minimum: int, maximum: int) -> int | None:
    if value is None or value == "":
        return None
    if isinstance(value, bool):
        raise ServiceError(f"{field} 需为整数")
    try:
        number = int(value)
    except (TypeError, ValueError):
        raise ServiceError(f"{field} 需为整数")
    if not (minimum <= number <= maximum):
        raise ServiceError(f"{field} 需在 {minimum}–{maximum} 之间")
    return number


def _default_config() -> dict[str, Any]:
    return {
        "version": AI_CONFIG_VERSION,
        "active_profile_id": "default",
        "profiles": [
            {
                "id": "default",
                "name": "默认模型",
                "base_url": DEFAULT_BASE_URL,
                "model": "",
                "api_key_enc": "",
                "temperature": 0.3,
                "max_tokens": None,
                "context_window": 0,
                "last_models": [],
                "last_checked_at": None,
                "last_error": None,
            }
        ],
        "max_steps": DEFAULT_MAX_STEPS,
        "disabled_skills": [],
        "updated_at": iso_now(),
    }


class AiConfigStore:
    def __init__(self, settings) -> None:
        self.settings = settings
        self._lock = threading.Lock()

    @property
    def ai_dir(self) -> Path:
        return Path(self.settings.data_dir) / "ai"

    @property
    def path(self) -> Path:
        return self.ai_dir / "config.json"

    def _read(self) -> dict[str, Any]:
        if not self.path.exists():
            return _default_config()
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except Exception:  # noqa: BLE001 - tolerate corrupt local file
            return _default_config()
        if not isinstance(raw, dict):
            return _default_config()
        config = _default_config()
        profiles = raw.get("profiles")
        if isinstance(profiles, list):
            cleaned: list[dict[str, Any]] = []
            seen: set[str] = set()
            for item in profiles:
                if not isinstance(item, dict):
                    continue
                pid = str(item.get("id") or "").strip()
                if not re.fullmatch(r"[a-z0-9_-]{1,40}", pid) or pid in seen:
                    continue
                seen.add(pid)
                cleaned.append(
                    {
                        "id": pid,
                        "name": str(item.get("name") or "模型配置").strip()[:60] or "模型配置",
                        "base_url": str(item.get("base_url") or DEFAULT_BASE_URL).strip()[:300],
                        "model": str(item.get("model") or "").strip()[:120],
                        "api_key_enc": str(item.get("api_key_enc") or "").strip(),
                        "temperature": float(item.get("temperature", 0.3))
                        if isinstance(item.get("temperature"), (int, float))
                        else 0.3,
                        "max_tokens": item.get("max_tokens")
                        if isinstance(item.get("max_tokens"), int)
                        else None,
                        "context_window": item.get("context_window")
                        if isinstance(item.get("context_window"), int)
                        else 0,
                        "last_models": [
                            str(model)
                            for model in (item.get("last_models") or [])
                            if str(model).strip()
                        ][:80]
                        if isinstance(item.get("last_models"), list)
                        else [],
                        "last_checked_at": item.get("last_checked_at")
                        if isinstance(item.get("last_checked_at"), str)
                        else None,
                        "last_error": item.get("last_error")
                        if isinstance(item.get("last_error"), str)
                        else None,
                    }
                )
            if cleaned:
                config["profiles"] = cleaned[:MAX_PROFILES]
        active = str(raw.get("active_profile_id") or "").strip()
        if any(profile["id"] == active for profile in config["profiles"]):
            config["active_profile_id"] = active
        else:
            config["active_profile_id"] = config["profiles"][0]["id"]
        try:
            config["max_steps"] = max(
                1, min(int(raw.get("max_steps", DEFAULT_MAX_STEPS)), MAX_STEPS_LIMIT)
            )
        except (TypeError, ValueError):
            config["max_steps"] = DEFAULT_MAX_STEPS
        disabled = raw.get("disabled_skills")
        config["disabled_skills"] = (
            [str(item) for item in disabled if str(item).strip()][:100]
            if isinstance(disabled, list)
            else []
        )
        config["updated_at"] = str(raw.get("updated_at") or iso_now())
        return config

    def _write(self, config: dict[str, Any]) -> None:
        self.ai_dir.mkdir(parents=True, exist_ok=True)
        config["updated_at"] = iso_now()
        payload = json.dumps(config, ensure_ascii=False, indent=2)
        tmp = self.path.with_name(self.path.name + ".tmp")
        tmp.write_text(payload, encoding="utf-8", newline="\n")
        tmp.replace(self.path)

    def _load(self) -> dict[str, Any]:
        with self._lock:
            return self._read()

    def _save(self, config: dict[str, Any]) -> None:
        with self._lock:
            self._write(config)

    @staticmethod
    def _public_profile(profile: dict[str, Any]) -> dict[str, Any]:
        secret = unprotect_secret(profile.get("api_key_enc") or "")
        return {
            "id": profile["id"],
            "name": profile["name"],
            "base_url": profile["base_url"],
            "model": profile["model"],
            "has_api_key": bool(secret),
            "api_key_hint": mask_secret(secret),
            "temperature": profile.get("temperature", 0.3),
            "max_tokens": profile.get("max_tokens"),
            "context_window": profile.get("context_window") or 0,
            "last_models": list(profile.get("last_models") or []),
            "last_checked_at": profile.get("last_checked_at"),
            "last_error": profile.get("last_error"),
            "configured": bool(profile["base_url"] and profile["model"]),
            "is_active": False,
        }

    def public_config(self) -> dict[str, Any]:
        config = self._load()
        profiles = []
        for profile in config["profiles"]:
            item = self._public_profile(profile)
            item["is_active"] = profile["id"] == config["active_profile_id"]
            profiles.append(item)
        return {
            "version": config["version"],
            "active_profile_id": config["active_profile_id"],
            "profiles": profiles,
            "max_steps": config["max_steps"],
            "disabled_skills": list(config["disabled_skills"]),
            "updated_at": config["updated_at"],
            "defaults": {
                "base_url": DEFAULT_BASE_URL,
                "temperature": 0.3,
                "max_steps": DEFAULT_MAX_STEPS,
            },
            "note": (
                "API Key 仅保存在本机（Windows 下使用当前用户 DPAPI 加密），不会返回给界面、"
                "不会进入备份或诊断包；请求仅发送到你配置的 OpenAI 兼容接口。"
                "模型输出可能出错，不代表投资建议。"
            ),
        }

    def profile_internal(self, profile_id: str | None = None) -> dict[str, Any]:
        config = self._load()
        target = profile_id or config["active_profile_id"]
        for profile in config["profiles"]:
            if profile["id"] == target:
                result = copy.deepcopy(profile)
                result["api_key"] = unprotect_secret(result.pop("api_key_enc", ""))
                return result
        raise NotFoundError(f"未找到模型配置：{target}")

    def active_profile_internal(self) -> dict[str, Any]:
        return self.profile_internal(None)

    def create_profile(self, payload: Any) -> dict[str, Any]:
        data = _to_dict(payload)
        config = self._load()
        if len(config["profiles"]) >= MAX_PROFILES:
            raise ServiceError(f"最多保存 {MAX_PROFILES} 套模型配置")
        name = _clean_name(data.get("name") or "新模型配置", "配置名称")
        base_url = normalize_base_url(data.get("base_url") or DEFAULT_BASE_URL)
        if not base_url:
            raise ServiceError("API Base 不能为空")
        model = str(data.get("model") or "").strip()
        if len(model) > 120:
            raise ServiceError("模型名最多 120 字符")
        temperature = _clean_float(data.get("temperature"), "温度", 0.0, 2.0, 0.3)
        max_tokens = _clean_int(data.get("max_tokens"), "最大输出 tokens", 1, 200000)
        context_window = _clean_int(data.get("context_window"), "上下文窗口", 0, 4000000) or 0
        api_key = str(data.get("api_key") or "").strip()
        if len(api_key) > 500:
            raise ServiceError("API Key 过长")
        profile_id = "pf_" + uuid.uuid4().hex[:8]
        profile = {
            "id": profile_id,
            "name": name,
            "base_url": base_url,
            "model": model,
            "api_key_enc": protect_secret(api_key),
            "temperature": temperature,
            "max_tokens": max_tokens,
            "context_window": context_window,
            "last_models": [],
            "last_checked_at": None,
            "last_error": None,
        }
        config["profiles"].append(profile)
        config["active_profile_id"] = profile_id
        self._save(config)
        public = self._public_profile(profile)
        public["is_active"] = True
        return public

    def update_profile(self, profile_id: str, payload: Any) -> dict[str, Any]:
        data = _to_dict(payload)
        config = self._load()
        target = next((item for item in config["profiles"] if item["id"] == profile_id), None)
        if target is None:
            raise NotFoundError(f"未找到模型配置：{profile_id}")
        if "name" in data and data["name"] is not None:
            target["name"] = _clean_name(data["name"], "配置名称")
        if "base_url" in data and data["base_url"] is not None:
            base_url = normalize_base_url(data["base_url"])
            if not base_url:
                raise ServiceError("API Base 不能为空")
            target["base_url"] = base_url
        if "model" in data and data["model"] is not None:
            model = str(data["model"] or "").strip()
            if len(model) > 120:
                raise ServiceError("模型名最多 120 字符")
            target["model"] = model
        if "temperature" in data and data["temperature"] is not None:
            target["temperature"] = _clean_float(data["temperature"], "温度", 0.0, 2.0, 0.3)
        if "max_tokens" in data:
            target["max_tokens"] = _clean_int(data["max_tokens"], "最大输出 tokens", 1, 200000)
        if "context_window" in data:
            target["context_window"] = (
                _clean_int(data["context_window"], "上下文窗口", 0, 4000000) or 0
            )
        clear_key = bool(data.get("clear_api_key"))
        new_key = data.get("api_key")
        if clear_key:
            target["api_key_enc"] = ""
        elif isinstance(new_key, str) and new_key.strip():
            if len(new_key.strip()) > 500:
                raise ServiceError("API Key 过长")
            target["api_key_enc"] = protect_secret(new_key.strip())
        if data.get("activate"):
            config["active_profile_id"] = profile_id
        self._save(config)
        public = self._public_profile(target)
        public["is_active"] = target["id"] == config["active_profile_id"]
        return public

    def delete_profile(self, profile_id: str) -> dict[str, Any]:
        config = self._load()
        if len(config["profiles"]) <= 1:
            raise ServiceError("至少保留一套模型配置")
        remaining = [item for item in config["profiles"] if item["id"] != profile_id]
        if len(remaining) == len(config["profiles"]):
            raise NotFoundError(f"未找到模型配置：{profile_id}")
        config["profiles"] = remaining
        if config["active_profile_id"] == profile_id:
            config["active_profile_id"] = remaining[0]["id"]
        self._save(config)
        return {"removed": True, "id": profile_id, "active_profile_id": config["active_profile_id"]}

    def update_preferences(self, payload: Any) -> dict[str, Any]:
        data = _to_dict(payload)
        config = self._load()
        if "active_profile_id" in data and data["active_profile_id"]:
            target = str(data["active_profile_id"])
            if not any(item["id"] == target for item in config["profiles"]):
                raise NotFoundError(f"未找到模型配置：{target}")
            config["active_profile_id"] = target
        if "max_steps" in data and data["max_steps"] is not None:
            steps = _clean_int(data["max_steps"], "单轮最大工具步数", 1, MAX_STEPS_LIMIT)
            config["max_steps"] = steps or DEFAULT_MAX_STEPS
        if "disabled_skills" in data and data["disabled_skills"] is not None:
            if not isinstance(data["disabled_skills"], list):
                raise ServiceError("disabled_skills 需为数组")
            config["disabled_skills"] = [
                str(item).strip() for item in data["disabled_skills"] if str(item).strip()
            ][:100]
        self._save(config)
        return self.public_config()

    def set_disabled_skills(self, names: list[str]) -> dict[str, Any]:
        config = self._load()
        config["disabled_skills"] = sorted({str(name) for name in names if str(name)})[:100]
        self._save(config)
        return {"disabled_skills": config["disabled_skills"]}

    def record_profile_check(
        self,
        profile_id: str,
        *,
        models: list[str] | None = None,
        error: str | None = None,
        model: str | None = None,
    ) -> None:
        config = self._load()
        target = next((item for item in config["profiles"] if item["id"] == profile_id), None)
        if target is None:
            return
        target["last_checked_at"] = iso_now()
        target["last_error"] = error[:300] if error else None
        if models is not None:
            target["last_models"] = list(dict.fromkeys(str(item) for item in models if str(item)))[:80]
        if model is not None:
            target["model"] = model[:120]
        self._save(config)


def _to_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return dict(payload)
    if hasattr(payload, "model_dump"):
        try:
            return dict(payload.model_dump(exclude_unset=True))
        except Exception:  # noqa: BLE001
            pass
    return {
        key: getattr(payload, key)
        for key in getattr(payload, "model_fields_set", [])
        if hasattr(payload, key)
    }
