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


def test_assess_evidence_flags_stale_date_snapshot():
    """复现「今天几月几日」：日历工具页 + 过期日期快照不应判为证据充分。"""
    from datetime import datetime

    result = SearchResult(
        query="今天几月几日",
        sources=[
            SearchSource(
                "【今天是农历几月几日】今天是什么日子",
                "https://wannianli.tianqi.com/today",
                "1 天前 · 天气网万年历频道（wannianli.tianqi.com）为您提供今天是几月几日星期几新历日期、农历日期查询。",
            ),
            SearchSource(
                "今天是几月几日？今天日期、星期几与常见格式",
                "https://gettodaysdate.com/zh-hans/",
                "2 天之前 · 今天的日期 2026年12月22日星期二 今天是 2026年12月22日星期二。",
            ),
        ],
    )
    status, notice = assess_evidence(result, now=datetime(2026, 12, 23, 12, 0, 0))
    assert status == "weak"
    assert "过期" in notice or "快照" in notice
    assert "系统时间基准" in notice


def test_assess_evidence_flags_entry_only_tool_pages():
    result = SearchResult(
        query="今天几月几日",
        sources=[
            SearchSource("今天几号", "https://a.com", "欢迎来到今天几号！为您提供日期查询服务。"),
            SearchSource("农历查询", "https://b.com", "乾坤网为广大网友提供的在线农历阴历查询服务，可快速查到今天什么日子。"),
        ],
    )
    status, notice = assess_evidence(result)
    assert status == "weak"
    assert "查询工具入口" in notice


def test_assess_evidence_keeps_ok_for_fresh_concrete_sources():
    from datetime import datetime

    result = SearchResult(
        query="DeepSeek 定价",
        sources=[
            SearchSource("来源1", "https://a.com", "2026年8月13日 DeepSeek-V4-Pro 输入 3 元，输出 6 元，缓存命中 0.025 元。"),
            SearchSource("来源2", "https://b.com", "2026年12月1日 最新定价为输入 3 元、输出 6 元，详情见官方文档。"),
        ],
    )
    assert assess_evidence(result, now=datetime(2026, 12, 23, 12, 0, 0)) == ("ok", "")


def test_assess_evidence_conflict_takes_precedence_over_stale():
    result = SearchResult(
        query="最新模型",
        sources=[
            SearchSource("来源A", "https://a.com", "1 天前 · 2024年 最新模型为 DeepSeek-V3。"),
            SearchSource("来源B", "https://b.com", "1 天前 · 2026年 最新模型为 DeepSeek-V4-Pro。"),
        ],
    )
    status, notice = assess_evidence(result)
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


def test_normalize_search_query_removes_filler_and_time_words():
    from app.services.search.web import normalize_search_query

    assert normalize_search_query("今天保定的天气怎么样") == "保定天气"
    assert normalize_search_query("请问 DeepSeek 定价 是多少？") == "DeepSeek 定价"
    assert normalize_search_query("今天有什么新闻") == "新闻"
    assert normalize_search_query("今天") == "今天"


def test_filter_relevant_sources_drops_unrelated_results():
    from app.services.search.web import filter_relevant_sources

    sources = [
        SearchSource("日历网", "https://www.rili.com.cn/", "日历查询"),
        SearchSource("今天（1995年歌曲）", "https://baike.baidu.com/item/today", "刘德华演唱"),
        SearchSource("保定天气预报", "https://www.weather.com.cn/weather/101090201.shtml", "保定今日天气"),
        SearchSource("历史上的今天", "https://lishi.yyxw.com/dates", "历史事件"),
    ]
    kept = filter_relevant_sources(sources, "今天保定的天气怎么样")
    assert [s.title for s in kept] == ["保定天气预报"]


@pytest.mark.asyncio
async def test_bing_provider_uses_keyword_query_and_filters_irrelevant_results(monkeypatch):
    import httpx

    from app.services.search import web

    queries = []

    async def fake_request(*args, **kwargs):
        queries.append(kwargs["params"]["q"])
        if kwargs["params"]["q"] == "保定天气":
            return httpx.Response(
                200,
                text="""
                <li class="b_algo"><h2><a href="https://www.rili.com.cn/">日历网</a></h2>
                <p>今天是什么日子</p></li>
                <li class="b_algo"><h2><a href="https://www.weather.com.cn/weather/101090201.shtml">保定天气预报</a></h2>
                <p>保定今日天气，中央气象台天气信息。</p></li>
                """,
            )
        return httpx.Response(200, text="<html><body>没有结果</body></html>")

    class _AsyncClient:
        def __init__(self, handler):
            self._handler = handler

        async def __aenter__(self):
            return self

        async def __aexit__(self, *args):
            return False

        async def get(self, *args, **kwargs):
            return await self._handler(*args, **kwargs)

    monkeypatch.setattr(web.httpx, "AsyncClient", lambda *a, **kw: _AsyncClient(fake_request))
    provider = BingHtmlProvider(timeout_seconds=1)
    result = await provider.search("今天保定的天气怎么样")

    assert "保定天气" in queries
    assert result.query == "今天保定的天气怎么样"
    assert [s.title for s in result.sources] == ["保定天气预报"]
    assert result.empty is False
