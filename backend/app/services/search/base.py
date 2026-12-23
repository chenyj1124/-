"""搜索适配器接口与通用逻辑。"""

from dataclasses import dataclass, field
from typing import Protocol


class SearchError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


@dataclass
class SearchSource:
    title: str
    url: str
    snippet: str = ""


@dataclass
class SearchResult:
    query: str
    sources: list[SearchSource] = field(default_factory=list)
    empty: bool = False


MAX_SOURCES = 5


def filter_sources(sources: list[SearchSource]) -> list[SearchSource]:
    """只保留合法 HTTP(S) 来源，并限制结果数量上限。"""
    valid: list[SearchSource] = []
    for s in sources:
        if not s.url.startswith(("http://", "https://")):
            continue
        valid.append(s)
    return valid[:MAX_SOURCES]


class SearchProvider(Protocol):
    async def search(self, query: str) -> SearchResult: ...
