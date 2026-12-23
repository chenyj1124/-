"""DeepSeek（OpenAI 兼容）上游流式适配器。

职责：
- 增量解析上游 SSE 字节流，把 reasoning_content 与 content 分别归一化为内部 delta。
- 多字节 UTF-8 跨块安全解码（内部维护字节缓冲）。
- 异常映射为稳定错误码，日志不输出密钥。
"""

import asyncio
import codecs
import json
from dataclasses import dataclass
from typing import AsyncIterator, Optional

_SENTINEL = object()


class ProviderError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class ProviderDelta:
    kind: str  # "reasoning" | "content"
    text: str


class _StreamFailure:
    def __init__(self, exc: ProviderError):
        self.exc = exc


class ProviderStream:
    """有状态的增量 SSE 解析器：逐块 feed 字节，异步迭代时实时产出 delta。"""

    def __init__(self):
        self._buffer = ""
        self._decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
        self._queue: asyncio.Queue = asyncio.Queue()
        self._closed = False
        self._task: Optional[asyncio.Task] = None

    def feed(self, chunk: bytes) -> None:
        # 增量解码：完整多字节字符跨分块保留在解码器内部，不会被打断成乱码
        self._buffer += self._decoder.decode(chunk, final=False)
        while "\n\n" in self._buffer:
            block, self._buffer = self._buffer.split("\n\n", 1)
            self._parse_block(block)
        # 处理末尾不含双换行的最后一块（finish 事件）
        if self._buffer.startswith("data:") and "[DONE]" in self._buffer:
            self._buffer = ""

    def _parse_block(self, block: str) -> None:
        for line in block.splitlines():
            if not line.startswith("data:"):
                continue
            payload = line[len("data:"):].strip()
            if not payload or payload == "[DONE]":
                continue
            try:
                obj = json.loads(payload)
            except json.JSONDecodeError:
                continue
            delta = _extract_delta(obj)
            if delta is not None:
                self._queue.put_nowait(delta)

    def finish(self) -> None:
        """上游正常结束：刷新尾部残余块并通知迭代器结束。"""
        if self._closed:
            return
        self._buffer += self._decoder.decode(b"", final=True)
        if self._buffer.strip():
            self._parse_block(self._buffer)
        self._buffer = ""
        self._closed = True
        self._queue.put_nowait(_SENTINEL)

    def fail(self, exc: ProviderError) -> None:
        """上游异常：把错误传给正在迭代的消费方。"""
        if self._closed:
            return
        self._closed = True
        self._queue.put_nowait(_StreamFailure(exc))

    def attach_task(self, task: asyncio.Task) -> None:
        self._task = task

    def close(self) -> None:
        """客户端停止/断连时取消后台读取任务，释放上游连接。"""
        if self._task is not None and not self._task.done():
            self._task.cancel()

    async def __aiter__(self) -> AsyncIterator[ProviderDelta]:
        while True:
            item = await self._queue.get()
            if item is _SENTINEL:
                break
            if isinstance(item, _StreamFailure):
                raise item.exc
            yield item


class DeepSeekProvider:
    def __init__(self, api_key: str, base_url: str):
        self.api_key = api_key
        self.base_url = base_url

    def new_stream(self) -> ProviderStream:
        return ProviderStream()

    def parse_bytes(self, raw: bytes) -> ProviderStream:
        """一次性解析完整字节流，返回可异步迭代的流。"""
        stream = self.new_stream()
        stream.feed(raw)
        stream.finish()
        return stream

    async def map_error(self, exc: Exception) -> None:
        """把上游异常映射为 ProviderError；抛出 ProviderError。"""
        msg = str(exc).lower()
        if "timed out" in msg or "timeout" in msg:
            raise ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时")
        if "429" in msg or "rate limit" in msg or "too many" in msg:
            raise ProviderError("UPSTREAM_RATE_LIMITED", "模型服务限流")
        raise ProviderError("UPSTREAM_ERROR", "模型服务暂不可用")


def _extract_delta(obj: dict) -> Optional[ProviderDelta]:
    try:
        choices = obj.get("choices", [])
        if not choices:
            return None
        delta = choices[0].get("delta", {}) or {}
    except (AttributeError, IndexError, TypeError):
        return None
    if "reasoning_content" in delta and delta["reasoning_content"]:
        return ProviderDelta(kind="reasoning", text=delta["reasoning_content"])
    if "content" in delta and delta["content"]:
        return ProviderDelta(kind="content", text=delta["content"])
    return None
