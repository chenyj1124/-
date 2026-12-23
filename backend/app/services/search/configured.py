"""根据环境变量选择搜索实现。

- 未配置 search_provider 时返回 NotConfiguredProvider，抛 SEARCH_NOT_CONFIGURED。
- "bing"：真实联网搜索（Bing 结果页，无需搜索密钥）。
- "tavily"：真实联网搜索（需 SEARCH_API_KEY）。
- "mock"：返回无结果 provider，仅用于开发联调（不伪造内容）。
"""

import httpx

from app.core.config import get_settings
from app.services.search.base import (
    SearchError,
    SearchProvider,
    SearchResult,
    SearchSource,
    filter_sources,
)
from app.services.search.web import BingHtmlProvider


class NotConfiguredProvider:
    async def search(self, query: str) -> SearchResult:
        raise SearchError(
            "SEARCH_NOT_CONFIGURED",
            "联网搜索未配置，请在后端配置搜索服务",
        )


class EmptyProvider:
    """开发占位：明确返回“未检索到结果”，不伪造网页内容。"""

    async def search(self, query: str) -> SearchResult:
        return SearchResult(query=query, sources=[], empty=True)


class TavilyProvider:
    """Tavily API 实现，需配置 SEARCH_API_KEY。"""

    def __init__(self, api_key: str, base_url: str = "", timeout_seconds: float = 10.0):
        self._api_key = api_key
        self._endpoint = (base_url or "https://api.tavily.com/search").rstrip("/")
        self._timeout = timeout_seconds

    async def search(self, query: str) -> SearchResult:
        try:
            async with httpx.AsyncClient(timeout=self._timeout) as client:
                resp = await client.post(
                    self._endpoint,
                    json={"api_key": self._api_key, "query": query, "max_results": 5},
                )
        except httpx.TimeoutException as exc:
            raise SearchError("SEARCH_TIMEOUT", "联网搜索超时") from exc
        except httpx.HTTPError as exc:
            raise SearchError("SEARCH_UPSTREAM_ERROR", "联网搜索服务暂不可用") from exc

        if resp.status_code in (401, 403):
            raise SearchError("SEARCH_AUTH_FAILED", "搜索服务密钥无效")
        if resp.status_code >= 400:
            raise SearchError("SEARCH_UPSTREAM_ERROR", f"联网搜索返回 HTTP {resp.status_code}")

        try:
            payload = resp.json()
        except ValueError as exc:
            raise SearchError("SEARCH_UPSTREAM_ERROR", "搜索服务返回格式错误") from exc

        sources = filter_sources(
            [
                SearchSource(
                    title=str(item.get("title", "")),
                    url=str(item.get("url", "")),
                    snippet=str(item.get("content", "")),
                )
                for item in (payload.get("results") or [])
                if isinstance(item, dict)
            ]
        )
        return SearchResult(query=query, sources=sources, empty=not sources)


def get_search_provider() -> SearchProvider:
    settings = get_settings()
    provider = (settings.search_provider or "").strip().lower()
    if not provider:
        return NotConfiguredProvider()
    if provider == "mock":
        return EmptyProvider()
    if provider == "bing":
        return BingHtmlProvider(timeout_seconds=settings.search_timeout_seconds)
    if provider == "tavily":
        if not settings.search_api_key:
            raise SearchError("SEARCH_NOT_CONFIGURED", "Tavily 搜索未配置密钥")
        return TavilyProvider(
            api_key=settings.search_api_key,
            base_url=settings.search_base_url,
            timeout_seconds=settings.search_timeout_seconds,
        )
    raise SearchError("SEARCH_PROVIDER_UNKNOWN", f"未知搜索提供方: {provider}")
