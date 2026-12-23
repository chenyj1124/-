"""回答依据（grounding）与不确定性提示测试。"""

import json

import pytest

from app.services.chat_service import ChatService, build_grounding_prompt
from app.services.providers.deepseek import ProviderDelta, ProviderStream
from app.services.search.base import SearchError, SearchResult, SearchSource
from tests.test_chat_stream import (
    _auth,
    _create_conv,
    _register_and_login,
    _patch_chat_service,
)


class _CapturingModelClient:
    def __init__(self, deltas):
        self._deltas = deltas
        self.calls: list[dict] = []

    async def stream(self, upstream_id, messages, max_tokens):
        self.calls.append({"upstream_id": upstream_id, "messages": messages})
        s = ProviderStream()
        for d in self._deltas:
            s._pending.append(d)
        return s


class _ErrorSearchProvider:
    def __init__(self, code="SEARCH_TIMEOUT", message="联网搜索超时"):
        self.code = code
        self.message = message

    async def search(self, query):
        raise SearchError(self.code, self.message)


class _StaticSearchProvider:
    def __init__(self, result: SearchResult):
        self._result = result

    async def search(self, query):
        return self._result


def test_grounding_prompt_with_sources_requires_numbered_citations():
    sources = [
        SearchSource("官方定价", "https://deepseek.com/pricing", "输入 3 元，输出 6 元。"),
        SearchSource("公告", "https://deepseek.com/news", "2026年发布 V4 Pro。"),
    ]
    prompt = build_grounding_prompt("定价多少", sources, "ok", "")
    assert "[1]" in prompt
    assert "[2]" in prompt
    assert "https://deepseek.com/pricing" in prompt
    assert "仅依据" in prompt or "只能依据" in prompt
    assert "不得编造" in prompt or "禁止编造" in prompt
    assert "冲突" in prompt


def test_grounding_prompt_with_empty_search_discloses_uncertainty():
    prompt = build_grounding_prompt("今天新闻", [], "empty", "未检索到可用来源")
    assert "未检索到" in prompt
    assert "不得编造" in prompt or "禁止编造" in prompt
    assert "不确定" in prompt or "未经" in prompt


def test_grounding_prompt_with_failed_search_discloses_uncertainty():
    prompt = build_grounding_prompt("今天新闻", [], "failed", "联网搜索失败")
    assert "失败" in prompt
    assert "不得编造" in prompt or "禁止编造" in prompt
    assert "不确定" in prompt or "未经" in prompt


@pytest.mark.asyncio
async def test_stream_empty_search_injects_uncertainty_system_prompt(monkeypatch):
    import app.api.routes.chat as chat_module
    from app.services.chat_service import ChatService
    from httpx import ASGITransport, AsyncClient
    from app.main import app as real_app

    client_model = _CapturingModelClient([ProviderDelta(kind="content", text="无法核验")])
    search = _StaticSearchProvider(SearchResult(query="q", sources=[], empty=True))
    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(model_client=client_model, search_provider=search),
    )
    async with AsyncClient(
        transport=ASGITransport(app=real_app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "ground_user", "ground@example.com")
        conv_id = await _create_conv(client, token)
        events = []
        async with client.stream(
            "POST",
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "今天有什么新闻", "model_id": "flash", "web_search": True},
            headers=_auth(token),
        ) as resp:
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

    types = [e["type"] for e in events]
    assert types[0] == "ready"
    assert types[1] == "search_started"
    assert "search_result" in types
    assert types[-1] == "done"
    assert client_model.calls, "模型必须被调用"
    system_msgs = [m for m in client_model.calls[0]["messages"] if m["role"] == "system"]
    assert len(system_msgs) == 1, "空搜索结果也必须注入不确定性约束，不得凭记忆回答"
    assert "未检索到" in system_msgs[0]["content"]
    result_event = next(e for e in events if e["type"] == "search_result")
    assert result_event.get("status") == "empty"
    assert result_event.get("notice")


@pytest.mark.asyncio
async def test_stream_search_failure_continues_with_uncertainty(monkeypatch):
    import app.api.routes.chat as chat_module
    from app.services.chat_service import ChatService
    from httpx import ASGITransport, AsyncClient
    from app.main import app as real_app

    client_model = _CapturingModelClient([ProviderDelta(kind="content", text="搜索失败，无法核验")])
    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(model_client=client_model, search_provider=_ErrorSearchProvider()),
    )

    async with AsyncClient(
        transport=ASGITransport(app=real_app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "failsearch_user", "failsearch@example.com")
        conv_id = await _create_conv(client, token)
        events = []
        async with client.stream(
            "POST",
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "最新消息", "model_id": "flash", "web_search": True},
            headers=_auth(token),
        ) as resp:
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

    types = [e["type"] for e in events]
    assert "search_failed" in types
    assert "content_delta" in types
    assert types[-1] == "done"
    system_msgs = [m for m in client_model.calls[0]["messages"] if m["role"] == "system"]
    assert len(system_msgs) == 1
    assert "失败" in system_msgs[0]["content"]


@pytest.mark.asyncio
async def test_stream_search_not_configured_still_fails_explicitly(monkeypatch):
    import app.api.routes.chat as chat_module
    from app.services.chat_service import ChatService
    from httpx import ASGITransport, AsyncClient
    from app.main import app as real_app

    client_model = _CapturingModelClient([ProviderDelta(kind="content", text="不应生成")])
    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(
            model_client=client_model,
            search_provider=_ErrorSearchProvider("SEARCH_NOT_CONFIGURED", "联网搜索未配置"),
        ),
    )

    async with AsyncClient(
        transport=ASGITransport(app=real_app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "noconf_user", "noconf@example.com")
        conv_id = await _create_conv(client, token)
        events = []
        async with client.stream(
            "POST",
            f"/api/conversations/{conv_id}/messages/stream",
            json={"content": "最新消息", "model_id": "flash", "web_search": True},
            headers=_auth(token),
        ) as resp:
            async for line in resp.aiter_lines():
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))

    assert any(e["type"] == "error" and e["code"] == "SEARCH_NOT_CONFIGURED" for e in events)
    assert client_model.calls == []
