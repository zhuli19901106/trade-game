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
    settings = Settings(
        data_dir=tmp_path / "data",
        docs_dir=docs_dir,
        force_demo=True,
    )
    app = create_app(settings)
    with TestClient(app) as test_client:
        yield test_client


def test_daily_review_draft_demo(client):
    from tradegame_backend.daily.review import SECTION_ORDER
    from tradegame_backend.realtime import now_shanghai

    response = client.get("/api/daily/review/draft")
    assert response.status_code == 200
    body = response.json()
    assert body["date"] == body["trade_date"] == body["snapshot_trade_date"]
    assert body["is_demo"] is True
    assert body["data_meta"]["is_demo"] is True
    assert body["market_status"]["trade_date"] == body["snapshot_trade_date"]
    assert body["source"] == "demo"
    sections = body["sections"]
    assert tuple(sections.keys()) == SECTION_ORDER
    assert sections["indices"]["status"] == "ok"
    assert len(sections["indices"]["items"]) == 8
    assert sections["indices"]["is_demo"] is True
    assert sections["breadth"]["status"] == "ok"
    assert sections["breadth"]["items"]["up"] + sections["breadth"]["items"]["down"] > 0
    assert 0 <= sections["breadth"]["items"]["temperature"]["score"] <= 100
    assert sections["sectors"]["status"] == "ok"
    assert set(sections["sectors"]["items"].keys()) == {"industry", "concept", "region"}
    assert sections["moneyflow"]["status"] == "ok"
    assert len(sections["moneyflow"]["items"]["inflow"]) == 5
    assert len(sections["moneyflow"]["items"]["outflow"]) == 5
    assert sections["watchlist"]["status"] == "ok"
    assert len(sections["watchlist"]["items"]) == 5
    assert sections["alerts"]["status"] == "ok"
    assert sections["alerts"]["items"]["rules_total"] == 0
    assert "尚未设置预警规则" in sections["alerts"]["markdown"]
    assert sections["news"]["status"] == "ok"
    assert sections["news"]["items"]["announcements"]
    assert sections["news"]["items"]["news"]
    assert "关键词" in sections["news"]["note"]
    assert sections["experiments"]["status"] == "ok"
    assert sections["experiments"]["items"]["learning"]["status"] == "placeholder"
    for key, section in sections.items():
        assert {"key", "title", "status", "markdown", "note"} <= set(section)
        assert section["key"] == key
    assert "## 市场概览 · 指数快照" in body["auto_markdown"]
    assert "## 预警触发" in body["auto_markdown"]
    assert "## 数据来源与局限" in body["auto_markdown"]
    assert "我的记录 / 明日关注" in body["markdown"]
    assert any("不构成投资建议" in item for item in body["caveats"])
    assert any("演示数据" in item for item in body["caveats"])
    assert body["data_meta"]["sources"]
    assert "演示数据" in body["source_label"]

    for bad in ("2026-13-40", "abc", "2026/12/20", "2026-02-30"):
        assert client.get("/api/daily/review/draft", params={"date": bad}).status_code == 400

    future = client.get("/api/daily/review/draft", params={"date": "2099-01-01"})
    assert future.status_code == 200
    assert future.json()["date"] == now_shanghai().date().isoformat()

    old = client.get("/api/daily/review/draft", params={"date": "2020-01-02"})
    assert old.status_code == 200
    old_body = old.json()
    assert old_body["date"] == "2020-01-02"
    assert any("不会回溯历史" in item for item in old_body["caveats"])


def test_daily_review_save_list_get_delete(client):
    services = client.app.state.services
    reviews_dir = services.settings.daily_reviews_dir
    draft = client.get("/api/daily/review/draft").json()
    date_str = draft["date"]
    notes = "今日观察：指数震荡，记录一下自选与板块变化。\n明日关注：不要追高。"
    final_markdown = (
        draft["auto_markdown"].rstrip()
        + "\n\n## 我的记录 / 明日关注\n\n"
        + notes
        + "\n"
    )
    payload = {
        "date": date_str,
        "markdown": final_markdown,
        "my_notes": notes,
        "auto_markdown": draft["auto_markdown"],
        "sections": draft["sections"],
        "data_meta": draft["data_meta"],
        "caveats": draft["caveats"],
        "is_demo": draft["is_demo"],
        "stale": draft["stale"],
        "trade_date": draft["trade_date"],
        "source": draft["source"],
        "source_label": draft["source_label"],
    }
    saved = client.post("/api/daily/review/save", json=payload)
    assert saved.status_code == 200
    save_body = saved.json()
    assert save_body["ok"] is True
    assert save_body["date"] == date_str
    assert save_body["path"].endswith(f"{date_str}.md")
    assert save_body["is_demo"] is True
    json_path = reviews_dir / f"{date_str}.json"
    md_path = reviews_dir / f"{date_str}.md"
    assert json_path.exists() and md_path.exists()
    stored = json.loads(json_path.read_text(encoding="utf-8"))
    assert stored["my_notes"] == notes
    assert stored["markdown"] == final_markdown
    assert stored["auto_markdown"] == draft["auto_markdown"]
    assert stored["sections"]["alerts"]["status"] == "ok"
    assert md_path.read_text(encoding="utf-8") == final_markdown

    listing = client.get("/api/daily/review/list", params={"limit": 30})
    assert listing.status_code == 200
    listed = listing.json()
    assert listed["total"] == 1
    assert listed["items"][0]["date"] == date_str
    assert listed["items"][0]["has_notes"] is True
    assert listed["items"][0]["is_demo"] is True
    assert listed["items"][0]["title"] == f"每日复盘 · {date_str}"

    loaded = client.get(f"/api/daily/review/{date_str}")
    assert loaded.status_code == 200
    record = loaded.json()
    assert record["markdown"] == final_markdown
    assert record["my_notes"] == notes
    assert record["auto_markdown"] == draft["auto_markdown"]
    assert record["sections"]["indices"]["status"] == "ok"
    assert record["caveats"]

    # Minimal contract ({date, markdown}) is accepted too.
    minimal_date = "2025-01-02"
    minimal = client.post(
        "/api/daily/review/save",
        json={"date": minimal_date, "markdown": "# 手动复盘\n\n只有 Markdown。"},
    )
    assert minimal.status_code == 200
    minimal_record = client.get(f"/api/daily/review/{minimal_date}").json()
    assert minimal_record["my_notes"] == ""
    assert minimal_record["auto_markdown"] == "# 手动复盘\n\n只有 Markdown。"

    # Empty / invalid / future saves are rejected with 400.
    for bad_payload in (
        {"date": date_str, "markdown": "   "},
        {"date": date_str, "markdown": "x", "my_notes": "y" * 50001},
        {"date": "2026/01/01", "markdown": "内容"},
        {"date": "2026-02-30", "markdown": "内容"},
        {"date": "2099-01-01", "markdown": "内容"},
    ):
        assert client.post("/api/daily/review/save", json=bad_payload).status_code == 400

    deleted = client.delete(f"/api/daily/review/{date_str}")
    assert deleted.status_code == 200
    assert deleted.json()["deleted"] is True
    assert not json_path.exists() and not md_path.exists()
    assert client.get(f"/api/daily/review/{date_str}").status_code == 404
    assert client.delete(f"/api/daily/review/{date_str}").status_code == 404
    assert client.get("/api/daily/review/not-a-date").status_code == 400
    assert client.delete("/api/daily/review/2026-13-01").status_code == 400
    remaining = client.get("/api/daily/review/list").json()
    assert remaining["total"] == 1
    assert remaining["items"][0]["date"] == minimal_date
    assert remaining["items"][0]["has_notes"] is False


def test_daily_review_section_degradation(client, monkeypatch):
    services = client.app.state.services
    review = services.daily_review

    def boom(*_args, **_kwargs):
        raise RuntimeError("模拟数据源限流")

    monkeypatch.setattr(review.situation, "get_sectors", boom)
    monkeypatch.setattr(review.situation, "get_breadth", boom)
    monkeypatch.setattr(review.situation, "get_news", boom)
    draft = review.draft()
    sections = draft["sections"]
    assert sections["sectors"]["status"] == "unavailable"
    assert "本节暂不可用" in sections["sectors"]["markdown"]
    assert "模拟数据源限流" in sections["sectors"]["note"]
    assert sections["breadth"]["status"] == "unavailable"
    assert sections["news"]["status"] == "partial"  # announcements still ok
    assert "快讯摘要" in sections["news"]["markdown"] and "暂不可用" in sections["news"]["markdown"]
    assert sections["indices"]["status"] == "ok"
    assert sections["watchlist"]["status"] == "ok"
    assert "本节暂不可用" in draft["auto_markdown"]
    assert "不构成投资建议" in draft["markdown"]
    # Failed sections never fabricate data or zeros.
    sector_details = sections["sectors"]["items"]
    assert sector_details and all(
        detail.get("status") == "unavailable" and "items" not in detail
        for detail in sector_details.values()
    )
    assert sections["breadth"]["items"] == []
