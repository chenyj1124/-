"""多轮对话上下文测试：后续提问必须携带同会话历史消息。"""

import json
from datetime import datetime, timedelta

import pytest
from httpx import ASGITransport, AsyncClient

from app.db.session import AsyncSessionLocal
from app.main import app
from app.models import Message
from app.services.chat_service import ChatService
from app.services.providers.deepseek import ProviderDelta, ProviderStream
from tests.test_chat_stream import (
    _auth,
    _create_conv,
    _patch_chat_service,
    _register_and_login,
    _stream,
)
from tests.test_grounding import _FakeSearchNone


class _CapturingModel:
    def __init__(self, reply: str):
        self.reply = reply
        self.calls: list[dict] = []

    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        from tests.test_chat_stream import make_stream
        self.calls.append({"upstream_id": upstream_id, "messages": messages})
        return make_stream([ProviderDelta(kind="content", text=self.reply)])


def _install(monkeypatch, model: _CapturingModel):
    import app.api.routes.chat as chat_module

    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(model_client=model, search_provider=_FakeSearchNone()),
    )


@pytest.mark.asyncio
async def test_second_turn_sends_prior_history_in_order(monkeypatch):
    model = _CapturingModel("第一轮回答")
    _install(monkeypatch, model)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "hist_user", "hist@example.com")
        conv_id = await _create_conv(client, token)
        body = {"model_id": "flash", "deep_thinking": False, "web_search": False}
        await _stream(client, conv_id, token, {"content": "第一问", **body})

        model.reply = "第二轮回答"
        await _stream(client, conv_id, token, {"content": "第二问", **body})

    assert len(model.calls) == 2
    second_messages = model.calls[1]["messages"]
    assert second_messages == [
        {"role": "user", "content": "第一问"},
        {"role": "assistant", "content": "第一轮回答"},
        {"role": "user", "content": "第二问"},
    ]


@pytest.mark.asyncio
async def test_history_is_isolated_by_conversation(monkeypatch):
    model = _CapturingModel("A 的回答")
    _install(monkeypatch, model)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "hist_iso", "hist_iso@example.com")
        conv_a = await _create_conv(client, token)
        conv_b = await _create_conv(client, token)
        body = {"model_id": "flash", "deep_thinking": False, "web_search": False}
        await _stream(client, conv_a, token, {"content": "A 的问题", **body})
        await _stream(client, conv_b, token, {"content": "B 的问题", **body})

    assert model.calls[1]["messages"] == [
        {"role": "user", "content": "B 的问题"}
    ]


@pytest.mark.asyncio
async def test_failed_assistant_message_excluded_from_history(monkeypatch):
    from app.services.providers.deepseek import ProviderError

    class _FailOnceModel(_CapturingModel):
        def __init__(self):
            super().__init__("正常回答")
            self.fail = True

        async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
            from tests.test_chat_stream import make_stream
            self.calls.append({"upstream_id": upstream_id, "messages": messages})
            if self.fail:
                self.fail = False
                raise ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时")
            return make_stream([ProviderDelta(kind="content", text=self.reply)])

    model = _FailOnceModel()
    _install(monkeypatch, model)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "hist_fail", "hist_fail@example.com")
        conv_id = await _create_conv(client, token)
        body = {"model_id": "flash", "deep_thinking": False, "web_search": False}
        await _stream(client, conv_id, token, {"content": "会失败的问题", **body})
        await _stream(client, conv_id, token, {"content": "再问一次", **body})

    second_messages = model.calls[1]["messages"]
    assert second_messages == [
        {"role": "user", "content": "会失败的问题"},
        {"role": "user", "content": "再问一次"},
    ]
    assert all(m["role"] != "assistant" for m in second_messages)


@pytest.mark.asyncio
async def test_history_limits_to_recent_messages(monkeypatch):
    model = _CapturingModel("新回答")
    _install(monkeypatch, model)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "hist_limit", "hist_limit@example.com")
        conv_id = await _create_conv(client, token)
        base = datetime(2026, 1, 1, 0, 0, 0)
        async with AsyncSessionLocal() as db:
            for i in range(25):
                db.add(
                    Message(
                        conversation_id=conv_id,
                        role="user" if i % 2 == 0 else "assistant",
                        content=f"历史{i}",
                        status="completed",
                        created_at=base + timedelta(seconds=i),
                    )
                )
            await db.commit()

        await _stream(
            client,
            conv_id,
            token,
            {"content": "当前问题", "model_id": "flash", "deep_thinking": False, "web_search": False},
        )

    messages = model.calls[0]["messages"]
    # 最近 20 条历史 + 当前用户消息
    assert len(messages) == 21
    assert messages[0]["content"] == "历史5"
    assert messages[-2]["content"] == "历史24"
    assert messages[-1] == {"role": "user", "content": "当前问题"}
