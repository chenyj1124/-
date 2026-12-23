from typing import Optional

from pydantic import BaseModel, Field


class ModelInfo(BaseModel):
    id: str
    display_name: str
    supports_reasoning: bool
    upstream_id: str
    available: bool


class ChatRequest(BaseModel):
    content: str = Field(min_length=1, max_length=8000)
    model_id: str = Field(default="flash", max_length=50)
    deep_thinking: bool = False
    web_search: bool = False


class SearchSource(BaseModel):
    title: str
    url: str
    snippet: str = ""


class SSEEvent(BaseModel):
    """SSE 事件的 data 负载基类。"""

    type: str
