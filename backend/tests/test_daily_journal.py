from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from tradegame_backend.config import Settings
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


def _entry(**overrides):
    item = {
        "date": "2026-12-18",
        "kind": "note",
        "title": "今日观察",
        "body": "记录今天的观察与理由。",
        "emotion": 3,
        "followed_plan": None,
        "tags": ["复盘"],
    }
    item.update(overrides)
    return item


def test_journal_crud_validation_and_persistence(client):
    services = client.app.state.services
    journal = services.journal
    empty = client.get("/api/daily/journal/entries")
    assert empty.status_code == 200
    body = empty.json()
    assert body["items"] == [] and body["tips"] == [] and body["total"] == 0
    assert body["counts"] == {"note": 0, "trade_review": 0, "decision": 0}
    assert len(body["tip_rules"]) == 5
    assert "非评分" in body["note"] and "不构成投资建议" in body["note"]

    invalid = [
        _entry(title=""),
        _entry(title="x" * 81),
        _entry(body="x" * 10001),
        _entry(kind="bad"),
        _entry(date="2026-13-40"),
        _entry(date="2099-01-01"),
        _entry(emotion=0),
        _entry(emotion=6),
        _entry(tags=[f"t{i}" for i in range(13)]),
        _entry(tags=["x" * 21]),
    ]
    for payload in invalid:
        response = client.post("/api/daily/journal/entries", json=payload)
        assert response.status_code == 400, (payload, response.status_code, response.text)

    created_note = client.post("/api/daily/journal/entries", json=_entry(tags=["复盘", "白酒", "复盘"]))
    assert created_note.status_code == 200
    note = created_note.json()["entry"]
    assert note["id"].startswith("jrn_")
    assert note["date"] == "2026-12-18" and note["kind"] == "note"
    assert note["tags"] == ["复盘", "白酒"]
    assert note["edit_count"] == 0
    assert note["created_at"] and note["updated_at"]

    created_decision = client.post(
        "/api/daily/journal/entries",
        json=_entry(
            date="2026-12-19",
            kind="decision",
            title="为什么继续观察",
            body="因为估值与仓位计划匹配，并写下退出条件：跌破止损位则重新评估。",
            emotion=4,
            followed_plan=True,
            tags=[],
        ),
    )
    assert created_decision.status_code == 200
    decision = created_decision.json()["entry"]
    assert decision["followed_plan"] is True

    listing = client.get("/api/daily/journal/entries").json()
    assert listing["total"] == 2 and listing["all_total"] == 2
    assert [item["id"] for item in listing["items"]] == [decision["id"], note["id"]]
    assert listing["counts"] == {"note": 1, "trade_review": 0, "decision": 1}
    filtered = client.get("/api/daily/journal/entries", params={"kind": "decision"}).json()
    assert filtered["total"] == 1 and filtered["items"][0]["id"] == decision["id"]
    assert client.get("/api/daily/journal/entries", params={"kind": "bad"}).status_code == 400
    limited = client.get("/api/daily/journal/entries", params={"limit": 1}).json()
    assert len(limited["items"]) == 1 and limited["total"] == 2 and limited["all_total"] == 2

    updated = client.put(f"/api/daily/journal/entries/{note['id']}", json={"title": "今日观察（改）", "emotion": 4})
    assert updated.status_code == 200
    updated_entry = updated.json()["entry"]
    assert updated_entry["title"] == "今日观察（改）" and updated_entry["emotion"] == 4
    assert updated_entry["edit_count"] == 1
    assert updated_entry["created_at"] == note["created_at"]
    same = client.put(f"/api/daily/journal/entries/{note['id']}", json={"title": "今日观察（改）"}).json()["entry"]
    assert same["edit_count"] == 1  # no actual change -> no extra edit count
    assert client.put("/api/daily/journal/entries/jrn_missing", json={"title": "x"}).status_code == 404
    assert client.put("/api/daily/journal/entries/bad-id", json={"title": "x"}).status_code == 404
    assert client.put(f"/api/daily/journal/entries/{note['id']}", json={"emotion": 9}).status_code == 400

    # Corrupt lines are ignored; entries persist in JSONL under data/daily.
    path = journal.path
    assert path.exists()
    lines = path.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 2 and all(json.loads(line)["id"] for line in lines)
    with path.open("a", encoding="utf-8") as handle:
        handle.write("not-json\n")
    assert client.get("/api/daily/journal/entries").json()["total"] == 2

    deleted = client.delete(f"/api/daily/journal/entries/{note['id']}")
    assert deleted.status_code == 200 and deleted.json()["deleted"] is True
    assert deleted.json()["total"] == 1
    assert client.delete(f"/api/daily/journal/entries/{note['id']}").status_code == 404
    remaining = client.get("/api/daily/journal/entries").json()
    assert remaining["total"] == 1 and remaining["items"][0]["id"] == decision["id"]

    md_export = client.get("/api/daily/journal/export", params={"format": "markdown"})
    assert md_export.status_code == 200
    md_body = md_export.json()
    assert md_body["format"] == "markdown" and md_body["filename"].endswith(".md")
    assert "# 决策 / 研究日志导出" in md_body["content"]
    assert "为什么继续观察" in md_body["content"]
    assert "不构成投资建议" in md_body["content"]
    assert md_body["count"] == 1
    json_export = client.get("/api/daily/journal/export", params={"format": "json"}).json()
    parsed = json.loads(json_export["content"])
    assert parsed["entries"][0]["id"] == decision["id"]
    assert parsed["disclaimer"] and len(parsed["tip_rules"]) == 5
    assert client.get("/api/daily/journal/export", params={"format": "xml"}).status_code == 400


def test_journal_rule_based_tips(client):
    def create(**overrides):
        response = client.post("/api/daily/journal/entries", json=_entry(**overrides))
        assert response.status_code == 200, response.text
        return response.json()["entry"]

    first = create(date="2026-12-10", kind="note", title="追涨记录1", body="看到上涨后关注。", emotion=3, tags=["追涨", "白酒"])
    second = create(date="2026-12-11", kind="note", title="追涨记录2", body="继续观察。", emotion=3, tags=["追涨"])
    create(date="2026-12-12", kind="note", title="追涨记录3", body="仍然觉得会继续涨。", emotion=4, tags=["追涨"])
    decision = create(
        date="2026-12-13",
        kind="decision",
        title="冲动决策记录",
        body=" ",
        emotion=5,
        followed_plan=False,
        tags=["情绪"],
    )
    review = create(
        date="2026-12-14",
        kind="trade_review",
        title="交易复盘",
        body="这次没有写清楚理由",
        emotion=5,
        followed_plan=False,
        tags=["复盘"],
    )

    # Edit the first note 3 times with real changes -> frequent edits tip.
    for index in range(3):
        response = client.put(
            f"/api/daily/journal/entries/{first['id']}",
            json={"body": f"修改后的观察记录 {index + 1}"},
        )
        assert response.status_code == 200
    assert response.json()["entry"]["edit_count"] == 3

    listing = client.get("/api/daily/journal/entries").json()
    tips = {tip["rule"]: tip for tip in listing["tips"]}
    assert set(tips) == {
        "chasing_streak",
        "high_emotion_no_reason",
        "plan_not_followed",
        "missing_exit_plan",
        "frequent_edits",
    }
    assert tips["chasing_streak"]["hit_count"] == 3
    assert {item["id"] for item in tips["chasing_streak"]["entries"]} >= {first["id"], second["id"]}
    assert tips["high_emotion_no_reason"]["hit_count"] == 2
    assert {item["id"] for item in tips["high_emotion_no_reason"]["entries"]} == {decision["id"], review["id"]}
    assert tips["plan_not_followed"]["hit_count"] == 2
    assert tips["missing_exit_plan"]["hit_count"] == 2
    assert {item["id"] for item in tips["missing_exit_plan"]["entries"]} == {decision["id"], review["id"]}
    assert tips["frequent_edits"]["hit_count"] == 1
    assert tips["frequent_edits"]["entries"][0]["id"] == first["id"]

    prohibited = {"score", "rank", "level", "grade", "rating"}
    for tip in listing["tips"]:
        assert not (set(tip) & prohibited)
        assert tip["basis"] and tip["message"] and tip["title"]
        assert "不构成买卖建议" in listing["note"] or "不构成投资建议" in listing["note"]

    # Transparent rules catch up after corrections: hide reason issue by editing.
    client.put(f"/api/daily/journal/entries/{decision['id']}", json={"emotion": 3, "body": "写下明确理由与止损条件。"})
    client.put(f"/api/daily/journal/entries/{review['id']}", json={"followed_plan": True, "body": "已写止损与退出条件，本次按计划执行。"})
    after = {tip["rule"]: tip for tip in client.get("/api/daily/journal/entries").json()["tips"]}
    assert "high_emotion_no_reason" not in after
    assert "plan_not_followed" not in after
    assert "missing_exit_plan" not in after
    assert "chasing_streak" in after
    assert "frequent_edits" in after

    md = client.get("/api/daily/journal/export").json()["content"]
    assert "规则型复盘提示（非评分、非评判）" in md
    assert "连续「追涨」标签" in md and "交易复盘" in md


def test_journal_validation_edge_cases_and_restart(client):
    services = client.app.state.services
    journal = services.journal

    # Direct service checks for non-HTTP payload edge cases.
    from tradegame_backend.errors import ServiceError

    with pytest.raises(ServiceError):
        journal.create_entry({"title": "x", "emotion": 2.5})
    with pytest.raises(ServiceError):
        journal.create_entry({"title": "x", "followed_plan": "yes"})
    with pytest.raises(ServiceError):
        journal.create_entry({"title": "x", "tags": [123]})
    created = journal.create_entry({"title": "服务层创建", "date": ""})
    assert created["entry"]["date"]
    assert created["entry"]["kind"] == "note"
    assert created["entry"]["emotion"] is None

    # Service instance reads persisted JSONL again (restart simulation).
    from tradegame_backend.daily.journal import JournalService

    restarted = JournalService(services.settings)
    listed = restarted.list_entries()
    assert listed["all_total"] == 1
    assert listed["items"][0]["id"] == created["entry"]["id"]
