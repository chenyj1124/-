"""聊天编排服务：搜索、模型调用、持久化与 SSE 事件排序。

模型调用与搜索都通过可注入的提供者接口完成，便于测试与替换；
不直接依赖真实网络。

事实性回答规则：
- 开启联网搜索时，始终向模型注入基于检索结果的约束提示；
- 有来源时要求按 [编号] 引用并禁止编造；
- 空结果、证据不足、来源冲突或搜索失败时，强制披露不确定性，
  不得让模型仅凭过时记忆给出看似权威的回答。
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
from app.services.search.web import assess_evidence, failed_notice


def _now() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


def build_grounding_prompt(
    query: str,
    sources: list[SearchSource],
    status: str = "ok",
    notice: str = "",
) -> str:
    """构造基于检索结果的强约束 system prompt。

    无论检索是否命中，只要用户开启了联网搜索，都必须让模型明确
    依据来源或披露不确定性，避免依赖过时记忆或编造信息。
    """
    prompt = (
        "你是严谨的 AI 助手。用户开启了联网搜索，回答必须遵守以下事实性规则：\n"
        "1. 仅依据【联网检索资料】回答事实性、时效性或数据类问题；"
        "不得依赖过时记忆补全，不得编造具体数字、日期、链接或结论。\n"
        "2. 每个事实性陈述后必须用 [编号] 标注对应来源，例如 [1]、[2]；"
        "编号必须与资料列表一致，不得引用不存在的编号。\n"
        "3. 若资料不足以回答、资料之间互相矛盾，或资料中找不到依据，"
        "必须明确写出「资料不足」或「来源存在冲突，无法确认」，"
        "并说明不确定性，不得猜测或用常识冒充检索结论。\n"
        "4. 不得声称已核验未出现在资料中的信息；如需用户进一步确认，"
        "应提示点击对应来源链接核验。\n"
        "5. 回答使用 Markdown，保持简洁，把来源编号与正文事实一一对应。\n"
    )
    if sources:
        context = "\n".join(
            f"[{i + 1}] {s.title} {s.url}\n{s.snippet}"
            for i, s in enumerate(sources)
        )
        prompt += f"\n【联网检索资料】\n{context}\n"
    else:
        prompt += "\n【联网检索资料】无。\n"

    if notice:
        prompt += (
            f"\n【检索状态提示】{status}：{notice}\n"
            "请先在回答开头明确向用户披露上述不确定性，"
            "随后仅提供不编造具体事实的一般性说明，并建议用户自行核验。\n"
        )
    return prompt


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
        search_status: Optional[str] = None
        search_notice = ""
        if request.web_search:
            yield {"type": "search_started"}
            try:
                result = await self._resolve_search_provider().search(user_message.content)
                sources = result.sources
                search_status, search_notice = assess_evidence(result)
                yield {
                    "type": "search_result",
                    "sources": [
                        {"title": s.title, "url": s.url, "snippet": s.snippet}
                        for s in sources
                    ],
                    "status": search_status,
                    "notice": search_notice,
                }
            except SearchError as exc:
                # 未配置属于运行前置条件缺失，明确失败；
                # 上游超时/异常则降级为带不确定性披露的回答，不静默编造。
                if exc.code in ("SEARCH_NOT_CONFIGURED", "SEARCH_PROVIDER_UNKNOWN"):
                    yield _error(exc.code, exc.message)
                    await self._finalize(db, assistant_message, "failed", exc.code)
                    return
                search_status = "failed"
                search_notice = failed_notice(exc.message)
                yield {
                    "type": "search_failed",
                    "code": exc.code,
                    "message": exc.message,
                    "notice": search_notice,
                }

        messages = [{"role": "user", "content": user_message.content}]
        if request.web_search:
            messages.insert(
                0,
                {
                    "role": "system",
                    "content": build_grounding_prompt(
                        user_message.content,
                        sources,
                        status=search_status or "ok",
                        notice=search_notice,
                    ),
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
        assistant_message.search_status = search_status
        assistant_message.search_notice = search_notice or None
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
