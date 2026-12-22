"""Local backup / restore for Phase 4 daily-loop data (S4-008).

Exports a single JSON document containing the learner's local data (watchlist,
alert rules/settings, screener pool/presets, saved daily reviews, decision
journal, learning progress, local "my funds" and optionally experiment archive
records) and imports it back in ``merge`` or ``replace`` mode. Everything stays
on this machine; no broker/account data exists in Trade Game and nothing is
uploaded. Version 2 adds the ``funds`` section; version 1 backups remain
importable.
"""

from __future__ import annotations

import copy
import json
import re
from pathlib import Path
from typing import Any

from ..config import APP_NAME, APP_VERSION, Settings
from ..errors import ServiceError
from ..providers import iso_now
from ..realtime import now_shanghai
from .store import read_json, write_json, write_text

BACKUP_FORMAT = "tradegame-backup"
BACKUP_VERSION = 2
SUPPORTED_BACKUP_VERSIONS = {1, 2}
EXP_ID_RE = re.compile(r"^exp-[A-Za-z0-9-]{6,40}$")
EXP_KINDS = {"factor", "attribution", "strategy", "event"}
KNOWN_SECTIONS = (
    "watchlist",
    "alerts",
    "screener",
    "reviews",
    "journal",
    "learning",
    "funds",
    "experiments",
)


def _to_dict(payload: Any) -> dict[str, Any]:
    if isinstance(payload, dict):
        return dict(payload)
    if hasattr(payload, "model_dump"):
        try:
            return dict(payload.model_dump())
        except Exception:  # noqa: BLE001
            pass
    return {
        key: getattr(payload, key)
        for key in ("mode", "backup")
        if hasattr(payload, key)
    }


def _bool_flag(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return False


class BackupService:
    """Export/import the local daily-loop data as one versioned JSON backup."""

    def __init__(
        self,
        settings: Settings,
        watchlist,
        alerts,
        screener,
        review,
        journal,
        learning,
        experiments=None,
        funds=None,
    ) -> None:
        self.settings = settings
        self.watchlist = watchlist
        self.alerts = alerts
        self.screener = screener
        self.review = review
        self.journal = journal
        self.learning = learning
        self.experiments = experiments
        self.funds = funds

    @property
    def experiments_dir(self) -> Path:
        return Path(self.settings.data_dir) / "experiments"

    # ----------------------------------------------------------------- export
    def _export_experiment_records(self) -> list[dict[str, Any]]:
        directory = self.experiments_dir
        if not directory.exists():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(directory.glob("exp-*.json")):
            if not EXP_ID_RE.fullmatch(path.stem):
                continue
            record = read_json(path, None)
            if (
                isinstance(record, dict)
                and str(record.get("id") or "") == path.stem
                and record.get("kind") in EXP_KINDS
            ):
                records.append(record)
        return records

    def export(self, include_experiments: bool = False) -> dict[str, Any]:
        include_exp = _bool_flag(include_experiments)
        exported_at = iso_now()
        watchlist = self.watchlist.export_data()
        alerts = self.alerts.export_data()
        screener = self.screener.export_data()
        review_records = self.review.export_records()
        journal_entries = self.journal.export_entries()
        learning = self.learning.export_data()
        my_funds = self.funds.export_my_funds_data() if self.funds is not None else []
        sections: dict[str, Any] = {
            "watchlist": {
                "symbols": copy.deepcopy(watchlist.get("symbols", [])),
                "meta": copy.deepcopy(watchlist.get("meta", {})),
            },
            "alerts": alerts,
            "screener": screener,
            "reviews": {"records": review_records},
            "journal": {"entries": journal_entries},
            "learning": learning,
            "funds": {"items": my_funds},
        }
        includes = ["watchlist", "alerts", "screener", "reviews", "journal", "learning", "funds"]
        counts: dict[str, int] = {
            "watchlist": len(sections["watchlist"]["symbols"]),
            "alerts_rules": len(alerts.get("rules", [])),
            "screener_pool": len(screener.get("pool", {}).get("symbols", [])),
            "screener_presets": len(screener.get("presets", [])),
            "reviews": len(review_records),
            "journal": len(journal_entries),
            "learning_tasks": len(learning.get("tasks", [])),
            "learning_quizzes": len(learning.get("quizzes", [])),
            "learning_concepts": len(learning.get("concepts_read", [])),
            "learning_chapters": len(learning.get("chapters_read", [])),
            "my_funds": len(my_funds),
        }
        if include_exp:
            experiment_records = self._export_experiment_records()
            sections["experiments"] = {"records": experiment_records}
            includes.append("experiments")
            counts["experiments"] = len(experiment_records)
        backup = {
            "format": BACKUP_FORMAT,
            "version": BACKUP_VERSION,
            "app": APP_NAME,
            "app_version": APP_VERSION,
            "exported_at": exported_at,
            "disclaimer": (
                "Trade Game 本机学习数据备份；不包含券商账户、真实资金或持仓信息；"
                "导入前请核对分区内容，导入不会上传任何数据，也不构成投资建议。"
            ),
            "sections": sections,
        }
        content = json.dumps(backup, ensure_ascii=False, indent=2)
        stamp = now_shanghai().strftime("%Y%m%d-%H%M%S")
        return {
            "ok": True,
            "filename": f"tradegame-backup-{stamp}.json",
            "format": "json",
            "content_type": "application/json;charset=utf-8",
            "exported_at": exported_at,
            "includes": includes,
            "counts": counts,
            "size_bytes": len(content.encode("utf-8")),
            "content": content,
            "note": (
                "备份仅保存在本机（由浏览器下载）；包含自选、预警规则/设置、"
                "关注池/选股方案、复盘、决策日志、学习进度与「我的基金」，"
                "实验档案需勾选后才包含；兼容导入旧版 v1 备份。"
            ),
        }

    # ----------------------------------------------------------------- import
    def _current_counts(self) -> dict[str, int]:
        learning = self.learning.get_progress()
        return {
            "watchlist": self.watchlist.count(),
            "alerts_rules": len(self.alerts.list_rules()["rules"]),
            "screener_pool": len(self.screener.get_pool()["symbols"]),
            "screener_presets": self.screener.list_presets()["total"],
            "reviews": self.review.list_saved(limit=1)["total"],
            "journal": self.journal.list_entries(limit=1)["all_total"],
            "learning_tasks": len(learning["tasks"]),
            "learning_quizzes": len(learning["quizzes"]),
            "learning_concepts": len(learning["concepts_read"]),
            "learning_chapters": len(learning["chapters_read"]),
            "my_funds": len(self.funds.export_my_funds_data()) if self.funds is not None else 0,
            "experiments": self._count_experiments(),
        }

    def _count_experiments(self) -> int:
        directory = self.experiments_dir
        if not directory.exists():
            return 0
        return sum(
            1
            for path in directory.glob("exp-*.json")
            if EXP_ID_RE.fullmatch(path.stem)
        )

    def _import_experiments(self, raw: Any, mode: str) -> dict[str, Any]:
        if not isinstance(raw, dict) or not isinstance(raw.get("records"), list):
            return {
                "imported": 0,
                "skipped": [{"item": "experiments", "reason": "结构无效（records 需为数组）"}],
                "total": self._count_experiments(),
            }
        records_raw = raw.get("records")[:300]
        skipped: list[dict[str, str]] = []
        valid: list[dict[str, Any]] = []
        seen: set[str] = set()
        for index, item in enumerate(records_raw):
            label = f"experiment#{index + 1}"
            if not isinstance(item, dict):
                skipped.append({"item": label, "reason": "实验档案需为对象"})
                continue
            exp_id = str(item.get("id") or "").strip()
            label = exp_id or label
            if not EXP_ID_RE.fullmatch(exp_id):
                skipped.append({"item": label, "reason": "实验档案 ID 格式无效"})
                continue
            if item.get("kind") not in EXP_KINDS:
                skipped.append({"item": label, "reason": "未知实验档案类型"})
                continue
            if not str(item.get("title") or "").strip():
                skipped.append({"item": label, "reason": "实验档案缺少标题"})
                continue
            if not isinstance(item.get("result"), dict):
                skipped.append({"item": label, "reason": "实验档案缺少结果数据"})
                continue
            if exp_id in seen:
                skipped.append({"item": label, "reason": "同一备份中存在重复 ID"})
                continue
            seen.add(exp_id)
            valid.append(copy.deepcopy(item))
        directory = self.experiments_dir
        directory.mkdir(parents=True, exist_ok=True)
        existing_ids = {
            path.stem for path in directory.glob("exp-*.json") if EXP_ID_RE.fullmatch(path.stem)
        } if directory.exists() else set()
        if mode == "replace":
            if records_raw and not valid:
                return {
                    "imported": 0,
                    "skipped": skipped + [{"item": "experiments", "reason": "替换列表全部无效，已保留原实验档案"}],
                    "total": len(existing_ids),
                    "preserved": True,
                }
            for path in list(directory.glob("*")):
                if path.is_file() and path.suffix in {".json", ".md"} and EXP_ID_RE.fullmatch(path.stem):
                    path.unlink(missing_ok=True)
            existing_ids = set()
        applied: list[dict[str, Any]] = []
        for record in valid:
            exp_id = record["id"]
            if mode == "merge" and exp_id in existing_ids:
                skipped.append({"item": exp_id, "reason": "已存在相同 ID（merge 不覆盖）"})
                continue
            write_json(directory / f"{exp_id}.json", record)
            if self.experiments is not None:
                try:
                    markdown = self.experiments.render_markdown(record)
                except Exception:  # noqa: BLE001 - keep JSON even if a legacy record cannot render
                    markdown = (
                        f"# {record.get('title') or exp_id}\n\n"
                        "（备份恢复的记录；Markdown 自动重算失败，请在实验档案页查看原始 JSON 或删除后重新保存。）\n"
                    )
                try:
                    write_text(directory / f"{exp_id}.md", markdown)
                except Exception:  # noqa: BLE001 - md is best-effort
                    pass
            existing_ids.add(exp_id)
            applied.append(record)
        return {
            "imported": len(applied),
            "skipped": skipped,
            "total": len(existing_ids),
        }

    def import_data(self, payload: Any) -> dict[str, Any]:
        raw = _to_dict(payload)
        mode = str(raw.get("mode") or "merge").strip().lower()
        if mode not in {"merge", "replace"}:
            raise ServiceError("mode 仅支持 merge（合并）或 replace（覆盖）")
        backup = raw.get("backup")
        if not isinstance(backup, dict):
            raise ServiceError("备份内容无效：backup 需为 JSON 对象")
        if (
            backup.get("format") != BACKUP_FORMAT
            or backup.get("version") not in SUPPORTED_BACKUP_VERSIONS
        ):
            raise ServiceError(
                "备份文件格式不匹配：需为 Trade Game 备份 JSON（format=tradegame-backup，version=1 或 2）"
            )
        sections = backup.get("sections")
        if not isinstance(sections, dict):
            raise ServiceError("备份文件缺少 sections 对象")
        present = [name for name in KNOWN_SECTIONS if name in sections]
        if not present:
            raise ServiceError(
                "备份文件没有可导入的分区（watchlist/alerts/screener/reviews/journal/learning/funds/experiments）"
            )

        imported_at = iso_now()
        skipped: list[dict[str, str]] = []
        summary: dict[str, Any] = {}
        applied_sections: list[str] = []
        warnings: list[str] = []

        def add_skipped(section: str, items: list[Any]) -> None:
            for item in items:
                if isinstance(item, dict):
                    skipped.append(
                        {
                            "section": section,
                            "item": str(item.get("item") or "")[:80],
                            "reason": str(item.get("reason") or "")[:200],
                        }
                    )

        # 1. watchlist first so alert/screener references resolve against restored groups.
        if "watchlist" in sections:
            section = sections.get("watchlist")
            if not isinstance(section, dict) or not isinstance(section.get("symbols"), list):
                add_skipped("watchlist", [{"item": "watchlist", "reason": "结构无效（symbols 需为数组）"}])
            else:
                before = self.watchlist.export_data()
                raw_symbols = [item for item in section.get("symbols")[:300] if isinstance(item, str)]
                meta_raw = section.get("meta") if isinstance(section.get("meta"), dict) else {}
                meta = {
                    symbol: dict(entry)
                    for symbol, entry in meta_raw.items()
                    if isinstance(symbol, str) and isinstance(entry, dict)
                }
                result = self.watchlist.import_data(raw_symbols, meta, mode)
                imported_symbols = int(result.get("imported") or 0)
                if mode == "replace" and raw_symbols and imported_symbols == 0:
                    self.watchlist.import_data(before["symbols"], before["meta"], "replace")
                    add_skipped(
                        "watchlist",
                        [{"item": "watchlist", "reason": "替换列表全部无效，已保留原自选"}],
                    )
                    imported_symbols = 0
                add_skipped(
                    "watchlist",
                    [{"item": str(sym), "reason": "无法识别的标的或超出上限"} for sym in result.get("skipped", [])],
                )
                summary["watchlist"] = {
                    "imported": imported_symbols,
                    "total": self.watchlist.count(),
                }
                applied_sections.append("watchlist")

        if "alerts" in sections:
            result = self.alerts.import_data(sections.get("alerts"), mode)
            add_skipped("alerts", result.get("skipped", []))
            summary["alerts"] = {
                "imported": int(result.get("imported") or 0),
                "total": int(result.get("total_rules") or 0),
            }
            applied_sections.append("alerts")

        if "screener" in sections:
            result = self.screener.import_data(sections.get("screener"), mode)
            add_skipped("screener", result.get("skipped", []))
            imported = result.get("imported") if isinstance(result.get("imported"), dict) else {}
            summary["screener"] = {
                "imported": imported,
                "pool_total": int(result.get("total_pool") or 0),
                "presets_total": int(result.get("total_presets") or 0),
            }
            applied_sections.append("screener")

        if "reviews" in sections:
            result = self.review.import_data(sections.get("reviews"), mode)
            add_skipped("reviews", result.get("skipped", []))
            summary["reviews"] = {"imported": int(result.get("imported") or 0), "total": int(result.get("total") or 0)}
            applied_sections.append("reviews")

        if "journal" in sections:
            result = self.journal.import_data(sections.get("journal"), mode)
            add_skipped("journal", result.get("skipped", []))
            summary["journal"] = {"imported": int(result.get("imported") or 0), "total": int(result.get("total") or 0)}
            applied_sections.append("journal")

        if "learning" in sections:
            result = self.learning.import_data(sections.get("learning"), mode)
            add_skipped("learning", result.get("skipped", []))
            summary["learning"] = {
                "imported": result.get("imported", {}),
                "tasks_total": len(self.learning.get_progress()["tasks"]),
            }
            applied_sections.append("learning")

        if "funds" in sections:
            if self.funds is None:
                add_skipped("funds", [{"item": "funds", "reason": "基金服务不可用，未导入我的基金"}])
            else:
                result = self.funds.import_my_funds_data(sections.get("funds"), mode)
                add_skipped("funds", result.get("skipped", []))
                summary["funds"] = {
                    "imported": int(result.get("imported") or 0),
                    "total": int(result.get("total") or 0),
                }
                applied_sections.append("funds")

        if "experiments" in sections:
            result = self._import_experiments(sections.get("experiments"), mode)
            add_skipped("experiments", result.get("skipped", []))
            summary["experiments"] = {
                "imported": int(result.get("imported") or 0),
                "total": int(result.get("total") or 0),
            }
            applied_sections.append("experiments")

        ignored = [key for key in sections if key not in KNOWN_SECTIONS]
        if ignored:
            warnings.append("备份中含未识别的分区，已忽略：" + "、".join(str(x) for x in ignored[:8]))
        if skipped:
            warnings.append("部分条目无效已进入 skipped，原有文件未被破坏；请核对后再决定是否重新导入。")
        return {
            "ok": True,
            "mode": mode,
            "imported_at": imported_at,
            "backup_exported_at": backup.get("exported_at"),
            "applied_sections": applied_sections,
            "sections": summary,
            "skipped": skipped,
            "warnings": warnings,
            "counts": self._current_counts(),
            "note": (
                "导入只写入本机数据文件；merge 保留现有数据并追加/跳过冲突，"
                "replace 会替换备份中出现的分区。导入不会连接券商或上传任何数据。"
            ),
        }
