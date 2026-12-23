from datetime import datetime, timezone

from sqlalchemy.dialects.mysql import DATETIME as MySQLDateTime
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), default=_utcnow, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        MySQLDateTime(fsp=6), default=_utcnow, onupdate=_utcnow, nullable=False
    )
