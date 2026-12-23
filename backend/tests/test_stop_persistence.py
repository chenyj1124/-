"""停止/断连落库测试：已生成内容不得丢失，状态不能卡在 streaming。"""

import asyncio
import json

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app
from app.services.providers.deepseek import ProviderError, ProviderStream
from tests.test_chat_stream import (
    _auth,
    _create_conv,
    _patch_chat_service,
    _register_and_login,
)
from tests.test_grounding import _FakeSearchNone


def _sse_bytes(delta: dict) -> bytes:
    return f"data: {json.dumps({'choices': [{'delta': delta}]}, ensure_ascii=False)}\n\n".encode()


class _TrackingSlowModel:
    """先产出一段正文，随后长时间挂起，直到上游任务被取消。"""

    def __init__(self):
        self.cancelled = asyncio.Event()

    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        stream = ProviderStream()
        stream.feed(_sse_bytes({"content": "已生成的部分"}))

        async def later():
            try:
                await asyncio.sleep(30)
            except asyncio.CancelledError:
                self.cancelled.set()
                raise

        task = asyncio.create_task(later())
        stream.attach_task(task)
        return stream


async def _post_stream_and_disconnect(
    token: str, conv_id: str, body: dict, *, disconnect_after: bytes
) -> bytes:
    """直接驱动 ASGI，收到指定内容后模拟客户端断开连接。"""
    raw_body = json.dumps(body).encode("utf-8")
    disconnect = asyncio.Event()
    response_chunks: list[bytes] = []
    request_sent = False

    async def receive():
        nonlocal request_sent
        if not request_sent:
            request_sent = True
            return {"type": "http.request", "body": raw_body, "more_body": False}
        await disconnect.wait()
        return {"type": "http.disconnect"}

    async def send(message):
        if message["type"] == "http.response.body":
            chunk = message.get("body", b"")
            if chunk:
                response_chunks.append(chunk)
                if disconnect_after in chunk:
                    disconnect.set()

    scope = {
        "type": "http",
        "asgi": {"version": "3.0"},
        "http_version": "1.1",
        "method": "POST",
        "scheme": "http",
        "path": f"/api/conversations/{conv_id}/messages/stream",
        "raw_path": f"/api/conversations/{conv_id}/messages/stream".encode(),
        "query_string": b"",
        "headers": [
            (b"authorization", f"Bearer {token}".encode()),
            (b"content-type", b"application/json"),
            (b"content-length", str(len(raw_body)).encode()),
        ],
        "client": ("127.0.0.1", 12345),
        "server": ("test", 80),
    }
    await asyncio.wait_for(app(scope, receive, send), timeout=5)
    return b"".join(response_chunks)


@pytest.mark.asyncio
async def test_client_disconnect_persists_partial_content_as_stopped(monkeypatch):
    model = _TrackingSlowModel()
    _patch_chat_service(
        monkeypatch, model_client=model, search_provider=_FakeSearchNone()
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "stop_user", "stop@example.com")
        conv_id = await _create_conv(client, token)
        raw = await _post_stream_and_disconnect(
            token,
            conv_id,
            {
                "content": "问题",
                "model_id": "flash",
                "deep_thinking": False,
                "web_search": False,
            },
            disconnect_after=b'"content_delta"',
        )
        assert b'"content_delta"' in raw

        # 等待服务端取消并落库
        await asyncio.sleep(0.2)
        msgs = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )

    assistant = [m for m in msgs.json() if m["role"] == "assistant"][0]
    assert assistant["status"] == "stopped"
    assert assistant["content"] == "已生成的部分"
    assert assistant["error_code"] is None
    assert model.cancelled.is_set(), "断开后应关闭上游读取任务"


class _FailAfterPartialModel:
    async def stream(self, upstream_id, messages, max_tokens, deep_thinking=False):
        stream = ProviderStream()
        stream.feed(_sse_bytes({"content": "前半段"}))
        stream.fail(ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时"))
        return stream


@pytest.mark.asyncio
async def test_upstream_error_mid_stream_keeps_partial_content(monkeypatch):
    _patch_chat_service(
        monkeypatch,
        model_client=_FailAfterPartialModel(),
        search_provider=_FakeSearchNone(),
    )
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "midfail_user", "midfail@example.com")
        conv_id = await _create_conv(client, token)
        async with client.stream(
            "POST",
            f"/api/conversations/{conv_id}/messages/stream",
            json={
                "content": "问题",
                "model_id": "flash",
                "deep_thinking": False,
                "web_search": False,
            },
            headers=_auth(token),
        ) as resp:
            events = [
                json.loads(line[5:].strip())
                async for line in resp.aiter_lines()
                if line.startswith("data:")
            ]
        msgs = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )

    assert events[-1]["type"] == "error"
    assert events[-1]["code"] == "UPSTREAM_TIMEOUT"
    assistant = [m for m in msgs.json() if m["role"] == "assistant"][0]
    assert assistant["status"] == "failed"
    assert assistant["error_code"] == "UPSTREAM_TIMEOUT"
    assert assistant["content"] == "前半段"
