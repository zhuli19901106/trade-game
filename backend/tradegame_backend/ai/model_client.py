"""Minimal OpenAI-compatible model client (chat/completions + models discovery).

Only standard HTTP endpoints are used so any OpenAI-compatible gateway / local
server (vLLM, Ollama OpenAI endpoint, OneAPI, etc.) works. No vendor SDK.
"""

from __future__ import annotations

import json
from typing import Any, AsyncIterator

import httpx


class ModelClientError(RuntimeError):
    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.status = status


def _text_of(value: Any) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        parts: list[str] = []
        for item in value:
            if isinstance(item, str):
                parts.append(item)
            elif isinstance(item, dict):
                text = item.get("text")
                if isinstance(text, str):
                    parts.append(text)
        return "".join(parts)
    if value is None:
        return ""
    return str(value)


def _explain_error(body: str, status: int) -> str:
    detail = ""
    try:
        parsed = json.loads(body)
        if isinstance(parsed, dict):
            error = parsed.get("error")
            if isinstance(error, dict):
                detail = str(error.get("message") or error.get("code") or "")
            elif isinstance(error, str):
                detail = error
            if not detail:
                detail = str(parsed.get("message") or parsed.get("detail") or "")
    except Exception:  # noqa: BLE001
        detail = body.strip()[:300]
    if status == 401:
        prefix = "模型接口鉴权失败（401）：请检查 API Key"
    elif status == 403:
        prefix = "模型接口拒绝访问（403）"
    elif status == 404:
        prefix = "模型接口地址或模型名不存在（404）：请检查 API Base 与模型名"
    elif status == 429:
        prefix = "模型接口限流或额度不足（429）"
    elif status >= 500:
        prefix = f"模型服务暂时不可用（{status}）"
    else:
        prefix = f"模型接口返回错误（{status}）"
    return f"{prefix}：{detail[:400]}" if detail else prefix


class OpenAIModelClient:
    """OpenAI-compatible HTTP client used by the agent loop."""

    def __init__(self, timeout_read: float = 180.0) -> None:
        self.timeout_read = timeout_read

    @staticmethod
    def _headers(api_key: str, stream: bool = False) -> dict[str, str]:
        headers = {"Content-Type": "application/json"}
        headers["Accept"] = "text/event-stream" if stream else "application/json"
        if api_key:
            headers["Authorization"] = f"Bearer {api_key}"
        return headers

    def _client(self) -> httpx.AsyncClient:
        timeout = httpx.Timeout(connect=12.0, read=self.timeout_read, write=30.0, pool=12.0)
        return httpx.AsyncClient(timeout=timeout)

    async def list_models(self, base_url: str, api_key: str = "") -> dict[str, Any]:
        base = str(base_url or "").rstrip("/")
        if not base:
            raise ModelClientError("API Base 不能为空")
        url = f"{base}/models"
        try:
            async with self._client() as client:
                response = await client.get(url, headers=self._headers(api_key))
        except httpx.TimeoutException:
            raise ModelClientError("探测模型超时：请检查 API Base 或网络")
        except httpx.HTTPError as exc:
            raise ModelClientError(f"无法连接模型接口：{str(exc)[:200]}")
        if response.status_code >= 400:
            raise ModelClientError(_explain_error(response.text, response.status_code), response.status_code)
        try:
            payload = response.json()
        except Exception:  # noqa: BLE001
            raise ModelClientError("模型列表响应不是有效 JSON")
        raw_items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(raw_items, list) and isinstance(payload, dict):
            raw_items = payload.get("models")
        models: list[dict[str, Any]] = []
        seen: set[str] = set()
        for item in raw_items if isinstance(raw_items, list) else []:
            if isinstance(item, str):
                model_id = item.strip()
                owned_by = None
            elif isinstance(item, dict):
                model_id = str(item.get("id") or item.get("name") or item.get("model") or "").strip()
                owned_by = item.get("owned_by") or item.get("owned") or None
            else:
                continue
            if not model_id or model_id in seen:
                continue
            seen.add(model_id)
            models.append({"id": model_id, "owned_by": str(owned_by) if owned_by else None})
        models.sort(key=lambda item: item["id"])
        return {"models": models, "count": len(models), "url": url}

    def _build_payload(
        self,
        profile: dict[str, Any],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None,
        *,
        stream: bool,
    ) -> dict[str, Any]:
        model = str(profile.get("model") or "").strip()
        if not model:
            raise ModelClientError("尚未填写模型名")
        payload: dict[str, Any] = {
            "model": model,
            "messages": messages,
            "stream": stream,
        }
        temperature = profile.get("temperature")
        if isinstance(temperature, (int, float)):
            payload["temperature"] = float(temperature)
        max_tokens = profile.get("max_tokens")
        if isinstance(max_tokens, int) and max_tokens > 0:
            payload["max_tokens"] = max_tokens
        if tools:
            payload["tools"] = tools
            payload["tool_choice"] = "auto"
        return payload

    async def stream_chat(
        self,
        profile: dict[str, Any],
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]] | None = None,
        *,
        temperature: float | None = None,
        max_tokens: int | None = None,
    ) -> AsyncIterator[dict[str, Any]]:
        """Yield dict events: reasoning/delta/done. Raises ModelClientError."""
        effective = dict(profile)
        if temperature is not None:
            effective["temperature"] = temperature
        if max_tokens is not None:
            effective["max_tokens"] = max_tokens
        base = str(effective.get("base_url") or "").rstrip("/")
        if not base:
            raise ModelClientError("API Base 不能为空")
        url = f"{base}/chat/completions"
        headers = self._headers(str(effective.get("api_key") or ""), stream=True)
        payload = self._build_payload(effective, messages, tools, stream=True)

        text_parts: list[str] = []
        reasoning_parts: list[str] = []
        tool_calls: dict[int, dict[str, Any]] = {}
        finish_reason = ""
        usage: dict[str, Any] | None = None

        def accumulate_tool_deltas(deltas: Any) -> None:
            if not isinstance(deltas, list):
                return
            for position, delta in enumerate(deltas):
                if not isinstance(delta, dict):
                    continue
                index = delta.get("index")
                if not isinstance(index, int):
                    index = position
                entry = tool_calls.setdefault(
                    index,
                    {"id": "", "type": "function", "function": {"name": "", "arguments": ""}},
                )
                call_id = delta.get("id")
                if isinstance(call_id, str) and call_id:
                    entry["id"] = call_id
                function = delta.get("function")
                if isinstance(function, dict):
                    name = function.get("name")
                    if isinstance(name, str) and name:
                        entry["function"]["name"] += name
                    arguments = function.get("arguments")
                    if isinstance(arguments, str):
                        entry["function"]["arguments"] += arguments

        def parse_chunk(chunk: dict[str, Any]) -> None:
            nonlocal finish_reason, usage
            if isinstance(chunk.get("usage"), dict):
                usage = chunk["usage"]
            choices = chunk.get("choices")
            if not isinstance(choices, list) or not choices:
                return
            choice = choices[0]
            if not isinstance(choice, dict):
                return
            delta = choice.get("delta") if isinstance(choice.get("delta"), dict) else {}
            message = choice.get("message") if isinstance(choice.get("message"), dict) else None
            source = delta if delta else (message or {})
            content = source.get("content")
            if isinstance(content, str) and content:
                text_parts.append(content)
            elif isinstance(content, list):
                text = _text_of(content)
                if text:
                    text_parts.append(text)
            reasoning = source.get("reasoning_content") or source.get("reasoning")
            if isinstance(reasoning, str) and reasoning:
                reasoning_parts.append(reasoning)
            accumulate_tool_deltas(source.get("tool_calls"))
            if choice.get("finish_reason"):
                finish_reason = str(choice["finish_reason"])

        non_stream_json = False
        try:
            async with self._client() as client:
                async with client.stream("POST", url, headers=headers, json=payload) as response:
                    if response.status_code >= 400:
                        body = (await response.aread()).decode("utf-8", "replace")
                        raise ModelClientError(
                            _explain_error(body, response.status_code), response.status_code
                        )
                    content_type = (response.headers.get("content-type") or "").lower()
                    if "text/event-stream" not in content_type:
                        body = (await response.aread()).decode("utf-8", "replace")
                        try:
                            data = json.loads(body)
                        except Exception:  # noqa: BLE001
                            raise ModelClientError("模型响应不是有效 JSON/SSE 流")
                        parse_chunk(data)
                        non_stream_json = True
                    else:
                        buffer = ""
                        async for raw_chunk in response.aiter_bytes():
                            text = raw_chunk.decode("utf-8", "replace") if isinstance(raw_chunk, bytes) else str(raw_chunk)
                            buffer += text
                            while True:
                                index = buffer.find("\n")
                                if index < 0:
                                    break
                                line, buffer = buffer[:index], buffer[index + 1 :]
                                line = line.strip("\r")
                                if not line or line.startswith(":") or not line.startswith("data:"):
                                    continue
                                data_text = line[5:].strip()
                                if not data_text:
                                    continue
                                if data_text == "[DONE]":
                                    buffer = ""
                                    break
                                try:
                                    chunk = json.loads(data_text)
                                except json.JSONDecodeError:
                                    continue
                                if isinstance(chunk, dict):
                                    previous_text = sum(len(part) for part in text_parts)
                                    previous_reasoning = sum(len(part) for part in reasoning_parts)
                                    parse_chunk(chunk)
                                    emitted_text = "".join(text_parts)[previous_text:]
                                    if emitted_text:
                                        yield {"type": "delta", "text": emitted_text}
                                    emitted_reasoning = "".join(reasoning_parts)[previous_reasoning:]
                                    if emitted_reasoning:
                                        yield {"type": "reasoning", "text": emitted_reasoning}
        except ModelClientError:
            raise
        except httpx.TimeoutException:
            raise ModelClientError("模型响应超时（可稍后重试或换用更快的模型）")
        except httpx.HTTPError as exc:
            raise ModelClientError(f"模型接口连接失败：{str(exc)[:200]}")

        full_text = "".join(text_parts)
        if non_stream_json:
            reasoning_text = "".join(reasoning_parts)
            if reasoning_text:
                yield {"type": "reasoning", "text": reasoning_text}
            if full_text:
                yield {"type": "delta", "text": full_text}
        final_tool_calls = []
        for index in sorted(tool_calls):
            entry = tool_calls[index]
            if not entry["id"]:
                entry["id"] = f"call_{index}"
            entry["function"]["name"] = entry["function"]["name"].strip()
            if not entry["function"]["name"]:
                continue
            final_tool_calls.append(entry)
        yield {
            "type": "done",
            "message": {
                "role": "assistant",
                "content": full_text,
                "tool_calls": final_tool_calls,
            },
            "usage": usage,
            "finish_reason": finish_reason or ("tool_calls" if final_tool_calls else "stop"),
        }
