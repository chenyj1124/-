"""根据环境变量选择搜索实现。

- 未配置 search_provider 时返回 NotConfiguredProvider，抛 SEARCH_NOT_CONFIGURED。
- 配置 "mock" 时返回无结果 provider，用于开发联调（不伪造内容）。
- 配置其他 provider（如 "tavily"）时，后续可在此扩展真实实现。
"""

from app.core.config import get_settings
from app.services.search.base import (
    SearchError,
    SearchProvider,
    SearchResult,
)


class NotConfiguredProvider:
    async def search(self, query: str) -> SearchResult:
        raise SearchError(
            "SEARCH_NOT_CONFIGURED",
            "联网搜索未配置，请在后端配置搜索服务密钥",
        )


class EmptyProvider:
    """开发占位：明确返回“未检索到结果”，不伪造网页内容。"""

    async def search(self, query: str) -> SearchResult:
        return SearchResult(query=query, sources=[], empty=True)


def get_search_provider() -> SearchProvider:
    settings = get_settings()
    provider = (settings.search_provider or "").strip().lower()
    if not provider:
        return NotConfiguredProvider()
    if provider == "mock":
        return EmptyProvider()
    # 预留：真实 provider 扩展点
    raise SearchError("SEARCH_PROVIDER_UNKNOWN", f"未知搜索提供方: {provider}")
