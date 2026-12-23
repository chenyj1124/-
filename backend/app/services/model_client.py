"""基于 httpx 的真实上游模型客户端，流式读取并归一化。"""

import asyncio

import httpx

from app.core.config import get_settings
from app.services.providers.deepseek import DeepSeekProvider, ProviderError, ProviderStream


class HttpModelClient:
    def __init__(
        self,
        provider: DeepSeekProvider,
        timeout: float,
        transport: httpx.AsyncBaseTransport | None = None,
    ):
        self._provider = provider
        self._timeout = timeout
        self._transport = transport

    async def stream(
        self,
        upstream_id: str,
        messages: list[dict],
        max_tokens: int,
        deep_thinking: bool = False,
    ) -> ProviderStream:
        settings = get_settings()
        url = f"{self._provider.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": upstream_id,
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
        }
        # 深度思考开关透传给支持 thinking 参数的上游；reasoner 默认始终思考，无需重复声明
        if deep_thinking and "reasoner" not in upstream_id:
            payload["thinking"] = {"type": "enabled"}
        headers = {
            "Authorization": f"Bearer {self._provider.api_key}",
            "Content-Type": "application/json",
        }
        stream = self._provider.new_stream()
        client = httpx.AsyncClient(timeout=self._timeout, transport=self._transport)
        try:
            request = client.build_request("POST", url, json=payload, headers=headers)
            response = await client.send(request, stream=True)
        except httpx.TimeoutException:
            await client.aclose()
            raise ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时")
        except httpx.HTTPError as exc:
            await client.aclose()
            raise ProviderError("UPSTREAM_ERROR", f"模型服务不可用: {type(exc).__name__}")

        if response.status_code == 429:
            await response.aclose()
            await client.aclose()
            raise ProviderError("UPSTREAM_RATE_LIMITED", "模型服务限流")
        if response.status_code >= 400:
            await response.aclose()
            await client.aclose()
            raise ProviderError("UPSTREAM_ERROR", f"模型服务错误 {response.status_code}")

        # 后台持续读取上游分块并喂给 ProviderStream；stream() 收到响应头即返回，
        # 消费方可以边接收边产出 SSE，而不是等上游生成完毕。
        async def _pump():
            try:
                async for chunk in response.aiter_bytes():
                    stream.feed(chunk)
                stream.finish()
            except asyncio.CancelledError:
                raise
            except httpx.TimeoutException:
                stream.fail(ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时"))
            except httpx.HTTPError as exc:
                stream.fail(
                    ProviderError("UPSTREAM_ERROR", f"模型服务不可用: {type(exc).__name__}")
                )
            finally:
                await response.aclose()
                await client.aclose()

        task = asyncio.create_task(_pump())
        stream.attach_task(task)
        return stream


def build_model_client() -> HttpModelClient | None:
    settings = get_settings()
    if not settings.deepseek_api_key:
        return None
    provider = DeepSeekProvider(
        api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url
    )
    return HttpModelClient(provider, timeout=settings.model_timeout_seconds)
