"""真实流式链路测试：上游分块到达即转发，不再整段缓冲。"""

import asyncio
import json
import time

import httpx
import pytest

from app.services.model_client import HttpModelClient
from app.services.providers.deepseek import DeepSeekProvider, ProviderError


def _sse(delta: dict) -> bytes:
    payload = {"choices": [{"delta": delta}]}
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n".encode("utf-8")


class _SlowByteStream(httpx.AsyncByteStream):
    def __init__(self, chunks: list[tuple[bytes, float]]):
        self._chunks = chunks

    async def __aiter__(self):
        for chunk, delay in self._chunks:
            if delay:
                await asyncio.sleep(delay)
            yield chunk


@pytest.mark.asyncio
async def test_model_client_streams_incrementally_before_upstream_finishes():
    chunks = [
        (_sse({"content": "第一段"}), 0.0),
        (_sse({"content": "第二段"}) + b"data: [DONE]\n\n", 0.35),
    ]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SlowByteStream(chunks),
        )

    provider = DeepSeekProvider(api_key="test-key", base_url="http://upstream.test")
    client = HttpModelClient(
        provider, timeout=5, transport=httpx.MockTransport(handler)
    )

    started = time.perf_counter()
    stream = await client.stream("mock-chat", [{"role": "user", "content": "hi"}], 100)
    arrivals: list[tuple[float, str]] = []
    async for delta in stream:
        arrivals.append((time.perf_counter() - started, delta.text))

    assert [text for _, text in arrivals] == ["第一段", "第二段"]
    first_at = arrivals[0][0]
    second_at = arrivals[1][0]
    # 第一个 delta 必须在第二块到达之前（约 0.35s 延迟）就产出
    assert first_at < 0.2, f"first delta arrived too late: {first_at:.3f}s"
    assert second_at >= 0.3
    assert second_at - first_at >= 0.25


class _TimeoutByteStream(httpx.AsyncByteStream):
    async def __aiter__(self):
        raise httpx.ReadTimeout("upstream stalled")
        yield b""  # pragma: no cover


@pytest.mark.asyncio
async def test_model_client_maps_timeout_during_streaming():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, stream=_TimeoutByteStream())

    provider = DeepSeekProvider(api_key="test-key", base_url="http://upstream.test")
    client = HttpModelClient(
        provider, timeout=5, transport=httpx.MockTransport(handler)
    )
    stream = await client.stream("mock-chat", [{"role": "user", "content": "hi"}], 100)
    with pytest.raises(ProviderError) as exc:
        async for _ in stream:
            pass
    assert exc.value.code == "UPSTREAM_TIMEOUT"


@pytest.mark.asyncio
async def test_model_client_maps_rate_limit_before_streaming():
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(429, json={"error": "rate limited"})

    provider = DeepSeekProvider(api_key="test-key", base_url="http://upstream.test")
    client = HttpModelClient(
        provider, timeout=5, transport=httpx.MockTransport(handler)
    )
    with pytest.raises(ProviderError) as exc:
        await client.stream("mock-chat", [{"role": "user", "content": "hi"}], 100)
    assert exc.value.code == "UPSTREAM_RATE_LIMITED"


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "upstream_id,deep_thinking,expected",
    [
        ("mock-flash", True, {"type": "enabled"}),
        ("mock-flash", False, None),
        ("deepseek-reasoner", True, None),
    ],
)
async def test_model_client_forwards_deep_thinking_to_upstream(
    upstream_id, deep_thinking, expected
):
    captured = {}

    def handler(request: httpx.Request) -> httpx.Response:
        captured["payload"] = json.loads(request.content)
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            stream=_SlowByteStream([(b"data: [DONE]\n\n", 0.0)]),
        )

    provider = DeepSeekProvider(api_key="test-key", base_url="http://upstream.test")
    client = HttpModelClient(
        provider, timeout=5, transport=httpx.MockTransport(handler)
    )
    stream = await client.stream(
        upstream_id,
        [{"role": "user", "content": "hi"}],
        100,
        deep_thinking=deep_thinking,
    )
    async for _ in stream:
        pass

    assert captured["payload"].get("thinking") == expected
