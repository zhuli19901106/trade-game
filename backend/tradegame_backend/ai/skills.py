"""Skill library: progressive-disclosure SKILL.md instructions.

Built-in skills live in ``tradegame_backend/ai/builtin_skills`` (packaged into
the frozen backend). User skills live under ``<data_dir>/ai/skills/<name>/``
and can be imported from a zip archive (top-level folder with SKILL.md, or
SKILL.md at the archive root). Only metadata is injected into the prompt; the
full body is loaded on demand via the ``skill_read`` tool.
"""

from __future__ import annotations

import base64
import binascii
import io
import re
import shutil
import tempfile
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from ..errors import NotFoundError, ServiceError

SKILL_FILE = "SKILL.md"
_FRONTMATTER = re.compile(r"^---\s*\n(.*?)\n---\s*\n?", re.DOTALL)
_NAME_RE = re.compile(r"^[0-9A-Za-z_\-\u4e00-\u9fff ]{1,60}$")
_ILLEGAL_DIR = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
ALLOWED_SUFFIXES = {
    ".md",
    ".txt",
    ".json",
    ".yaml",
    ".yml",
    ".csv",
    ".png",
    ".jpg",
    ".jpeg",
    ".svg",
    ".webp",
}
MAX_ZIP_BYTES = 2 * 1024 * 1024
MAX_UNCOMPRESSED_BYTES = 6 * 1024 * 1024
MAX_SKILL_FILES = 100
MAX_SKILL_BODY = 60000
MAX_SKILL_TOTAL = 250000


@dataclass(frozen=True)
class Skill:
    name: str
    description: str
    path: Path
    builtin: bool
    body: str = ""

    @property
    def directory(self) -> Path:
        return self.path.parent


def parse_frontmatter(text: str) -> tuple[dict[str, str], str]:
    match = _FRONTMATTER.match(text)
    if match is None:
        return {}, text
    meta: dict[str, str] = {}
    for line in match.group(1).splitlines():
        if ":" not in line:
            continue
        key, _, value = line.partition(":")
        key = key.strip().lower()
        value = value.strip().strip("'\"")
        if key:
            meta[key] = value
    return meta, text[match.end() :].lstrip("\n")


def load_skill(path: Path, *, builtin: bool = False) -> Skill | None:
    try:
        text = path.read_text(encoding="utf-8")
    except OSError:
        return None
    meta, body = parse_frontmatter(text)
    name = str(meta.get("name") or path.parent.name).strip()
    description = str(meta.get("description") or "").strip()
    if not name or not description:
        return None
    return Skill(
        name=name,
        description=description,
        path=path,
        builtin=builtin or meta.get("builtin", "").lower() == "true",
        body=body.strip(),
    )


def _safe_dirname(name: str) -> str:
    cleaned = _ILLEGAL_DIR.sub("_", name).strip(" .")
    cleaned = re.sub(r"\s+", "-", cleaned)
    return cleaned[:60] or "skill"


def _compose(name: str, description: str, body: str) -> str:
    clean_description = " ".join(description.split())
    return (
        "---\n"
        f"name: {name}\n"
        f"description: {clean_description}\n"
        "---\n\n"
        f"{body.strip()}\n"
    )


class SkillLibrary:
    def __init__(self, settings, config_store=None, builtin_dir: Path | None = None) -> None:
        self.settings = settings
        self.config_store = config_store
        self.builtin_dir = builtin_dir or (Path(__file__).resolve().parent / "builtin_skills")

    @property
    def user_dir(self) -> Path:
        return Path(self.settings.data_dir) / "ai" / "skills"

    def _disabled(self) -> set[str]:
        if self.config_store is None:
            return set()
        return set(self.config_store.public_config().get("disabled_skills", []))

    def _discover(self) -> dict[str, Skill]:
        found: dict[str, Skill] = {}
        for root, builtin in ((self.builtin_dir, True), (self.user_dir, False)):
            if not root.exists():
                continue
            for directory in sorted(root.iterdir()):
                if not directory.is_dir():
                    continue
                skill_file = directory / SKILL_FILE
                if not skill_file.exists():
                    continue
                skill = load_skill(skill_file, builtin=builtin)
                if skill is None:
                    continue
                if skill.name in found:
                    # Built-in wins on name collision; imported duplicate names
                    # are rejected at import time.
                    continue
                found[skill.name] = Skill(
                    name=skill.name,
                    description=skill.description,
                    path=skill.path,
                    builtin=skill.builtin,
                )
        return found

    def list_skills(self) -> dict[str, Any]:
        disabled = self._disabled()
        items: list[dict[str, Any]] = []
        for skill in sorted(self._discover().values(), key=lambda item: (not item.builtin, item.name)):
            items.append(
                {
                    "name": skill.name,
                    "description": skill.description,
                    "builtin": skill.builtin,
                    "enabled": skill.name not in disabled,
                    "source": "builtin" if skill.builtin else "custom",
                }
            )
        return {
            "items": items,
            "builtin_count": sum(1 for item in items if item["builtin"]),
            "custom_count": sum(1 for item in items if not item["builtin"]),
            "enabled_count": sum(1 for item in items if item["enabled"]),
            "directories": {"user": str(self.user_dir)},
            "note": (
                "技能是一个包含 SKILL.md（frontmatter: name / description + 正文操作指南）的目录；"
                "提示词中只注入名称与描述，正文在需要时由 skill_read 工具按需加载。"
                "内置技能随安装包提供；自定义技能保存在本机 data/ai/skills/，可从 zip 导入。"
            ),
        }

    def catalog(self, enabled_only: bool = True) -> str:
        disabled = self._disabled()
        lines = []
        for skill in sorted(self._discover().values(), key=lambda item: item.name):
            if enabled_only and skill.name in disabled:
                continue
            lines.append(f"- {skill.name}：{skill.description}")
        return "\n".join(lines) if lines else "（当前没有启用的技能）"

    def read_body(self, name: str) -> str:
        skill = self._discover().get(name)
        if skill is None:
            raise NotFoundError(f"未找到技能：{name}")
        fresh = load_skill(skill.path, builtin=skill.builtin)
        if fresh is None:
            raise ServiceError(f"技能 {name} 读取失败")
        return fresh.body

    def get_skill(self, name: str) -> dict[str, Any]:
        skill = self._discover().get(name)
        if skill is None:
            raise NotFoundError(f"未找到技能：{name}")
        fresh = load_skill(skill.path, builtin=skill.builtin)
        if fresh is None:
            raise ServiceError(f"技能 {name} 读取失败")
        disabled = self._disabled()
        return {
            "name": fresh.name,
            "description": fresh.description,
            "builtin": fresh.builtin,
            "enabled": fresh.name not in disabled,
            "body": fresh.body,
        }

    def set_enabled(self, name: str, enabled: bool) -> dict[str, Any]:
        skills = self._discover()
        if name not in skills:
            raise NotFoundError(f"未找到技能：{name}")
        disabled = self._disabled()
        if enabled:
            disabled.discard(name)
        else:
            disabled.add(name)
        if self.config_store is not None:
            self.config_store.set_disabled_skills(sorted(disabled))
        return {"name": name, "enabled": enabled}

    def delete_skill(self, name: str) -> dict[str, Any]:
        skill = self._discover().get(name)
        if skill is None:
            raise NotFoundError(f"未找到技能：{name}")
        if skill.builtin:
            raise ServiceError("内置技能不能删除，可在技能列表中停用")
        shutil.rmtree(skill.directory, ignore_errors=True)
        if self.config_store is not None:
            disabled = self._disabled()
            disabled.discard(name)
            self.config_store.set_disabled_skills(sorted(disabled))
        return {"removed": True, "name": name}

    def import_zip(self, filename: str, content_base64: str) -> dict[str, Any]:
        if not re.search(r"\.zip$", str(filename or ""), re.I):
            raise ServiceError("仅支持导入 .zip 技能包")
        try:
            raw = base64.b64decode(str(content_base64 or ""), validate=True)
        except (binascii.Error, ValueError):
            raise ServiceError("技能包内容不是有效的 base64")
        if not raw:
            raise ServiceError("技能包为空")
        if len(raw) > MAX_ZIP_BYTES:
            raise ServiceError("技能包过大（上限 2 MB）")
        try:
            archive = zipfile.ZipFile(io.BytesIO(raw))
        except zipfile.BadZipFile:
            raise ServiceError("无法读取 zip：文件格式无效")
        with archive:
            infos = [info for info in archive.infolist() if not info.is_dir()]
            if not infos:
                raise ServiceError("zip 中没有文件")
            if len(infos) > MAX_SKILL_FILES:
                raise ServiceError(f"技能包文件数过多（上限 {MAX_SKILL_FILES}）")
            if sum(info.file_size for info in infos) > MAX_UNCOMPRESSED_BYTES:
                raise ServiceError("技能包解压后体积过大")
            # Normalize paths and protect against zip-slip / symlinks.
            cleaned: list[tuple[zipfile.ZipInfo, Path]] = []
            for info in infos:
                name = info.filename.replace("\\", "/")
                if name.startswith("/") or re.match(r"^[A-Za-z]:", name):
                    raise ServiceError("技能包包含非法绝对路径")
                parts = [part for part in name.split("/") if part not in ("", ".")]
                if not parts or any(part == ".." for part in parts):
                    raise ServiceError("技能包包含非法路径（..）")
                mode = (info.external_attr >> 16) & 0o170000
                if mode == 0o120000:
                    raise ServiceError("技能包不能包含符号链接")
                if Path(parts[-1]).suffix.lower() not in ALLOWED_SUFFIXES:
                    raise ServiceError(f"技能包包含不支持的文件类型：{parts[-1]}")
                cleaned.append((info, Path(*parts)))

            skill_md_paths = [rel for _info, rel in cleaned if rel.name.upper() == SKILL_FILE.upper()]
            if not skill_md_paths:
                raise ServiceError("技能包中未找到 SKILL.md（需顶层文件夹含 SKILL.md，或 zip 最外层直接是 SKILL.md）")
            if len(skill_md_paths) > 1:
                raise ServiceError("技能包中包含多个 SKILL.md，请一个 zip 只放一个技能")
            skill_md = skill_md_paths[0]
            prefix = skill_md.parent
            if len(prefix.parts) > 1:
                raise ServiceError("SKILL.md 只能位于 zip 顶层目录或其下一层文件夹")
            try:
                skill_text = archive.read(
                    next(info for info, rel in cleaned if rel == skill_md)
                ).decode("utf-8")
            except (UnicodeDecodeError, KeyError):
                raise ServiceError("SKILL.md 需为 UTF-8 文本")
            if len(skill_text) > MAX_SKILL_BODY:
                raise ServiceError("SKILL.md 过长（上限约 60 KB）")
            meta, body = parse_frontmatter(skill_text)
            name = str(meta.get("name") or "").strip()
            description = str(meta.get("description") or "").strip()
            if not name or not _NAME_RE.fullmatch(name):
                raise ServiceError("SKILL.md 需在 frontmatter 中提供 1–60 字符的 name（字母/数字/中文/空格/-/_）")
            if not description or len(description) > 600:
                raise ServiceError("SKILL.md 需在 frontmatter 中提供 1–600 字符的 description")
            if not body.strip():
                raise ServiceError("SKILL.md 正文不能为空")
            existing = self._discover()
            if name in existing:
                source = "内置技能" if existing[name].builtin else "已存在同名技能"
                raise ServiceError(f"{source}「{name}」，不能重复导入")
            total_size = 0
            normalized: list[tuple[Path, bytes]] = []
            for info, rel in cleaned:
                sub = rel.relative_to(prefix) if prefix != Path(".") else rel
                if sub == Path(SKILL_FILE) or sub.name.upper() == SKILL_FILE.upper():
                    continue
                if not sub.parts:
                    continue
                data = archive.read(info)
                total_size += len(data)
                if total_size > MAX_SKILL_TOTAL:
                    raise ServiceError("技能包文本资源总大小过大")
                normalized.append((sub, data))
            target = self.user_dir / _safe_dirname(name)
            if target.exists():
                raise ServiceError(f"技能目录已存在：{target.name}")
            self.user_dir.mkdir(parents=True, exist_ok=True)
            staging = Path(tempfile.mkdtemp(prefix="skill-", dir=self.user_dir))
            try:
                (staging / SKILL_FILE).write_text(
                    _compose(name, description, body), encoding="utf-8", newline="\n"
                )
                for sub, data in normalized:
                    destination = staging / sub
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    destination.write_bytes(data)
                staging.replace(target)
            except Exception:
                shutil.rmtree(staging, ignore_errors=True)
                raise
        return {
            "imported": True,
            "name": name,
            "description": description,
            "builtin": False,
            "enabled": True,
            "files": 1 + len(normalized),
        }
