"""真实联网搜索适配器与证据评估测试。"""

import pytest

from app.services.search.base import SearchError, SearchResult, SearchSource, filter_sources
from app.services.search.web import (
    BingHtmlProvider,
    assess_evidence,
    parse_bing_html,
)


# 最小化的 Bing 结果页片段，覆盖标题、链接、摘要、非 http 链接和重复项
BING_HTML_SNIPPET = """
<html><body><ol id="b_results">
<li class="b_algo">
  <h2><a href="https://www.deepseek.com/platform/">DeepSeek API 开放平台</a></h2>
  <div class="b_caption"><p>2026年8月13日 · DeepSeek-V4-Pro 百万 tokens 输入 3 元，输出 6 元。</p></div>
</li>
<li class="b_algo">
  <h2><a href="https://api-docs.example.com/pricing">模型定价文档</a></h2>
  <div class="b_caption"><p>2026年12月1日 · 最新定价：输入 3 元，输出 6 元。</p></div>
</li>
<li class="b_algo">
  <h2><a href="javascript:alert(1)">非法链接</a></h2>
  <div class="b_caption"><p>不应被采纳</p></div>
</li>
<li class="b_algo">
  <h2><a href="https://www.deepseek.com/platform/">重复链接</a></h2>
  <div class="b_caption"><p>重复项应去重</p></div>
</li>
</ol></body></html>
"""


def test_parse_bing_html_extracts_clean_sources():
    sources = parse_bing_html(BING_HTML_SNIPPET)
    assert len(sources) == 2
    assert sources[0].title == "DeepSeek API 开放平台"
    assert sources[0].url == "https://www.deepseek.com/platform/"
    assert "DeepSeek-V4-Pro" in sources[0].snippet
    assert sources[1].url == "https://api-docs.example.com/pricing"


def test_filter_sources_keeps_max_five_http_urls():
    sources = [SearchSource(title=f"结果{i}", url=f"https://example.com/{i}") for i in range(8)]
    sources.insert(0, SearchSource(title="非法", url="javascript:alert(1)"))
    assert len(filter_sources(sources)) == 5


@pytest.mark.asyncio
async def test_bing_provider_timeout_raises_search_timeout(monkeypatch):
    import httpx

    from app.services.search import web

    async def fake_request(*args, **kwargs):
        raise httpx.TimeoutException("timed out")

    monkeypatch.setattr(web.httpx, "AsyncClient", lambda *a, **kw: _FakeClient(fake_request))
    provider = BingHtmlProvider(timeout_seconds=0.1)
    with pytest.raises(SearchError) as e:
        await provider.search("DeepSeek V4")
    assert e.value.code == "SEARCH_TIMEOUT"


@pytest.mark.asyncio
async def test_bing_provider_http_error_raises_upstream_error(monkeypatch):
    import httpx

    from app.services.search import web

    async def fake_request(*args, **kwargs):
        return httpx.Response(503, text="Service Unavailable")

    monkeypatch.setattr(web.httpx, "AsyncClient", lambda *a, **kw: _FakeClient(fake_request))
    provider = BingHtmlProvider(timeout_seconds=1)
    with pytest.raises(SearchError) as e:
        await provider.search("DeepSeek V4")
    assert e.value.code == "SEARCH_UPSTREAM_ERROR"


@pytest.mark.asyncio
async def test_bing_provider_empty_page_returns_empty_result(monkeypatch):
    import httpx

    from app.services.search import web

    async def fake_request(*args, **kwargs):
        return httpx.Response(200, text="<html><body>没有结果</body></html>")

    monkeypatch.setattr(web.httpx, "AsyncClient", lambda *a, **kw: _FakeClient(fake_request))
    provider = BingHtmlProvider(timeout_seconds=1)
    result = await provider.search("不存在的查询xyz")
    assert result.sources == []
    assert result.empty is True


@pytest.mark.asyncio
async def test_bing_provider_returns_real_sources(monkeypatch):
    import httpx

    from app.services.search import web

    async def fake_request(*args, **kwargs):
        return httpx.Response(200, text=BING_HTML_SNIPPET)

    monkeypatch.setattr(web.httpx, "AsyncClient", lambda *a, **kw: _FakeClient(fake_request))
    provider = BingHtmlProvider(timeout_seconds=1)
    result = await provider.search("DeepSeek 定价")
    assert len(result.sources) == 2
    assert result.empty is False
    assert result.query == "DeepSeek 定价"


def test_assess_evidence_states():
    empty = SearchResult(query="q", sources=[])
    assert assess_evidence(empty)[0] == "empty"

    weak = SearchResult(query="q", sources=[SearchSource("标题", "https://a.com", "短")])
    assert assess_evidence(weak)[0] == "weak"

    good = SearchResult(
        query="q",
        sources=[
            SearchSource("来源1", "https://a.com", "2026年8月13日 DeepSeek-V4-Pro 输入 3 元，输出 6 元，缓存命中 0.025 元。"),
            SearchSource("来源2", "https://b.com", "2026年12月1日 最新定价为输入 3 元、输出 6 元，详情见官方文档。"),
        ],
    )
    assert assess_evidence(good)[0] == "ok"


def test_assess_evidence_flags_conflicting_years():
    conflict = SearchResult(
        query="DeepSeek 最新模型版本",
        sources=[
            SearchSource("来源A", "https://a.com", "2024年 最新模型为 DeepSeek-V3，发布时间见官方公告。"),
            SearchSource("来源B", "https://b.com", "2026年 最新模型为 DeepSeek-V4-Pro，发布时间见官方公告。"),
        ],
    )
    status, notice = assess_evidence(conflict)
    assert status == "conflict"
    assert "冲突" in notice or "不一致" in notice


class _FakeClient:
    def __init__(self, handler):
        self._handler = handler

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get(self, *args, **kwargs):
        return await self._handler(*args, **kwargs)
