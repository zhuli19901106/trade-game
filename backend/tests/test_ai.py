from __future__ import annotations

import asyncio
import base64
import io
import json
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from tradegame_backend.ai.model_client import ModelClientError, OpenAIModelClient
from tradegame_backend.config import Settings
from tradegame_backend.main import create_app


def _client(tmp_path):
    docs_dir = Path(__file__).resolve().parents[2] / "docs" / "tutorial"
    settings = Settings(data_dir=tmp_path / "data", docs_dir=docs_dir, force_demo=True)
    app = create_app(settings)
    return TestClient(app)


class FakeModelClient:
    def __init__(self, scripts=None):
        self.scripts = list(scripts or [])
        self.calls = []
        self.discover_result = {"models": [{"id": "fake-model", "owned_by": "test"}], "count": 1}
        self.discover_error = None

    async def list_models(self, base_url, api_key=""):
        if self.discover_error:
            raise self.discover_error
        return dict(self.discover_result)

    async def stream_chat(self, profile, messages, tools=None, **kwargs):
        self.calls.append(
            {
                "profile": dict(profile),
                "messages": json.loads(json.dumps(messages, ensure_ascii=False)),
                "tools": tools,
            }
        )
        script = self.scripts.pop(0) if self.scripts else [
            {"type": "delta", "text": "默认回答"},
            {"type": "done", "message": {"role": "assistant", "content": "默认回答", "tool_calls": []}, "usage": {"total_tokens": 5}},
        ]
        for event in script:
            yield event


def _sse_script(texts, tool_calls=None, usage=None):
    events = [{"type": "delta", "text": text} for text in texts]
    events.append(
        {
            "type": "done",
            "message": {
                "role": "assistant",
                "content": "".join(texts),
                "tool_calls": tool_calls or [],
            },
            "usage": usage or {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            "finish_reason": "tool_calls" if tool_calls else "stop",
        }
    )
    return events


def test_ai_config_profiles_key_masking_and_discovery(tmp_path):
    with _client(tmp_path) as client:
        services = client.app.state.services
        services.ai.model_client = FakeModelClient()

        config = client.get("/api/ai/config").json()
        assert len(config["profiles"]) == 1
        assert config["profiles"][0]["id"] == "default"
        assert config["profiles"][0]["configured"] is False
        assert config["profiles"][0]["has_api_key"] is False
        assert config["status"]["tools_count"] >= 40
        assert "API Key" in config["note"]

        created = client.post(
            "/api/ai/profiles",
            json={
                "name": "测试网关",
                "base_url": "https://gateway.example/v1/",
                "api_key": "sk-secret-abcd1234",
                "model": "gpt-test",
                "temperature": 0.2,
                "max_tokens": 2048,
                "context_window": 128000,
            },
        )
        assert created.status_code == 200, created.text
        profile = created.json()["profile"]
        pid = profile["id"]
        assert profile["base_url"] == "https://gateway.example/v1"
        assert profile["has_api_key"] is True
        assert profile["api_key_hint"].endswith("1234")
        assert "sk-secret" not in json.dumps(created.json())
        assert client.get("/api/ai/config").json()["active_profile_id"] == pid
        stored = (tmp_path / "data" / "ai" / "config.json").read_text(encoding="utf-8")
        assert "sk-secret-abcd1234" not in stored
        assert '"api_key_enc": "dpapi:' in stored

        # Blank api_key keeps the saved key; clear_api_key removes it.
        updated = client.put(
            f"/api/ai/profiles/{pid}",
            json={"model": "gpt-test-2", "api_key": ""},
        )
        assert updated.status_code == 200, updated.text
        assert updated.json()["profile"]["has_api_key"] is True
        assert updated.json()["profile"]["model"] == "gpt-test-2"
        cleared = client.put(f"/api/ai/profiles/{pid}", json={"clear_api_key": True})
        assert cleared.json()["profile"]["has_api_key"] is False

        # Discovery returns models from the fake client and records last_models.
        discovered = client.post(
            "/api/ai/models/discover",
            json={"profile_id": pid, "base_url": "https://gateway.example/v1"},
        )
        assert discovered.status_code == 200, discovered.text
        body = discovered.json()
        assert body["count"] == 1 and body["models"][0]["id"] == "fake-model"
        cfg = client.get("/api/ai/config").json()
        target = next(item for item in cfg["profiles"] if item["id"] == pid)
        assert target["last_models"] == ["fake-model"]

        # Upstream discovery failure is a clean 502 message, not a stack trace.
        services.ai.model_client.discover_error = ModelClientError("模型接口鉴权失败（401）：bad key", 401)
        failed = client.post("/api/ai/models/discover", json={"profile_id": pid})
        assert failed.status_code == 502
        assert "鉴权失败" in failed.json()["detail"]

        # Invalid base_url / known profile / last-profile deletion guards.
        assert client.post("/api/ai/profiles", json={"base_url": "ftp://x"}).status_code == 400
        assert client.put("/api/ai/profiles/unknown", json={"name": "x"}).status_code == 404
        assert client.delete(f"/api/ai/profiles/{pid}").status_code == 200
        assert client.delete("/api/ai/profiles/default").status_code == 400

        prefs = client.patch("/api/ai/config", json={"max_steps": 4}).json()
        assert prefs["max_steps"] == 4
        assert client.patch("/api/ai/config", json={"max_steps": 99}).status_code == 400
        assert client.put("/api/ai/profiles/unknown", json={"temperature": 0.5}).status_code == 404
        assert client.put(f"/api/ai/profiles/{pid}", json={"temperature": 9}).status_code == 422


def test_openai_model_client_stream_and_discovery_parsing(tmp_path):
    requests_seen = []

    def handler(request: httpx.Request) -> httpx.Response:
        requests_seen.append((request.method, str(request.url), request.headers.get("authorization")))
        if request.url.path.endswith("/models"):
            return httpx.Response(
                200,
                json={"data": [{"id": "m-b", "owned_by": "x"}, {"id": "m-a"}, {"id": "m-a"}]},
            )
        if request.url.path.endswith("/chat/completions"):
            payload = json.loads(request.content.decode("utf-8"))
            assert payload["model"] == "m-a"
            assert payload["stream"] is True
            assert payload["tools"][0]["function"]["name"] == "demo_tool"
            sse = (
                'data: {"choices":[{"delta":{"content":"你好"}}]}\n\n'
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"id":"call_1","type":"function","function":{"name":"market_","arguments":"{\\"a\\":"}}]}}]}\n\n'
                'data: {"choices":[{"delta":{"tool_calls":[{"index":0,"function":{"name":"status","arguments":"1}"}}]}}]}\n\n'
                'data: {"choices":[{"delta":{},"finish_reason":"tool_calls"}],"usage":{"total_tokens":9}}\n\n'
                "data: [DONE]\n\n"
            )
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse.encode())
        if request.url.path.endswith("/fail"):
            return httpx.Response(401, json={"error": {"message": "Incorrect API key"}})
        return httpx.Response(404, json={"detail": "not found"})

    def fake_http(self):
        return httpx.AsyncClient(transport=httpx.MockTransport(handler), timeout=5.0)

    async def run():
        client = OpenAIModelClient()
        client._client = fake_http.__get__(client, OpenAIModelClient)  # type: ignore[method-assign]
        models = await client.list_models("https://gateway.example/v1", "sk-test")
        assert [item["id"] for item in models["models"]] == ["m-a", "m-b"]
        assert requests_seen[-1] == ("GET", "https://gateway.example/v1/models", "Bearer sk-test")

        profile = {
            "base_url": "https://gateway.example/v1",
            "api_key": "sk-test",
            "model": "m-a",
            "temperature": 0.3,
            "max_tokens": None,
        }
        events = []
        async for event in client.stream_chat(
            profile,
            [{"role": "user", "content": "hi"}],
            [{"type": "function", "function": {"name": "demo_tool", "parameters": {}}}],
        ):
            events.append(event)
        assert [event["type"] for event in events] == ["delta", "done"]
        assert events[0]["text"] == "你好"
        done = events[1]
        assert done["usage"]["total_tokens"] == 9
        call = done["message"]["tool_calls"][0]
        assert call["id"] == "call_1"
        assert call["function"]["name"] == "market_status"
        assert call["function"]["arguments"] == '{"a":1}'

        # Non-stream JSON fallback.
        def json_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={"choices": [{"message": {"role": "assistant", "content": "整段回答"}}]},
            )

        client._client = lambda: httpx.AsyncClient(  # type: ignore[method-assign]
            transport=httpx.MockTransport(json_handler), timeout=5.0
        )
        events2 = []
        async for event in client.stream_chat(profile, [{"role": "user", "content": "hi"}]):
            events2.append(event)
        assert events2[0] == {"type": "delta", "text": "整段回答"}
        assert events2[1]["message"]["content"] == "整段回答"

        # Error explanation.
        def error_handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": {"message": "Incorrect API key"}})

        client._client = lambda: httpx.AsyncClient(  # type: ignore[method-assign]
            transport=httpx.MockTransport(error_handler), timeout=5.0
        )
        try:
            async for _event in client.stream_chat(profile, [{"role": "user", "content": "hi"}]):
                pass
            raise AssertionError("应抛出鉴权错误")
        except ModelClientError as exc:
            assert exc.status == 401 and "鉴权失败" in exc.message

    asyncio.run(run())


def test_ai_skills_builtin_import_toggle_delete_and_zip_safety(tmp_path):
    with _client(tmp_path) as client:
        skills = client.get("/api/ai/skills").json()
        assert skills["builtin_count"] == 9
        assert skills["custom_count"] == 0
        names = {item["name"] for item in skills["items"]}
        assert "trade-game-overview" in names and "fund-research" in names
        overview = client.get("/api/ai/skills/trade-game-overview").json()
        assert overview["builtin"] is True
        assert "只读" in overview["body"]

        toggled = client.patch("/api/ai/skills/fund-research", json={"enabled": False})
        assert toggled.status_code == 200
        assert toggled.json()["enabled"] is False
        items = {item["name"]: item for item in toggled.json()["skills"]["items"]}
        assert items["fund-research"]["enabled"] is False
        disabled = client.get("/api/ai/config").json()["disabled_skills"]
        assert "fund-research" in disabled
        client.patch("/api/ai/skills/fund-research", json={"enabled": True})

        def make_zip(files):
            buffer = io.BytesIO()
            with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
                for name, content in files.items():
                    archive.writestr(name, content)
            return base64.b64encode(buffer.getvalue()).decode("ascii")

        skill_text = (
            "---\nname: my-custom-skill\ndescription: 自定义测试技能\n---\n\n"
            "# 步骤\n1. 调用 market_status。\n"
        )
        standard = make_zip(
            {
                "my-skill/SKILL.md": skill_text,
                "my-skill/references/notes.txt": "辅助说明",
            }
        )
        imported = client.post(
            "/api/ai/skills/import",
            json={"filename": "my-skill.zip", "content_base64": standard},
        )
        assert imported.status_code == 200, imported.text
        body = imported.json()
        assert body["name"] == "my-custom-skill" and body["skills"]["custom_count"] == 1
        custom = client.get("/api/ai/skills/my-custom-skill").json()
        assert custom["builtin"] is False and "调用 market_status" in custom["body"]

        # Flat zip structure is accepted; duplicate name rejected.
        flat = make_zip({"SKILL.md": skill_text.replace("my-custom-skill", "flat-skill")})
        flat_imported = client.post(
            "/api/ai/skills/import",
            json={"filename": "flat.zip", "content_base64": flat},
        )
        assert flat_imported.status_code == 200
        duplicate = client.post(
            "/api/ai/skills/import",
            json={"filename": "dup.zip", "content_base64": standard},
        )
        assert duplicate.status_code == 400
        assert "重复" in duplicate.json()["detail"] or "已存在" in duplicate.json()["detail"]
        builtin_clash = client.post(
            "/api/ai/skills/import",
            json={
                "filename": "clash.zip",
                "content_base64": make_zip({"SKILL.md": skill_text.replace("my-custom-skill", "trade-game-overview")}),
            },
        )
        assert builtin_clash.status_code == 400

        # Zip-slip / script / missing SKILL.md / multiple SKILL.md are rejected.
        zip_slip = make_zip({"../evil.md": "x", "SKILL.md": skill_text})
        assert (
            client.post(
                "/api/ai/skills/import",
                json={"filename": "slip.zip", "content_base64": zip_slip},
            ).status_code
            == 400
        )
        script_zip = make_zip({"SKILL.md": skill_text.replace("my-custom-skill", "script-skill"), "run.exe": "x"})
        assert (
            client.post(
                "/api/ai/skills/import",
                json={"filename": "script.zip", "content_base64": script_zip},
            ).status_code
            == 400
        )
        no_skill = make_zip({"readme.txt": "no skill"})
        assert (
            client.post(
                "/api/ai/skills/import",
                json={"filename": "none.zip", "content_base64": no_skill},
            ).status_code
            == 400
        )
        multi = make_zip(
            {
                "a/SKILL.md": skill_text.replace("my-custom-skill", "one-skill"),
                "b/SKILL.md": skill_text.replace("my-custom-skill", "two-skill"),
            }
        )
        assert (
            client.post(
                "/api/ai/skills/import",
                json={"filename": "multi.zip", "content_base64": multi},
            ).status_code
            == 400
        )
        assert (
            client.post(
                "/api/ai/skills/import",
                json={"filename": "skill.txt", "content_base64": standard},
            ).status_code
            == 400
        )

        # Built-in cannot be deleted; custom can.
        assert client.delete("/api/ai/skills/trade-game-overview").status_code == 400
        removed = client.delete("/api/ai/skills/my-custom-skill")
        assert removed.status_code == 200
        assert removed.json()["skills"]["custom_count"] == 1
        assert client.get("/api/ai/skills/my-custom-skill").status_code == 404


def test_ai_tools_cover_system_and_never_mutate(tmp_path):
    with _client(tmp_path) as client:
        services = client.app.state.services
        registry = services.ai.tools
        assert len(registry.names()) >= 45
        for required in (
            "system_status",
            "glossary_search",
            "docs_list",
            "docs_get",
            "search_instruments",
            "instrument_kline",
            "instrument_disclosures",
            "instrument_fundamentals",
            "instrument_etf",
            "market_status",
            "market_indices",
            "market_breadth",
            "market_sectors",
            "sector_detail",
            "market_movers",
            "market_moneyflow",
            "market_news",
            "watchlist",
            "funds_overview",
            "funds_search",
            "fund_research",
            "funds_compare",
            "lab_factors",
            "lab_strategies",
            "lab_events",
            "lab_experiments",
            "daily_review_draft",
            "alerts_overview",
            "screener_fields",
            "screener_run",
            "journal_entries",
            "learning_progress",
            "skill_read",
        ):
            assert required in registry.names(), required

        before_watch = services.watchlist.count()
        before_presets = len(services.screener.list_presets()["presets"])
        before_journal = services.journal.list_entries(limit=1)["all_total"]

        calls = [
            ("system_status", {}),
            ("system_diagnostics", {"limit": 5}),
            ("glossary_search", {"query": "夏普"}),
            ("glossary_search", {"query": "不存在的概念"}),
            ("docs_list", {}),
            ("docs_get", {"slug": "03-funds-and-etf"}),
            ("learning_progress", {}),
            ("skill_list", {}),
            ("skill_read", {"name": "trade-game-overview"}),
            ("search_instruments", {"query": "茅台", "limit": 3}),
            ("instrument_detail", {"symbol": "sh.600519"}),
            ("instrument_kline", {"symbol": "sh.600519", "range": "1y"}),
            ("instrument_disclosures", {"symbol": "sh.600519", "limit": 3}),
            ("instrument_fundflow", {"symbol": "sh.600519", "days": 10}),
            ("instrument_fundamentals", {"symbol": "sh.600519"}),
            ("instrument_etf", {"symbol": "sh.510300"}),
            ("market_status", {}),
            ("market_indices", {}),
            ("market_overview", {}),
            ("market_breadth", {}),
            ("market_sectors", {"kind": "industry", "limit": 5}),
            ("market_movers", {"metric": "speed", "limit": 5}),
            ("market_moneyflow", {"period": "3d", "limit": 5}),
            ("market_news", {"limit": 5}),
            ("market_announcements", {"limit": 3}),
            ("watchlist", {}),
            ("funds_overview", {}),
            ("funds_search", {"query": "易方达", "limit": 3}),
            ("fund_research", {"code": "110022"}),
            ("funds_compare", {"codes": ["110022", "519736"]}),
            ("lab_factors", {}),
            ("lab_strategies", {}),
            ("lab_events", {}),
            ("lab_experiments", {"limit": 5}),
            ("daily_review_draft", {}),
            ("daily_review_list", {"limit": 5}),
            ("alerts_overview", {}),
            ("alerts_log", {"limit": 5}),
            ("screener_fields", {}),
            ("screener_pool", {}),
            ("screener_presets", {}),
            (
                "screener_run",
                {
                    "payload": {
                        "pool": {"type": "watchlist"},
                        "conditions": [{"field": "pct_chg", "op": ">=", "value": -999}],
                        "sort": {"field": "pct_chg", "order": "desc"},
                        "limit": 5,
                    }
                },
            ),
            ("journal_entries", {"limit": 5}),
        ]
        for name, args in calls:
            result = registry.call(name, args)
            assert result["ok"] is True, (name, result)
            assert "meta" in result and result["meta"]["source_label"]
            assert result["meta"]["is_demo"] in (True, False)
        glossary = registry.call("glossary_search", {"query": "夏普"})
        assert glossary["data"]["matches"]
        docs = registry.call("docs_get", {"slug": "03-funds-and-etf"})
        assert "基金" in json.dumps(docs["data"], ensure_ascii=False)
        etf = registry.call("instrument_etf", {"symbol": "sh.510300"})
        assert etf["data"]["symbol"] == "sh.510300"

        unknown = registry.call("does_not_exist", {})
        assert unknown["ok"] is False and unknown["error"] == "unknown_tool"
        bad_args = registry.call("instrument_kline", {})
        assert bad_args["ok"] is False and bad_args["error"] == "ServiceError"
        # Tools are read-only.
        assert services.watchlist.count() == before_watch
        assert len(services.screener.list_presets()["presets"]) == before_presets
        assert services.journal.list_entries(limit=1)["all_total"] == before_journal


def test_ai_agent_loop_sse_sessions_and_sources(tmp_path):
    with _client(tmp_path) as client:
        services = client.app.state.services
        fake = FakeModelClient(
            [
                _sse_script(
                    [],
                    tool_calls=[
                        {
                            "id": "call_market",
                            "type": "function",
                            "function": {"name": "market_status", "arguments": "{}"},
                        }
                    ],
                ),
                _sse_script(["根据市场状态工具，", "当前为演示数据。"], usage={"total_tokens": 30}),
                _sse_script(["第二次回答"], usage={"total_tokens": 8}),
            ]
        )
        services.ai.model_client = fake
        profile = client.post(
            "/api/ai/profiles",
            json={
                "name": "本地测试",
                "base_url": "https://mock.local/v1",
                "api_key": "sk-test-key",
                "model": "fake-model",
            },
        ).json()["profile"]
        pid = profile["id"]

        # Non-stream path: tool call -> tool result -> final answer, session persisted.
        response = client.post(
            "/api/ai/chat",
            json={
                "message": "今天市场怎么样？",
                "context": "当前页面：态势全景",
                "profile_id": pid,
                "stream": False,
            },
        )
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["message"]["content"] == "根据市场状态工具，当前为演示数据。"
        assert body["steps"] == 1
        assert body["usage"]["total_tokens"] == 45
        assert body["sources"]
        assert any("market_status" in item.get("tools", []) for item in body["sources"])
        session_id = body["session_id"]
        assert session_id.startswith("ais_")

        assert len(fake.calls) == 2
        first_messages = fake.calls[0]["messages"]
        assert first_messages[0]["role"] == "system"
        assert "只读边界" in first_messages[0]["content"]
        assert "trade-game-overview" in first_messages[0]["content"]
        assert "当前页面：态势全景" in first_messages[0]["content"]
        assert len(fake.calls[0]["tools"]) == len(services.ai.tools.names())
        second_messages = fake.calls[1]["messages"]
        assert second_messages[-1]["role"] == "tool"
        assert second_messages[-1]["tool_call_id"] == "call_market"
        tool_payload = json.loads(second_messages[-1]["content"])
        assert tool_payload["ok"] is True and tool_payload["tool"] == "market_status"

        session = client.get(f"/api/ai/sessions/{session_id}").json()
        assert session["title"].startswith("今天市场怎么样")
        assert [msg["role"] for msg in session["messages"]] == ["user", "assistant", "tool", "assistant"]
        assert session["messages"][-1]["sources"]

        # Streaming path on the same session emits session/delta/tool/done SSE events.
        stream_resp = client.post(
            "/api/ai/chat",
            json={"session_id": session_id, "message": "再总结一句", "profile_id": pid, "stream": True},
        )
        assert stream_resp.status_code == 200
        assert "text/event-stream" in stream_resp.headers["content-type"]
        events = [
            json.loads(line[6:])
            for line in stream_resp.text.splitlines()
            if line.startswith("data: ")
        ]
        types = [item["type"] for item in events]
        assert types[0] == "session"
        assert "delta" in types and "done" in types
        assert events[-1]["message"]["content"] == "第二次回答"
        # Second turn history includes prior conversation.
        assert fake.calls[-1]["messages"][1]["role"] == "user"
        assert fake.calls[-1]["messages"][1]["content"] == "今天市场怎么样？"

        # Missing configuration -> clean 400 before streaming.
        client.delete(f"/api/ai/profiles/{pid}")
        unconfigured = client.post("/api/ai/chat", json={"message": "hello", "stream": False})
        assert unconfigured.status_code == 400
        assert "尚未配置" in unconfigured.json()["detail"]

        # max_steps guard.
        services.ai.config_store.update_preferences({"max_steps": 1})
        fake.scripts = [
            _sse_script(
                [],
                tool_calls=[
                    {
                        "id": "call_loop",
                        "type": "function",
                        "function": {"name": "market_status", "arguments": "{}"},
                    }
                ],
            )
        ]
        profile2 = client.post(
            "/api/ai/profiles",
            json={"name": "p2", "base_url": "https://mock.local/v1", "model": "fake-model", "api_key": "sk-x"},
        ).json()["profile"]
        limited = client.post(
            "/api/ai/chat",
            json={"message": "循环", "profile_id": profile2["id"], "stream": False},
        )
        assert limited.status_code == 200, limited.text
        assert "工具调用上限" in limited.json()["message"]["content"]
        assert limited.json()["message"]["meta"]["max_steps_reached"] is True


def test_ai_sessions_crud_and_mcp_endpoint(tmp_path):
    with _client(tmp_path) as client:
        created = client.post("/api/ai/sessions", json={"title": "测试会话"}).json()
        sid = created["id"]
        assert client.get("/api/ai/sessions").json()["total"] >= 1
        renamed = client.patch(f"/api/ai/sessions/{sid}", json={"title": "新标题"})
        assert renamed.status_code == 200 and renamed.json()["title"] == "新标题"
        assert client.patch(f"/api/ai/sessions/{sid}", json={"title": ""}).status_code == 422
        assert client.get("/api/ai/sessions/ais_bad").status_code == 404
        assert client.delete(f"/api/ai/sessions/{sid}").status_code == 200
        assert client.get(f"/api/ai/sessions/{sid}").status_code == 404

        info = client.get("/api/ai/mcp/info").json()
        assert info["tools_count"] == len(client.app.state.services.ai.tools.names())
        assert info["endpoint"].endswith("/api/mcp")
        assert "trade-game" in info["sample_config"]["mcpServers"]
        assert info["resources"]["docs"] == 22
        assert info["resources"]["skills"] >= 9

        init = client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-03-26"}},
        )
        assert init.status_code == 200
        assert init.json()["result"]["serverInfo"]["name"] == "trade-game"
        assert "tools" in init.json()["result"]["capabilities"]

        notified = client.post("/api/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
        assert notified.status_code == 202

        tools = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "tools/list"}).json()
        names = {item["name"] for item in tools["result"]["tools"]}
        assert {"system_status", "market_status", "funds_overview", "screener_run"} <= names
        assert all("inputSchema" in item for item in tools["result"]["tools"])

        called = client.post(
            "/api/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {"name": "market_status", "arguments": {}},
            },
        ).json()
        result = called["result"]
        assert result["isError"] is False
        payload = json.loads(result["content"][0]["text"])
        assert payload["ok"] is True and payload["tool"] == "market_status"
        assert result["structuredContent"]["ok"] is True

        unknown_tool = client.post(
            "/api/mcp",
            json={"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "nope", "arguments": {}}},
        ).json()
        assert unknown_tool["error"]["code"] == -32602

        resources = client.post("/api/mcp", json={"jsonrpc": "2.0", "id": 5, "method": "resources/list"}).json()
        uris = [item["uri"] for item in resources["result"]["resources"]]
        assert "tradegame://docs/00-start-here" in uris
        assert any(uri.startswith("tradegame://skills/") for uri in uris)

        read = client.post(
            "/api/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 6,
                "method": "resources/read",
                "params": {"uri": "tradegame://skills/fund-research"},
            },
        ).json()
        assert "基金研究" in read["result"]["contents"][0]["text"]
        doc = client.post(
            "/api/mcp",
            json={
                "jsonrpc": "2.0",
                "id": 7,
                "method": "resources/read",
                "params": {"uri": "tradegame://docs/03-funds-and-etf"},
            },
        ).json()
        assert "基金" in doc["result"]["contents"][0]["text"]

        bad_method = client.post(
            "/api/mcp", json={"jsonrpc": "2.0", "id": 8, "method": "does/not/exist"}
        ).json()
        assert bad_method["error"]["code"] == -32601

        root_mcp = client.post(
            "/mcp", json={"jsonrpc": "2.0", "id": 9, "method": "ping"}
        )
        assert root_mcp.status_code == 200 and root_mcp.json()["result"] == {}
