"""聊天编排服务：搜索、模型调用、持久化与 SSE 事件排序。

模型调用与搜索都通过可注入的提供者接口完成，便于测试与替换；
不直接依赖真实网络。
"""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import AsyncIterator, Optional, Protocol

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message
from app.schemas.chat import ChatRequest, SearchSource
from app.services.model_registry import get_logical_model
from app.services.providers.deepseek import ProviderError, ProviderStream
from app.services.search.base import SearchError, SearchProvider
from app.services.search.configured import get_search_provider


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class ModelClient(Protocol):
    async def stream(
        self,
        upstream_id: str,
        messages: list[dict],
        max_tokens: int,
    ) -> ProviderStream: ...


@dataclass
class StreamConfig:
    conversation_id: str
    model_id: str
    deep_thinking: bool
    web_search: bool


class ChatService:
    def __init__(
        self,
        model_client: Optional[ModelClient] = None,
        search_provider: Optional[SearchProvider] = None,
    ):
        self._model_client = model_client
        self._search_provider = search_provider

    def _resolve_search_provider(self) -> SearchProvider:
        if self._search_provider is not None:
            return self._search_provider
        return get_search_provider()

    async def stream_chat(
        self,
        db: AsyncSession,
        conversation: Conversation,
        user_message: Message,
        assistant_message: Message,
        request: ChatRequest,
    ) -> AsyncIterator[dict]:
        """产出规范化 SSE 事件字典，并负责消息落库。"""
        model = get_logical_model(request.model_id)
        if model is None:
            yield _error("MODEL_NOT_FOUND", "未知模型")
            await self._finalize(db, assistant_message, "failed", "MODEL_NOT_FOUND")
            return
        if self._model_client is None:
            # 无可用模型客户端（未注入且真实密钥未配置）
            yield _error("MODEL_NOT_CONFIGURED", f"模型 {model.display_name} 未配置")
            await self._finalize(db, assistant_message, "failed", "MODEL_NOT_CONFIGURED")
            return
        if request.deep_thinking and not model.supports_reasoning:
            yield _error("REASONING_NOT_SUPPORTED", "该模型不支持深度思考")
            await self._finalize(db, assistant_message, "failed", "REASONING_NOT_SUPPORTED")
            return

        yield {
            "type": "ready",
            "conversation_id": conversation.id,
            "user_message_id": user_message.id,
            "assistant_message_id": assistant_message.id,
            "model_id": request.model_id,
        }

        sources: list[SearchSource] = []
        if request.web_search:
            yield {"type": "search_started"}
            try:
                result = await self._resolve_search_provider().search(user_message.content)
                sources = result.sources
                yield {
                    "type": "search_result",
                    "sources": [
                        {"title": s.title, "url": s.url, "snippet": s.snippet}
                        for s in sources
                    ],
                }
            except SearchError as exc:
                yield _error(exc.code, exc.message)
                await self._finalize(db, assistant_message, "failed", exc.code)
                return

        messages = [{"role": "user", "content": user_message.content}]
        if sources:
            context = "\n".join(f"[{i+1}] {s.title} {s.url}\n{s.snippet}" for i, s in enumerate(sources))
            messages.insert(
                0,
                {
                    "role": "system",
                    "content": f"以下是联网检索到的资料，请据此回答并标注来源：\n{context}",
                },
            )

        try:
            stream = await self._model_client.stream(
                upstream_id=model.upstream_id, messages=messages, max_tokens=4096
            )
        except ProviderError as exc:
            yield _error(exc.code, exc.message)
            await self._finalize(db, assistant_message, "failed", exc.code)
            return

        reasoning_parts: list[str] = []
        content_parts: list[str] = []
        async for delta in stream:
            if delta.kind == "reasoning":
                reasoning_parts.append(delta.text)
                yield {"type": "reasoning_delta", "delta": delta.text}
            elif delta.kind == "content":
                content_parts.append(delta.text)
                yield {"type": "content_delta", "delta": delta.text}

        assistant_message.content = "".join(content_parts)
        if reasoning_parts:
            assistant_message.reasoning_content = "".join(reasoning_parts)
        assistant_message.sources = (
            [{"title": s.title, "url": s.url, "snippet": s.snippet} for s in sources]
            or None
        )
        await self._finalize(db, assistant_message, "completed")
        yield {"type": "done", "message_id": assistant_message.id}

    async def _finalize(
        self,
        db: AsyncSession,
        message: Message,
        status: str,
        error_code: Optional[str] = None,
    ):
        message.status = status
        if error_code:
            message.error_code = error_code
        await db.commit()


def _error(code: str, message: str, retryable: bool = False) -> dict:
    return {"type": "error", "code": code, "message": message, "retryable": retryable}
