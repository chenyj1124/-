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
from datetime import date, datetime, timedelta, timezone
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
_CN_TZ = timezone(timedelta(hours=8))

# Bing 摘要前缀的相对抓取时间，如 "1 天前 ·"、"2 天之前 ·"
_RELATIVE_AGE_RE = re.compile(r"(?<!\d)(\d+)\s*(天|小时|分钟)\s*(?:之?前|以前)")
# 页面自称「今天」但给出的是一个固定日期（日历站的快照页）
_CLAIMED_TODAY_RE = re.compile(
    r"今天的日期\s*(20\d{2})年(\d{1,2})月(\d{1,2})日"
    r"|今天是\s*(20\d{2})年(\d{1,2})月(\d{1,2})日"
)
# 仅提供查询入口/导航而没有具体结论的工具页特征
_ENTRY_MARKERS = ("为您提供", "欢迎来到", "查询服务", "在线查询", "频道（", "频道(")

# 口语化提问中的虚词与泛时间词：Bing 中文检索常被“今天”等词带偏到日历/历史页面，
# 检索前剥离这些词、只保留主题关键词，可显著提升结果相关性。
_FILLER_RE = re.compile(
    r"(请问|帮我|告诉我|能不能|可不可以|怎么样|怎么|是什么|是多少|有什么|有哪些|什么|哪些|哪个|多少|是不是|有没有|"
    r"吗|呢|啊|吧|呀|的|了|是|有|一下|今天|今日|现在|目前|当前|最近|今年|本周|这周|"
    r"？|\?|！|!|，|,|。|\.|\s)+"
)


def normalize_search_query(query: str) -> str:
    """把自然语言问题转成更适合搜索引擎的关键词串。"""
    cleaned = _FILLER_RE.sub("", query or "").strip()
    # 在中英文/数字边界补空格，避免 "DeepSeek定价" 这类粘连影响分词
    cleaned = re.sub(r"([A-Za-z0-9])([\u4e00-\u9fff])", r"\1 \2", cleaned)
    cleaned = re.sub(r"([\u4e00-\u9fff])([A-Za-z0-9])", r"\1 \2", cleaned)
    return cleaned or (query or "").strip()


def _query_terms(query: str) -> list[str]:
    """提取用于相关性判定的中文二元组与英文/数字词。"""
    text = normalize_search_query(query).lower()
    terms: list[str] = []
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) == 1:
            terms.append(run)
        else:
            terms.extend(run[i : i + 2] for i in range(len(run) - 1))
    terms.extend(re.findall(r"[a-z0-9]{2,}", text))
    return list(dict.fromkeys(terms))


def filter_relevant_sources(sources: list[SearchSource], query: str) -> list[SearchSource]:
    """剔除与问题主题无关的检索结果，避免把日历/词条页当作事实依据。"""
    terms = _query_terms(query)
    if not terms:
        return sources[:MAX_SOURCES]
    relevant = [
        s
        for s in sources
        if any(
            term in f"{s.title} {s.snippet} {s.url}".lower()
            for term in terms
        )
    ]
    return relevant[:MAX_SOURCES]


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
        search_query = normalize_search_query(query)
        try:
            async with httpx.AsyncClient(
                timeout=self.timeout_seconds,
                follow_redirects=True,
                headers={"User-Agent": _USER_AGENT, "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8"},
            ) as client:
                resp = await client.get(_BING_ENDPOINT, params={"q": search_query})
                if resp.status_code >= 400:
                    raise SearchError(
                        "SEARCH_UPSTREAM_ERROR", f"联网搜索返回 HTTP {resp.status_code}"
                    )
                sources = filter_relevant_sources(parse_bing_html(resp.text), search_query)
                if not sources and search_query != query:
                    # 关键词化结果均不相关时，回退原始问题再检索一次
                    resp = await client.get(_BING_ENDPOINT, params={"q": query})
                    if resp.status_code >= 400:
                        raise SearchError(
                            "SEARCH_UPSTREAM_ERROR", f"联网搜索返回 HTTP {resp.status_code}"
                        )
                    sources = filter_relevant_sources(parse_bing_html(resp.text), search_query)
        except (httpx.TimeoutException, httpx.ConnectTimeout) as exc:
            raise SearchError("SEARCH_TIMEOUT", "联网搜索超时") from exc
        except httpx.HTTPError as exc:
            raise SearchError("SEARCH_UPSTREAM_ERROR", "联网搜索服务暂不可用") from exc

        return SearchResult(
            query=query,
            sources=sources,
            empty=not sources,
        )


def _relative_age_days(snippet: str) -> float:
    """解析摘要前缀的相对抓取时间，无标记时视为新鲜（0）。"""
    match = _RELATIVE_AGE_RE.search(snippet[:40])
    if not match:
        return 0.0
    amount, unit = int(match.group(1)), match.group(2)
    if unit == "天":
        return float(amount)
    if unit == "小时":
        return amount / 24
    return amount / 1440


def _claimed_today_is_stale(snippet: str, today: date) -> bool:
    """页面自称「今天」却给出与当前日期不符的日期，说明是过期快照。"""
    match = _CLAIMED_TODAY_RE.search(snippet)
    if not match:
        return False
    year, month, day = (
        (match.group(1), match.group(2), match.group(3))
        if match.group(1)
        else (match.group(4), match.group(5), match.group(6))
    )
    try:
        claimed = date(int(year), int(month), int(day))
    except ValueError:
        return False
    return claimed != today


def _is_low_quality_source(source: SearchSource, today: date) -> bool:
    """识别「过期快照页」与「只提供查询入口的工具页」。

    这类来源看似相关（标题含问题关键词），却无法为时效性问题提供
    可核验的具体结论，不应被当作充分证据。
    """
    text = f"{source.title} {source.snippet}"
    if _relative_age_days(source.snippet) >= 1:
        return True
    if _claimed_today_is_stale(source.snippet, today):
        return True
    return any(marker in text for marker in _ENTRY_MARKERS)


def assess_evidence(
    result: SearchResult, now: Optional[datetime] = None
) -> tuple[str, str]:
    """基于检索结果给出确定性证据状态与不确定性提示。

    返回 (status, notice)：
    - empty：未检索到任何来源
    - conflict：多个来源对“最新/当前”给出不同年份，存在冲突风险
    - weak：仅 1 条来源、摘要过短，或来源均为过期快照/查询工具入口
    - ok：有足够可交叉核验的来源

    now 为测试注入点（naive UTC 或带时区 datetime）。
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

    current = now if now is not None else datetime.now(timezone.utc)
    today = (
        current.astimezone(_CN_TZ)
        if current.tzinfo is not None
        else current + timedelta(hours=8)
    ).date()
    low_quality = sum(1 for s in sources if _is_low_quality_source(s, today))
    if low_quality == len(sources):
        return (
            "weak",
            "检索来源多为查询工具入口或明显早于当前日期的页面快照，"
            "未提供可核验的具体结论或可能已过期；"
            "时效性信息请以【系统时间基准】与官方页面为准，并点击来源链接核验。",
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
