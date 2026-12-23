import uuid
from datetime import datetime, timezone
from typing import Optional

from sqlalchemy import (
    JSON,
    BigInteger,
    ForeignKey,
    Index,
    String,
    Text,
)
from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, TimestampMixin


def _uuid() -> str:
    return str(uuid.uuid4())


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class User(Base, TimestampMixin):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    username: Mapped[str] = mapped_column(String(50), unique=True, nullable=False)
    email: Mapped[str] = mapped_column(String(255), unique=True, nullable=False)
    password_hash: Mapped[str] = mapped_column(String(255), nullable=False)

    conversations: Mapped[list["Conversation"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class Conversation(Base, TimestampMixin):
    __tablename__ = "conversations"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    title: Mapped[str] = mapped_column(String(50), nullable=False, default="新会话")
    model_id: Mapped[str] = mapped_column(String(50), nullable=False, default="flash")
    last_message_at: Mapped[Optional[datetime]] = mapped_column(
        MySQLDateTime(fsp=6), nullable=True
    )

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(
        back_populates="conversation", cascade="all, delete-orphan"
    )

    __table_args__ = (Index("ix_conversations_user_last", "user_id", "last_message_at"),)


class Message(Base):
    __tablename__ = "messages"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    conversation_id: Mapped[str] = mapped_column(
        String(36),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    content: Mapped[str] = mapped_column(Text, nullable=False, default="")
    reasoning_content: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="completed")
    sources: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    search_status: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    search_notice: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    error_code: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), default=_utcnow, nullable=False
    )

    conversation: Mapped["Conversation"] = relationship(back_populates="messages")

    __table_args__ = (
        Index("ix_messages_conversation_created", "conversation_id", "created_at"),
    )


class RefreshToken(Base):
    __tablename__ = "refresh_tokens"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # 与本次登录一同创建的空白会话；刷新令牌轮换时沿用，保证同一次登录不重复建会话。
    conversation_id: Mapped[Optional[str]] = mapped_column(
        String(36),
        ForeignKey(
            "conversations.id",
            ondelete="SET NULL",
            name="fk_refresh_tokens_conversation",
        ),
        nullable=True,
    )
    expires_at: Mapped[datetime] = mapped_column(MySQLDateTime(fsp=6), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), default=_utcnow, nullable=False
    )
    revoked_at: Mapped[Optional[datetime]] = mapped_column(
        MySQLDateTime(fsp=6), nullable=True
    )

    __table_args__ = (Index("ix_refresh_tokens_user_expires", "user_id", "expires_at"),)


class LoginFailure(Base):
    """多实例共享的登录失败计数记录（按 IP + 邮箱滑动窗口）。"""

    __tablename__ = "login_failures"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=_uuid)
    rate_key: Mapped[str] = mapped_column(String(191), nullable=False)
    attempted_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), default=_utcnow, nullable=False
    )

    __table_args__ = (Index("ix_login_failures_key_time", "rate_key", "attempted_at"),)
