"""真实联网搜索实现：Bing HTML 检索（无需第三方密钥）与证据评估。

设计要点：
- 仅使用 httpx 与 Python 标准库，不引入额外解析依赖；
- 只采纳 http/https 链接，去重并限制最多 MAX_SOURCES 条；
- 超时、HTTP 错误分别映射为 SEARCH_TIMEOUT / SEARCH_UPSTREAM_ERROR，
  绝不伪造网页内容或来源；
- assess_evidence 给出确定性的证据状态与提示，供模型与前端标注不确定性。
"""

import html
import re
from typing import Optional

import httpx

from app.core.config import get_settings
from app.services.search.base import (
    MAX_SOURCES,
    SearchError,
    SearchResult,
    SearchSource,
    filter_sources,
)

_BING_ENDPOINT = "https://www.bing.com/search"
_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/124.0 Safari/537.36"
)
_ALGO_RE = re.compile(r'<li class="b_algo".*?</li>', re.S)
_TITLE_RE = re.compile(r"<h2[^>]*>\s*<a[^>]*href=\"([^\"]+)\"[^>]*>(.*?)</a>", re.S)
_SNIPPET_RE = re.compile(r"<p[^>]*>(.*?)</p>", re.S)
_TAG_RE = re.compile(r"<[^>]+>")
_YEAR_RE = re.compile(r"(?<!\d)(20\d{2})\s*年")
_TIME_WORDS = ("最新", "目前", "当前", "现在", "今年")


def _clean(text: str) -> str:
    return re.sub(r"\s+", " ", html.unescape(_TAG_RE.sub("", text or ""))).strip()


def parse_bing_html(page: str) -> list[SearchSource]:
    """从 Bing 结果页提取合法、去重的来源列表。"""
    sources: list[SearchSource] = []
    seen: set[str] = set()
    for block in _ALGO_RE.findall(page):
        match = _TITLE_RE.search(block)
        if not match:
            continue
        url = html.unescape(match.group(1)).strip()
        title = _clean(match.group(2))
        if not url.startswith(("http://", "https://")) or not title:
            continue
        if url in seen:
            continue
        seen.add(url)
        cap = _SNIPPET_RE.search(block)
        sources.append(SearchSource(title=title, url=url, snippet=_clean(cap.group(1)) if cap else ""))
    return filter_sources(sources)[:MAX_SOURCES]


class BingHtmlProvider:
    """通过 Bing 搜索页获取真实检索结果，无需搜索服务密钥。"""

    def __init__(self, timeout_seconds: Optional[float] = None):
        settings = get_settings()
        self.timeout_seconds = timeout_seconds or settings.search_timeout_seconds

    async def search(self, query: str) -> SearchResult:
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": _USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
            ) as client:
                resp = await client.get(_BING_ENDPOINT, params={"q": query})
        except (httpx.TimeoutException, httpx.ConnectTimeout) as exc:
            raise SearchError("SEARCH_TIMEOUT", "联网搜索超时") from exc
        except httpx.HTTPError as exc:
            raise SearchError("SEARCH_UPSTREAM_ERROR", "联网搜索服务暂不可用") from exc

        if resp.status_code >= 400:
            raise SearchError("SEARCH_UPSTREAM_ERROR", f"联网搜索返回 HTTP {resp.status_code}")

        sources = parse_bing_html(resp.text)
        return SearchResult(
            query=query,
            sources=sources,
            empty=not sources,
        )


def assess_evidence(result: SearchResult) -> tuple[str, str]:
    """基于检索结果给出确定性证据状态与不确定性提示。

    返回 (status, notice)：
    - empty：未检索到任何来源
    - conflict：多个来源对“最新/当前”给出不同年份，存在冲突风险
    - weak：仅 1 条来源或摘要过短，证据不足
    - ok：有足够可交叉核验的来源
    """
    sources = result.sources
    if result.empty or not sources:
        return (
            "empty",
            "未检索到可核验的联网来源，回答未经外部资料核验，可能包含过时或不准确信息。",
        )

    # 冲突信号：多个来源在“最新/当前”语境下给出不同年份
    year_claims: set[int] = set()
    for s in sources:
        if any(word in (s.title + s.snippet) for word in _TIME_WORDS):
            year_claims.update(int(y) for y in _YEAR_RE.findall(s.snippet))
    if len(year_claims) >= 2:
        return (
            "conflict",
            "检索来源对时效信息存在不一致，回答已标注冲突，请以官方页面为准并交叉核验。",
        )

    avg_len = sum(len(s.snippet) for s in sources) / len(sources)
    if len(sources) < 2 or avg_len < 40:
        return (
            "weak",
            "可核验来源较少或摘要简略，证据不足，回答可能存在不确定性。",
        )

    return ("ok", "")


def failed_notice(reason: str = "") -> str:
    return (
        f"联网搜索失败（{reason}），未能核验事实与时效性；"
        "以下回答未经联网验证，请勿将其作为实时或权威依据。"
        if reason
        else "联网搜索失败，未能核验事实与时效性；以下回答未经联网验证，请勿将其作为实时或权威依据。"
    )
