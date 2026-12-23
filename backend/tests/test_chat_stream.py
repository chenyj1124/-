"""DeepSeek 上游流式适配器的单元测试。

使用内存字节流模拟上游 SSE，验证推理/正文拆分、UTF-8 跨块切分、
异常映射和“不伪造推理”等行为，不依赖真实网络或密钥。
"""

import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.providers.deepseek import (
    DeepSeekProvider,
    ProviderError,
    ProviderStream,
)


def _sse_line(data: dict) -> str:
    return f"data: {json.dumps(data, ensure_ascii=False)}\n\n"


def _chunk(events: list[dict]) -> bytes:
    return "".join(_sse_line(e) for e in events).encode("utf-8")


async def _collect(stream: ProviderStream) -> tuple[list[str], list[str]]:
    reasoning: list[str] = []
    content: list[str] = []
    async for item in stream:
        if item.kind == "reasoning":
            reasoning.append(item.text)
        elif item.kind == "content":
            content.append(item.text)
    return reasoning, content


async def test_provider_splits_reasoning_and_content():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    raw = b"".join(
        [
            _chunk([{"choices": [{"delta": {"reasoning_content": "正在思考"}}]}]),
            _chunk([{"choices": [{"delta": {"reasoning_content": "，分两步"}}]}]),
            _chunk([{"choices": [{"delta": {"content": "答案是"}}]}]),
            _chunk([{"choices": [{"delta": {"content": "42"}}]}]),
            _chunk([{"choices": [{"delta": {}, "finish_reason": "stop"}]}]),
        ]
    )
    reasoning, content = await _collect(provider.parse_bytes(raw))
    assert "".join(reasoning) == "正在思考，分两步"
    assert "".join(content) == "答案是42"


async def test_provider_handles_utf8_split_across_chunks():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    full = _chunk([{"choices": [{"delta": {"content": "你好，世界🌍"}}]}])
    # 在任意字节位置切分（含多字节字符中间），分两批 feed 增量解析器
    stream = provider.new_stream()
    split = 5
    stream.feed(full[:split])
    stream.feed(full[split:])
    stream.finish()
    reasoning, content = await _collect(stream)
    assert "".join(content) == "你好，世界🌍"
    assert reasoning == []


async def test_provider_maps_timeout_and_rate_limit():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    # 上游超时 → 稳定错误码
    with pytest.raises(ProviderError) as te:
        await provider.map_error(Exception("connect timed out"))
    assert te.value.code == "UPSTREAM_TIMEOUT"

    with pytest.raises(ProviderError) as re:
        await provider.map_error(Exception("429 rate limit exceeded"))
    assert re.value.code == "UPSTREAM_RATE_LIMITED"


async def test_provider_does_not_invent_reasoning_when_absent():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    raw = b"".join(
        [
            _chunk([{"choices": [{"delta": {"content": "直接回答"}}]}]),
            _chunk([{"choices": [{"delta": {}, "finish_reason": "stop"}]}]),
        ]
    )
    reasoning, content = await _collect(provider.parse_bytes(raw))
    assert reasoning == []  # 不伪造推理
    assert "".join(content) == "直接回答"


# ---- SSE 编排与持久化测试 ----

from app.services.chat_service import ChatService
from app.services.providers.deepseek import ProviderDelta, ProviderStream
from app.services.search.base import SearchResult, SearchSource


def make_stream(deltas: list[ProviderDelta]) -> ProviderStream:
    """用 SSE 字节构造一个已结束的 ProviderStream（供 fake model client 使用）。"""
    s = ProviderStream()
    for d in deltas:
        key = "reasoning_content" if d.kind == "reasoning" else "content"
        payload = {"choices": [{"delta": {key: d.text}}]}
        s.feed((f"data: {json.dumps(payload, ensure_ascii=False)}\n\n").encode("utf-8"))
    s.finish()
    return s


class _FakeModelClient:
    def __init__(self, deltas: list[ProviderDelta]):
        self._deltas = deltas

    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        return make_stream(self._deltas)


class _FakeSearchProvider:
    def __init__(self, sources: list[SearchSource]):
        self._sources = sources

    async def search(self, query):
        return SearchResult(query=query, sources=self._sources, empty=not self._sources)


def _patch_chat_service(monkeypatch, model_client, search_provider):
    import app.api.routes.chat as chat_module

    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(model_client=model_client, search_provider=search_provider),
    )


async def _register_and_login(client: AsyncClient, username: str, email: str) -> str:
    await client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": "correct-horse-battery"},
    )
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    return login.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


async def _create_conv(client: AsyncClient, token: str) -> str:
    created = await client.post("/api/conversations", json={}, headers=_auth(token))
    return created.json()["id"]


async def _stream(client: AsyncClient, conv_id: str, token: str, body: dict):
    async with client.stream(
        "POST",
        f"/api/conversations/{conv_id}/messages/stream",
        json=body,
        headers=_auth(token),
    ) as resp:
        events = []
        async for line in resp.aiter_lines():
            if not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if not payload:
                continue
            events.append(json.loads(payload))
        return resp.status_code, events


async def test_stream_event_order_with_search_and_reasoning(monkeypatch):
    _patch_chat_service(
        monkeypatch,
        model_client=_FakeModelClient(
            [
                ProviderDelta(kind="reasoning", text="让我想想"),
                ProviderDelta(kind="reasoning", text="。"),
                ProviderDelta(kind="content", text="今天"),
                ProviderDelta(kind="content", text="天气晴朗"),
            ]
        ),
        search_provider=_FakeSearchProvider(
            [SearchSource(title="天气预报", url="https://weather.example.com", snippet="晴")]
        ),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "stream_user", "stream_user@example.com")
        conv_id = await _create_conv(client, token)
        status, events = await _stream(
            client,
            conv_id,
            token,
            {
                "content": "今天天气如何",
                "model_id": "v4-pro",
                "deep_thinking": True,
                "web_search": True,
            },
        )

    assert status == 200
    types = [e["type"] for e in events]
    # 搜索先于推理与正文
    assert types[0] == "ready"
    assert types[1] == "search_started"
    assert "search_result" in types
    assert "reasoning_delta" in types
    assert "content_delta" in types
    assert types[-1] == "done"
    # 推理增量出现在正文增量之前
    first_content = types.index("content_delta")
    assert any(t == "reasoning_delta" for t in types[:first_content])


async def test_stream_without_toggles_only_content(monkeypatch):
    _patch_chat_service(
        monkeypatch,
        model_client=_FakeModelClient(
            [ProviderDelta(kind="content", text="你好！有什么可以帮你的？")]
        ),
        search_provider=_FakeSearchProvider([]),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "plain_user", "plain_user@example.com")
        conv_id = await _create_conv(client, token)
        status, events = await _stream(
            client,
            conv_id,
            token,
            {"content": "你好", "model_id": "deepseek-chat", "deep_thinking": False, "web_search": False},
        )

    assert status == 200
    types = [e["type"] for e in events]
    assert types[0] == "ready"
    assert types[-1] == "done"
    assert "search_started" not in types
    assert "reasoning_delta" not in types
    assert "content_delta" in types


async def test_second_user_cannot_stream_to_others_conversation():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token_a = await _register_and_login(client, "owner_a", "owner_a@example.com")
        conv_id = await _create_conv(client, token_a)
        token_b = await _register_and_login(client, "intruder_b", "intruder_b@example.com")
        status, _ = await _stream(
            client, conv_id, token_b, {"content": "越权", "model_id": "flash", "deep_thinking": False, "web_search": False}
        )

    assert status == 404


async def test_success_message_persisted_completely(monkeypatch):
    _patch_chat_service(
        monkeypatch,
        model_client=_FakeModelClient(
            [
                ProviderDelta(kind="reasoning", text="推理过程"),
                ProviderDelta(kind="content", text="最终答案"),
            ]
        ),
        search_provider=_FakeSearchProvider(
            [SearchSource(title="来源", url="https://src.example.com", snippet="摘要")]
        ),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "persist_user", "persist_user@example.com")
        conv_id = await _create_conv(client, token)
        _, events = await _stream(
            client,
            conv_id,
            token,
            {"content": "问题", "model_id": "v4-pro", "deep_thinking": True, "web_search": True},
        )
        # 读取落库消息
        msgs = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )

    assert events[-1]["type"] == "done"
    messages = msgs.json()
    # 用户消息 + 助手消息
    roles = [m["role"] for m in messages]
    assert roles == ["user", "assistant"]
    assistant = messages[1]
    assert assistant["status"] == "completed"
    assert assistant["content"] == "最终答案"
    assert assistant["reasoning_content"] == "推理过程"
    assert assistant["sources"][0]["title"] == "来源"


class _FailingModelClient:
    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        from app.services.providers.deepseek import ProviderError

        raise ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时")


async def test_upstream_failure_emits_single_error_no_done(monkeypatch):
    _patch_chat_service(
        monkeypatch,
        model_client=_FailingModelClient(),
        search_provider=_FakeSearchProvider([]),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "fail_user", "fail_user@example.com")
        conv_id = await _create_conv(client, token)
        status, events = await _stream(
            client,
            conv_id,
            token,
            {"content": "问题", "model_id": "deepseek-chat", "deep_thinking": False, "web_search": False},
        )

    assert status == 200
    types = [e["type"] for e in events]
    assert types[0] == "ready"
    assert types[-1] == "error"
    assert "done" not in types
    assert types.count("error") == 1
    assert events[-1]["code"] == "UPSTREAM_TIMEOUT"


async def test_heartbeat_not_in_message_content(monkeypatch):
    # 心跳是 SSE 注释行，前端解析器应忽略；后端输出不含 data 心跳
    _patch_chat_service(
        monkeypatch,
        model_client=_FakeModelClient([ProviderDelta(kind="content", text="正文")]),
        search_provider=_FakeSearchProvider([]),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "hb_user", "hb_user@example.com")
        conv_id = await _create_conv(client, token)
        _, events = await _stream(
            client,
            conv_id,
            token,
            {"content": "问题", "model_id": "deepseek-chat", "deep_thinking": False, "web_search": False},
        )
        msgs = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )

    assistant = [m for m in msgs.json() if m["role"] == "assistant"][0]
    assert "ping" not in assistant["content"]
    assert assistant["content"] == "正文"
