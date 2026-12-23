"""UTF-8 跨分块增量解码边界测试。"""

import json

import pytest

from app.services.providers.deepseek import DeepSeekProvider


def _payload(text: str) -> bytes:
    obj = {"choices": [{"delta": {"content": text}}]}
    return f"data: {json.dumps(obj, ensure_ascii=False)}\n\n".encode("utf-8")


async def _collect(stream):
    out = []
    async for delta in stream:
        out.append(delta.text)
    return "".join(out)


@pytest.mark.asyncio
async def test_multibyte_character_split_at_every_byte_boundary():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    raw = _payload("中文测试🌍é")
    # 在每个字节位置二分，确保切在 3/4 字节字符内部也不产生替换符
    for cut in range(1, len(raw)):
        stream = provider.new_stream()
        stream.feed(raw[:cut])
        stream.feed(raw[cut:])
        stream.finish()
        assert await _collect(stream) == "中文测试🌍é", f"cut={cut} 解码损坏"


@pytest.mark.asyncio
async def test_multibyte_split_into_single_byte_chunks():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    raw = _payload("逐字节输入，不应乱码🚀")
    stream = provider.new_stream()
    for i in range(len(raw)):
        stream.feed(raw[i : i + 1])
    stream.finish()
    assert await _collect(stream) == "逐字节输入，不应乱码🚀"


@pytest.mark.asyncio
async def test_invalid_utf8_is_replaced_without_crashing():
    provider = DeepSeekProvider(api_key="test", base_url="http://unused")
    raw = _payload("ok").replace(b"ok", b"\xff\xfeok")
    stream = provider.new_stream()
    stream.feed(raw)
    stream.finish()
    text = await _collect(stream)
    assert text.endswith("ok")
    assert "\ufffd" in text
