from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
from tradegame_backend.daily.learning import LearningService
from tradegame_backend.main import create_app


@pytest.fixture()
def client(tmp_path):
    docs_dir = tmp_path / "docs"
    docs_dir.mkdir()
    (docs_dir / "00-demo.md").write_text(
        "---\ntitle: 示例章节\norder: 1\nsummary: 用于测试的章节\ncategory: 入门\n---\n\n# 示例章节\n\n正文内容。\n",
        encoding="utf-8",
    )
    settings = Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=True)
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_learning_progress_validation_update_and_persistence(client):
    services = client.app.state.services

    initial = client.get("/api/daily/learning/progress")
    assert initial.status_code == 200
    body = initial.json()
    assert body["tasks"] == [] and body["quizzes"] == []
    assert body["concepts_read"] == [] and body["chapters_read"] == []
    assert body["task_ids"] == [
        "week1-day1",
        "week1-day2",
        "week1-day3",
        "week1-day4",
        "week1-day5",
        "week1-day6",
    ]
    assert body["counts"]["tasks_done"] == 0
    assert "仅保存在本机" in body["note"] and "不代表掌握" in body["note"]

    invalid = [
        {"tasks": "week1-day1"},
        {"tasks": [{"id": "week1-day9"}]},
        {"tasks": [{"id": "week1-day1", "done_at": 123}]},
        {"quizzes": {"id": "00-demo#q1"}},
        {"quizzes": [{"id": "bad"}]},
        {"quizzes": [{"id": "00-demo#q1", "answer": "x" * 2001}]},
        {"quizzes": [{"id": "00-demo#q1", "correct": "yes"}]},
        {"quizzes": [{"id": "00-demo#q1", "attempts": -1}]},
        {"quizzes": [{"id": "00-demo#q1", "attempts": True}]},
        {"concepts_read": "macd"},
        {"concepts_read": ["Bad_ID"]},
        {"chapters_read": [123]},
        {"chapters_read": ["Bad Slug"]},
    ]
    for payload in invalid:
        response = client.patch("/api/daily/learning/progress", json=payload)
        assert response.status_code == 400, (payload, response.status_code, response.text)

    # Partial updates preserve other fields; duplicates are removed and tasks sorted.
    first = client.patch(
        "/api/daily/learning/progress",
        json={"chapters_read": ["01-market-and-rules", "00-start-here", "00-start-here"]},
    )
    assert first.status_code == 200
    first_body = first.json()
    assert first_body["chapters_read"] == ["01-market-and-rules", "00-start-here"]
    assert first_body["tasks"] == []

    second = client.patch(
        "/api/daily/learning/progress",
        json={
            "concepts_read": ["macd", "rsi", "macd"],
            "tasks": [
                {"id": "week1-day3", "done_at": "2026-12-20T01:02:03+00:00"},
                "week1-day1",
            ],
        },
    )
    assert second.status_code == 200
    second_body = second.json()
    assert [item["id"] for item in second_body["tasks"]] == ["week1-day1", "week1-day3"]
    assert second_body["tasks"][0]["done_at"]
    assert second_body["tasks"][1]["done_at"] == "2026-12-20T01:02:03+00:00"
    assert second_body["concepts_read"] == ["macd", "rsi"]
    assert second_body["chapters_read"] == ["01-market-and-rules", "00-start-here"]

    third = client.patch(
        "/api/daily/learning/progress",
        json={
            "quizzes": [
                {
                    "id": "00-demo#q1",
                    "answer": "演示数据不能作为投资依据",
                    "correct": True,
                    "attempts": 1,
                    "last_at": "2026-12-20T02:00:00+00:00",
                },
                {"id": "00-demo#q2", "answer": "先做最小实验", "attempts": 2},
            ]
        },
    )
    assert third.status_code == 200
    third_body = third.json()
    assert len(third_body["quizzes"]) == 2
    assert third_body["quizzes"][0]["correct"] is True
    assert third_body["quizzes"][1]["correct"] is None
    assert third_body["quizzes"][1]["attempts"] == 2
    assert third_body["quizzes"][1]["last_at"]
    assert third_body["counts"]["quizzes_recorded"] == 2
    assert third_body["counts"]["quizzes_correct"] == 1
    assert third_body["tasks"] == second_body["tasks"]  # untouched by partial PATCH

    # Persisted JSON and a fresh service instance read the same state.
    path = services.learning.path
    assert path.exists()
    saved = json.loads(path.read_text(encoding="utf-8"))
    assert saved["version"] == 1 and len(saved["tasks"]) == 2
    restarted = LearningService(services.settings).get_progress()
    assert restarted["chapters_read"] == ["01-market-and-rules", "00-start-here"]
    assert restarted["quizzes"][0]["answer"] == "演示数据不能作为投资依据"

    # Explicit empty lists reset only those fields.
    reset = client.patch(
        "/api/daily/learning/progress",
        json={"tasks": [], "quizzes": [], "concepts_read": [], "chapters_read": []},
    )
    assert reset.status_code == 200
    assert reset.json()["counts"]["tasks_done"] == 0
    assert reset.json()["quizzes"] == [] and reset.json()["chapters_read"] == []


def _seed_backup_data(client):
    services = client.app.state.services
    services.watchlist.import_data(
        ["sh.510300", "sh.600036"],
        {"sh.600036": {"group": "银行", "note": "备份测试", "tags": ["测试"]}},
        "replace",
    )
    rule = services.alerts.create_rule(
        {
            "name": "价格关注",
            "enabled": True,
            "scope": {"type": "symbol", "symbols": ["sh.600519"], "groups": []},
            "type": "price_below",
            "params": {"value": 500},
            "cooldown_minutes": 60,
            "note": "备份测试规则",
        }
    )["rule"]
    services.alerts.update_settings({"desktop_notify": True})
    services.screener.update_pool({"action": "clear"})
    services.screener.update_pool({"action": "add", "symbols": ["sh.600519", "sz.300750"]})
    preset = services.screener.save_preset(
        {
            "name": "测试方案",
            "note": "备份方案",
            "pool": {"type": "watchlist"},
            "conditions": [{"field": "pct_chg", "op": ">=", "value": 0}],
            "sort": {"field": "pct_chg", "order": "desc"},
            "limit": 10,
        }
    )["preset"]
    review = client.post(
        "/api/daily/review/save",
        json={
            "date": "2026-12-18",
            "markdown": "# 每日复盘 · 2026-12-18\n\n## 我的记录\n备份测试内容",
            "auto_markdown": "# 每日复盘 · 2026-12-18",
            "my_notes": "手写复盘内容",
            "sections": {"indices": {"status": "ok"}},
            "data_meta": {"source": "local"},
            "caveats": ["仅用于测试"],
            "is_demo": False,
            "stale": False,
            "trade_date": "2026-12-18",
            "source": "local",
            "source_label": "本机复盘",
        },
    )
    assert review.status_code == 200, review.text
    entry = client.post(
        "/api/daily/journal/entries",
        json={
            "date": "2026-12-18",
            "kind": "decision",
            "title": "备份日志",
            "body": "写下理由与退出条件：止损位。",
            "emotion": 3,
            "followed_plan": True,
            "tags": ["复盘"],
        },
    ).json()["entry"]
    learning = client.patch(
        "/api/daily/learning/progress",
        json={
            "tasks": [{"id": "week1-day1", "done_at": "2026-12-20T01:00:00+00:00"}],
            "quizzes": [
                {
                    "id": "00-start-here#q1",
                    "answer": "演示数据",
                    "correct": True,
                    "attempts": 1,
                    "last_at": "2026-12-20T01:00:00+00:00",
                }
            ],
            "concepts_read": ["macd"],
            "chapters_read": ["00-start-here"],
        },
    )
    assert learning.status_code == 200

    funds_seed = services.funds.import_my_funds_data(
        {
            "items": [
                {
                    "code": "009265",
                    "name": "测试我的基金",
                    "category": "主动权益",
                    "company": "测试基金公司",
                    "fund_type": "混合型",
                    "benchmark": "测试基准",
                    "fee_rate": 0.012,
                    "risk": "中高风险",
                    "managers": ["张三"],
                    "added_at": "2026-12-20T01:00:00+00:00",
                }
            ]
        },
        "replace",
    )
    assert funds_seed["imported"] == 1

    exp_dir = services.settings.data_dir / "experiments"
    exp_dir.mkdir(parents=True, exist_ok=True)
    exp_id = "exp-20261220-000001-abc123"
    record = {
        "id": exp_id,
        "kind": "factor",
        "title": "测试实验档案",
        "created_at": "2026-12-20T01:00:00+00:00",
        "request": {},
        "summary": {},
        "result": {},
    }
    (exp_dir / f"{exp_id}.json").write_text(json.dumps(record, ensure_ascii=False, indent=2), encoding="utf-8")
    (exp_dir / f"{exp_id}.md").write_text("# 测试实验档案\n", encoding="utf-8")
    return {"rule": rule, "preset": preset, "entry": entry, "exp_id": exp_id}


def test_backup_export_replace_roundtrip_and_experiments(client):
    services = client.app.state.services
    seeded = _seed_backup_data(client)

    plain = client.get("/api/daily/backup/export")
    assert plain.status_code == 200
    envelope = plain.json()
    assert envelope["ok"] is True and envelope["filename"].endswith(".json")
    assert "experiments" not in envelope["includes"]
    assert envelope["counts"]["watchlist"] == 2
    assert envelope["counts"]["alerts_rules"] == 1
    assert envelope["counts"]["screener_pool"] == 2
    assert envelope["counts"]["screener_presets"] == 1
    assert envelope["counts"]["reviews"] == 1 and envelope["counts"]["journal"] == 1
    assert envelope["counts"]["learning_tasks"] == 1
    assert envelope["counts"]["my_funds"] == 1
    assert "funds" in envelope["includes"]
    plain_backup = json.loads(envelope["content"])
    assert plain_backup["format"] == "tradegame-backup" and plain_backup["version"] == 2
    assert "experiments" not in plain_backup["sections"]
    assert plain_backup["sections"]["funds"]["items"][0]["code"] == "009265"
    assert "不包含券商账户" in plain_backup["disclaimer"]

    with_exp = client.get("/api/daily/backup/export", params={"include_experiments": "true"})
    assert with_exp.status_code == 200
    payload = with_exp.json()
    assert "experiments" in payload["includes"] and payload["counts"]["experiments"] == 1
    backup = json.loads(payload["content"])
    assert backup["sections"]["experiments"]["records"][0]["id"] == seeded["exp_id"]

    # Mutate/clear every section so restore is meaningful.
    services.watchlist.import_data(["sh.510300"], {}, "replace")
    client.delete(f"/api/daily/alerts/rules/{seeded['rule']['id']}")
    services.alerts.update_settings({"desktop_notify": False})
    client.delete(f"/api/daily/screener/presets/{seeded['preset']['id']}")
    services.screener.update_pool({"action": "clear"})
    assert client.delete("/api/daily/review/2026-12-18").status_code == 200
    assert client.delete(f"/api/daily/journal/entries/{seeded['entry']['id']}").status_code == 200
    client.patch(
        "/api/daily/learning/progress",
        json={"tasks": [], "quizzes": [], "concepts_read": [], "chapters_read": []},
    )
    services.funds.import_my_funds_data({"items": []}, "replace")
    (services.settings.data_dir / "experiments" / f"{seeded['exp_id']}.json").unlink()
    (services.settings.data_dir / "experiments" / f"{seeded['exp_id']}.md").unlink()
    assert client.get("/api/daily/backup/export", params={"include_experiments": "true"}).json()["counts"]["experiments"] == 0

    restored = client.post("/api/daily/backup/import", json={"mode": "replace", "backup": backup})
    assert restored.status_code == 200, restored.text
    result = restored.json()
    assert result["ok"] is True and result["mode"] == "replace"
    assert result["skipped"] == []
    assert set(result["applied_sections"]) == {
        "watchlist",
        "alerts",
        "screener",
        "reviews",
        "journal",
        "learning",
        "funds",
        "experiments",
    }
    counts = result["counts"]
    assert counts["watchlist"] == 2 and counts["alerts_rules"] == 1
    assert counts["screener_pool"] == 2 and counts["screener_presets"] == 1
    assert counts["reviews"] == 1 and counts["journal"] == 1
    assert counts["learning_tasks"] == 1 and counts["learning_quizzes"] == 1
    assert counts["learning_concepts"] == 1 and counts["learning_chapters"] == 1
    assert counts["my_funds"] == 1
    assert counts["experiments"] == 1

    watch = services.watchlist.export_data()
    assert watch["symbols"] == ["sh.510300", "sh.600036"]
    assert watch["meta"]["sh.600036"]["group"] == "银行"
    rules = client.get("/api/daily/alerts/rules").json()
    assert rules["settings"]["desktop_notify"] is True
    assert len(rules["rules"]) == 1 and rules["rules"][0]["name"] == "价格关注"
    pool = client.get("/api/daily/screener/pool").json()
    assert pool["symbols"] == ["sh.600519", "sz.300750"]
    presets = client.get("/api/daily/screener/presets").json()
    assert presets["total"] == 1 and presets["presets"][0]["name"] == "测试方案"
    saved_review = client.get("/api/daily/review/2026-12-18").json()
    assert saved_review["my_notes"] == "手写复盘内容"
    journal = client.get("/api/daily/journal/entries").json()
    assert journal["all_total"] == 1 and journal["items"][0]["title"] == "备份日志"
    learning = client.get("/api/daily/learning/progress").json()
    assert [t["id"] for t in learning["tasks"]] == ["week1-day1"]
    assert learning["quizzes"][0]["correct"] is True
    assert learning["concepts_read"] == ["macd"] and learning["chapters_read"] == ["00-start-here"]
    restored_funds = services.funds.export_my_funds_data()
    assert len(restored_funds) == 1
    assert restored_funds[0]["code"] == "009265"
    assert restored_funds[0]["name"] == "测试我的基金"
    assert restored_funds[0]["fee_rate"] == 0.012
    assert restored_funds[0]["managers"] == ["张三"]
    assert restored_funds[0]["added_at"] == "2026-12-20T01:00:00+00:00"
    assert (services.settings.data_dir / "experiments" / f"{seeded['exp_id']}.json").exists()
    assert (services.settings.data_dir / "experiments" / f"{seeded['exp_id']}.md").exists()


def test_backup_merge_skips_invalid_without_destroying_existing(client):
    services = client.app.state.services
    services.watchlist.import_data(["sh.510300"], {"sh.510300": {"group": "核心", "note": "原有", "tags": []}}, "replace")
    services.alerts.create_rule(
        {
            "name": "原有规则",
            "scope": {"type": "symbol", "symbols": ["sh.600519"]},
            "type": "price_above",
            "params": {"value": 100},
            "cooldown_minutes": 30,
            "note": "",
        }
    )
    services.screener.update_pool({"action": "clear"})
    services.screener.update_pool({"action": "add", "symbols": ["sh.510300"]})
    review = client.post(
        "/api/daily/review/save",
        json={"date": "2026-12-17", "markdown": "# 原有复盘\n内容", "my_notes": "原有手写"},
    )
    assert review.status_code == 200, review.text
    old_entry = client.post(
        "/api/daily/journal/entries",
        json={"date": "2026-12-17", "kind": "note", "title": "原有日志", "body": "原有内容", "tags": []},
    ).json()["entry"]
    client.patch("/api/daily/learning/progress", json={"tasks": ["week1-day1"], "concepts_read": ["rsi"]})
    services.funds.import_my_funds_data(
        {"items": [{"code": "009265", "name": "原有基金", "category": "主动权益", "managers": ["李四"]}]},
        "replace",
    )

    backup = {
        "format": "tradegame-backup",
        "version": 1,
        "exported_at": "2026-12-20T00:00:00+00:00",
        "sections": {
            "watchlist": {
                "symbols": ["sh.510300", "sh.600519", "bad.symbol"],
                "meta": {"sh.600519": {"group": "白酒", "note": "新增", "tags": ["酒"]}},
            },
            "alerts": {
                "settings": {"desktop_notify": False},
                "rules": [
                    {
                        "name": "导入规则",
                        "enabled": True,
                        "scope": {"type": "symbol", "symbols": ["sh.600519"], "groups": []},
                        "type": "pct_change_up",
                        "params": {"value": 2},
                        "cooldown_minutes": 45,
                        "note": "",
                    },
                    {"name": "坏规则", "type": "unknown_type", "scope": {"type": "symbol", "symbols": ["sh.600519"]}},
                ],
            },
            "screener": {
                "pool": {"symbols": ["sh.511010", "bad.symbol"]},
                "presets": [
                    {
                        "name": "导入方案",
                        "pool": {"type": "custom"},
                        "conditions": [{"field": "price", "op": ">", "value": 1}],
                        "sort": {"field": "pct_chg", "order": "desc"},
                        "limit": 20,
                    },
                    {"name": "坏方案", "pool": {"type": "sector"}, "conditions": [{"field": "price", "op": ">", "value": 1}]},
                ],
            },
            "reviews": {
                "records": [
                    {"date": "2026-12-17", "markdown": "# 冲突复盘", "my_notes": "不应覆盖"},
                    {"date": "2026-12-16", "markdown": "# 新复盘\n导入内容", "my_notes": "导入手写"},
                    {"date": "bad-date", "markdown": "# 无效"},
                ]
            },
            "journal": {
                "entries": [
                    {"date": "2026-12-19", "kind": "note", "title": "导入日志", "body": "导入内容", "tags": ["导入"]},
                    {"id": old_entry["id"], "date": "2026-12-19", "kind": "note", "title": "重复 ID 日志", "body": "x", "tags": []},
                    {"date": "2026-12-19", "kind": "note", "title": "", "body": "x", "tags": []},
                ]
            },
            "learning": {
                "tasks": [{"id": "week1-day1"}, {"id": "week1-day2"}, {"id": "bad-task"}],
                "quizzes": [{"id": "00-start-here#q1", "answer": "答案", "correct": None, "attempts": 1}],
                "concepts_read": ["macd", "Bad_ID"],
                "chapters_read": ["00-start-here"],
            },
            "funds": {
                "items": [
                    {"code": "009265", "name": "冲突基金", "category": "主动权益"},
                    {
                        "code": "023456",
                        "name": "导入基金",
                        "category": "指数基金",
                        "fee_rate": 0.005,
                        "managers": ["王五"],
                    },
                    {"code": "510300", "name": "沪深300ETF", "category": "指数基金"},
                    {"code": "bad", "name": "坏代码"},
                    "not-an-object",
                ]
            },
        },
    }
    response = client.post("/api/daily/backup/import", json={"mode": "merge", "backup": backup})
    assert response.status_code == 200, response.text
    data = response.json()
    assert data["mode"] == "merge"
    skipped = data["skipped"]
    skipped_sections = {item["section"] for item in skipped}
    assert {"watchlist", "alerts", "screener", "reviews", "journal", "learning", "funds"} <= skipped_sections
    assert any(item["item"] == "bad.symbol" for item in skipped)

    # Existing data preserved, new valid items merged.
    watch = services.watchlist.export_data()
    assert watch["symbols"] == ["sh.510300", "sh.600519"]
    assert watch["meta"]["sh.510300"]["group"] == "核心"
    assert watch["meta"]["sh.600519"]["group"] == "白酒"
    rules = client.get("/api/daily/alerts/rules").json()["rules"]
    assert [r["name"] for r in rules] == ["原有规则", "导入规则"]
    pool = client.get("/api/daily/screener/pool").json()["symbols"]
    assert pool == ["sh.510300", "sh.511010"]
    presets = client.get("/api/daily/screener/presets").json()["presets"]
    assert [p["name"] for p in presets] == ["导入方案"]
    existing_review = client.get("/api/daily/review/2026-12-17").json()
    assert existing_review["my_notes"] == "原有手写"
    new_review = client.get("/api/daily/review/2026-12-16").json()
    assert new_review["my_notes"] == "导入手写"
    journal = client.get("/api/daily/journal/entries").json()
    assert journal["all_total"] == 2
    assert {item["title"] for item in journal["items"]} == {"原有日志", "导入日志"}
    learning = client.get("/api/daily/learning/progress").json()
    assert {t["id"] for t in learning["tasks"]} == {"week1-day1", "week1-day2"}
    assert learning["concepts_read"] == ["rsi", "macd"]
    assert learning["chapters_read"] == ["00-start-here"]
    assert learning["quizzes"][0]["id"] == "00-start-here#q1"
    merged_funds = {item["code"]: item for item in services.funds.export_my_funds_data()}
    assert set(merged_funds) == {"009265", "023456"}
    assert merged_funds["009265"]["name"] == "原有基金"
    assert merged_funds["023456"]["fee_rate"] == 0.005
    assert merged_funds["023456"]["managers"] == ["王五"]
    assert any(item["section"] == "funds" and item["item"] == "510300" for item in skipped)

    # Replace with an all-invalid funds section must preserve the current list.
    preserve = client.post(
        "/api/daily/backup/import",
        json={
            "mode": "replace",
            "backup": {
                "format": "tradegame-backup",
                "version": 2,
                "sections": {"funds": {"items": [{"code": "bad", "name": ""}]}},
            },
        },
    )
    assert preserve.status_code == 200, preserve.text
    preserve_body = preserve.json()
    assert any(item["section"] == "funds" and "保留" in item["reason"] for item in preserve_body["skipped"])
    assert [item["code"] for item in services.funds.export_my_funds_data()] == ["009265", "023456"]

    # Malformed backups and invalid modes are rejected before touching data.
    before = client.get("/api/daily/backup/export").json()["counts"]
    bad_requests = [
        {"mode": "replace", "backup": {"format": "other", "version": 1, "sections": {}}},
        {"mode": "replace", "backup": {"format": "tradegame-backup", "version": 99, "sections": {}}},
        {"mode": "replace", "backup": {"format": "tradegame-backup", "version": 1, "sections": "x"}},
        {"mode": "replace", "backup": {"format": "tradegame-backup", "version": 1, "sections": {}}},
        {"mode": "replace", "backup": "not-json"},
        {"mode": "invalid", "backup": {"format": "tradegame-backup", "version": 1, "sections": {"learning": {}}}},
    ]
    for payload in bad_requests:
        bad = client.post("/api/daily/backup/import", json=payload)
        assert bad.status_code == 400, (payload, bad.status_code, bad.text)
    after = client.get("/api/daily/backup/export").json()["counts"]
    assert after == before
