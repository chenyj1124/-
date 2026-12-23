"""基于 httpx 的真实上游模型客户端，流式读取并归一化。"""

import json

import httpx

from app.core.config import get_settings
from app.services.providers.deepseek import DeepSeekProvider, ProviderError, ProviderStream


class HttpModelClient:
    def __init__(self, provider: DeepSeekProvider, timeout: float):
        self._provider = provider
        self._timeout = timeout

    async def stream(self, upstream_id: str, messages: list[dict], max_tokens: int) -> ProviderStream:
        settings = get_settings()
        url = f"{self._provider.base_url.rstrip('/')}/chat/completions"
        payload = {
            "model": upstream_id,
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
        }
        headers = {
            "Authorization": f"Bearer {self._provider.api_key}",
            "Content-Type": "application/json",
        }
        stream = self._provider.new_stream()
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                async with client.stream(
                    "POST", url, json=payload, headers=headers
                ) as resp:
                    if resp.status_code == 429:
                        raise ProviderError("UPSTREAM_RATE_LIMITED", "模型服务限流")
                    if resp.status_code >= 400:
                        raise ProviderError("UPSTREAM_ERROR", f"模型服务错误 {resp.status_code}")
                    async for chunk in resp.aiter_bytes():
                        stream.feed(chunk)
        except ProviderError:
            raise
        except httpx.TimeoutException:
            raise ProviderError("UPSTREAM_TIMEOUT", "模型服务响应超时")
        except httpx.HTTPError as exc:
            raise ProviderError("UPSTREAM_ERROR", f"模型服务不可用: {type(exc).__name__}")
        return stream


def build_model_client() -> HttpModelClient | None:
    settings = get_settings()
    if not settings.deepseek_api_key:
        return None
    provider = DeepSeekProvider(
        api_key=settings.deepseek_api_key, base_url=settings.deepseek_base_url
    )
    return HttpModelClient(provider, timeout=settings.model_timeout_seconds)
