"""会话列表排序测试：最近发消息的会话置顶，空白会话按创建时间倒序。"""

import asyncio

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.chat_service import ChatService
from app.services.providers.deepseek import ProviderDelta
from tests.test_chat_stream import (
    _auth,
    _create_conv,
    _register_and_login,
    _stream,
    make_stream,
)
from tests.test_grounding import _FakeSearchNone


class _OkModel:
    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        return make_stream([ProviderDelta(kind="content", text="ok")])


def _patch(monkeypatch):
    import app.api.routes.chat as chat_module

    monkeypatch.setattr(
        chat_module,
        "get_chat_service",
        lambda: ChatService(model_client=_OkModel(), search_provider=_FakeSearchNone()),
    )


async def _titles(client: AsyncClient, token: str) -> list[str]:
    resp = await client.get("/api/conversations", headers=_auth(token))
    assert resp.status_code == 200
    return [c["title"] for c in resp.json()]


@pytest.mark.asyncio
async def test_list_orders_by_recent_activity_then_creation_desc(monkeypatch):
    _patch(monkeypatch)
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "order_user2", "order2@example.com")
        # 登录自动创建 conv0（标题“新会话”），再手动创建 A、B
        conv_a = await _create_conv(client, token)
        await client.patch(
            f"/api/conversations/{conv_a}", json={"title": "会话A"}, headers=_auth(token)
        )
        await asyncio.sleep(0.01)
        conv_b = await _create_conv(client, token)
        await client.patch(
            f"/api/conversations/{conv_b}", json={"title": "会话B"}, headers=_auth(token)
        )

        # 初始：空白会话按创建时间倒序
        assert await _titles(client, token) == ["会话B", "会话A", "新会话"]

        body = {"model_id": "flash", "deep_thinking": False, "web_search": False}
        await _stream(client, conv_a, token, {"content": "在A发消息", **body})
        assert await _titles(client, token) == ["会话A", "会话B", "新会话"]

        await asyncio.sleep(0.01)
        await _stream(client, conv_b, token, {"content": "在B发消息", **body})
        assert await _titles(client, token) == ["会话B", "会话A", "新会话"]

        listed = (await client.get("/api/conversations", headers=_auth(token))).json()
        by_title = {c["title"]: c for c in listed}
        assert by_title["会话A"]["last_message_at"] is not None
        assert by_title["会话B"]["last_message_at"] is not None
        assert by_title["新会话"]["last_message_at"] is None
