"""SSE 聊天端点。"""

import asyncio
import json
from typing import AsyncIterator

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models import Conversation, Message, User
from app.schemas.chat import ChatRequest
from app.services.chat_service import ChatService, persist_message_snapshot
from app.services.model_client import build_model_client
from app.services.search.configured import get_search_provider

router = APIRouter(prefix="/api/conversations", tags=["chat"])

HEARTBEAT_INTERVAL = 15.0


def get_chat_service() -> ChatService:
    """默认构造真实 ChatService；测试可 monkeypatch 注入 fake 依赖。"""
    return ChatService(
        model_client=build_model_client(),
        search_provider=get_search_provider(),
    )


@router.post("/{conversation_id}/messages/stream")
async def stream_message(
    conversation_id: str,
    body: ChatRequest,
    request: Request,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    conversation = await _get_owned_conversation(db, user.id, conversation_id)

    # 能力预校验（同步返回 422，而不是在流内才失败）
    from app.services.model_registry import get_logical_model

    model = get_logical_model(body.model_id)
    if model is None:
        raise HTTPException(status_code=422, detail={"code": "MODEL_NOT_FOUND", "message": "未知模型"})
    if body.deep_thinking and not model.supports_reasoning:
        raise HTTPException(
            status_code=422,
            detail={"code": "REASONING_NOT_SUPPORTED", "message": "该模型不支持深度思考"},
        )

    from datetime import timedelta

    from app.models import _utcnow

    now = _utcnow()
    # 更新会话模型与最近活动时间（决定会话列表排序）
    conversation.model_id = body.model_id
    conversation.last_message_at = now
    user_message = Message(
        conversation_id=conversation.id,
        role="user",
        content=body.content,
        status="completed",
        created_at=now,
    )
    assistant_message = Message(
        conversation_id=conversation.id,
        role="assistant",
        content="",
        model_id=body.model_id,
        status="streaming",
        # 保证助手消息时间戳严格晚于用户消息，避免同微秒导致排序不稳定
        created_at=now + timedelta(microseconds=1),
    )
    db.add(user_message)
    db.add(assistant_message)
    await db.commit()
    await db.refresh(user_message)
    await db.refresh(assistant_message)

    service = get_chat_service()

    async def _save_stopped() -> None:
        await asyncio.shield(
            persist_message_snapshot(
                assistant_message.id,
                content=assistant_message.content,
                reasoning_content=assistant_message.reasoning_content,
                sources=assistant_message.sources,
                search_status=assistant_message.search_status,
                search_notice=assistant_message.search_notice,
                status="stopped",
            )
        )

    async def event_stream() -> AsyncIterator[str]:
        service_stream = service.stream_chat(
            db, conversation, user_message, assistant_message, body
        )
        terminal_seen = False
        try:
            async for event in service_stream:
                if event.get("type") in ("done", "error"):
                    terminal_seen = True
                yield _sse(event)
        except (asyncio.CancelledError, GeneratorExit):
            # 客户端停止/断连：先关闭上游流，再用独立会话保存已生成内容并标记 stopped
            try:
                await service_stream.aclose()
            except Exception:  # noqa: BLE001
                pass
            if not terminal_seen:
                await _save_stopped()
            raise
        except Exception as exc:  # noqa: BLE001
            await db.rollback()
            assistant_message.status = "failed"
            assistant_message.error_code = "INTERNAL_ERROR"
            try:
                await db.commit()
            except Exception:  # noqa: BLE001
                await _save_stopped()
            yield _sse(
                {"type": "error", "code": "INTERNAL_ERROR", "message": "服务内部错误", "retryable": True}
            )
        finally:
            try:
                await service_stream.aclose()
            except Exception:  # noqa: BLE001
                pass

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
            "Connection": "keep-alive",
        },
    )


def _sse(event: dict) -> str:
    return f"data: {json.dumps(event, ensure_ascii=False)}\n\n"


async def _get_owned_conversation(
    db: AsyncSession, user_id: int, conversation_id: str
) -> Conversation:
    result = await db.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail={"code": "CONVERSATION_NOT_FOUND", "message": "会话不存在或无权访问"},
        )
    return conversation
