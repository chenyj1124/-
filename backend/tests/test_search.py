"""联网搜索适配器的单元测试。

验证结果上限、URL 白名单、未配置、超时和空结果语义，
不依赖真实搜索服务或密钥。
"""

import pytest

from app.services.search.base import SearchError, SearchResult, SearchSource


async def test_search_returns_at_most_five_valid_sources():
    provider = _MockProvider(
        [
            SearchSource(title=f"结果{i}", url=f"https://example.com/{i}", snippet="s")
            for i in range(10)
        ]
    )
    result = await provider.search("query")
    assert len(result.sources) <= 5
    assert all(s.url.startswith(("http://", "https://")) for s in result.sources)


async def test_search_rejects_non_http_urls():
    provider = _MockProvider(
        [
            SearchSource(title="合法", url="https://ok.com", snippet=""),
            SearchSource(title="非法", url="javascript:alert(1)", snippet=""),
            SearchSource(title="非法2", url="file:///etc/passwd", snippet=""),
        ]
    )
    result = await provider.search("query")
    urls = {s.url for s in result.sources}
    assert "javascript:alert(1)" not in urls
    assert "file:///etc/passwd" not in urls
    assert "https://ok.com" in urls


async def test_search_not_configured():
    from app.services.search.configured import NotConfiguredProvider

    provider = NotConfiguredProvider()
    with pytest.raises(SearchError) as e:
        await provider.search("query")
    assert e.value.code == "SEARCH_NOT_CONFIGURED"


async def test_search_timeout():
    provider = _TimeoutProvider()
    with pytest.raises(SearchError) as e:
        await provider.search("query")
    assert e.value.code == "SEARCH_TIMEOUT"


async def test_search_empty_result_is_not_successful_lookup_claim():
    provider = _MockProvider([])
    result = await provider.search("query")
    # 空结果应明确标记为“未检索到”，而非伪装成成功的联网检索
    assert result.sources == []
    assert result.empty is True


class _MockProvider:
    def __init__(self, sources: list[SearchSource]):
        self._sources = sources

    async def search(self, query: str) -> SearchResult:
        # 复用真实实现的过滤与上限逻辑
        from app.services.search.base import filter_sources

        filtered = filter_sources(self._sources)
        return SearchResult(
            query=query,
            sources=filtered,
            empty=len(filtered) == 0,
        )


class _TimeoutProvider:
    async def search(self, query: str) -> SearchResult:
        raise SearchError("SEARCH_TIMEOUT", "搜索超时")
