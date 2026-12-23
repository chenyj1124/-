"""登录失败限流：单进程内存或 MySQL 多实例共享滑动窗口，按来源 IP + 邮箱计数。"""

import time
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select

from app.core.config import get_settings


class LoginRateLimiter:
    """进程内滑动窗口实现（默认，单实例使用）。"""

    def __init__(self):
        self._failures: dict[str, list[float]] = {}

    def retry_after(self, key: str, max_attempts: int, window_seconds: int) -> int:
        """返回需要等待的秒数；0 表示尚未触发限流。"""
        now = time.monotonic()
        attempts = [
            t for t in self._failures.get(key, []) if now - t < window_seconds
        ]
        if attempts:
            self._failures[key] = attempts
        else:
            self._failures.pop(key, None)
        if len(attempts) >= max_attempts:
            return max(1, int(window_seconds - (now - attempts[0])) + 1)
        return 0

    def record_failure(self, key: str, window_seconds: int) -> None:
        now = time.monotonic()
        attempts = [
            t for t in self._failures.get(key, []) if now - t < window_seconds
        ]
        attempts.append(now)
        self._failures[key] = attempts

    def reset(self, key: str) -> None:
        self._failures.pop(key, None)


class AsyncMemoryLoginRateLimiter:
    """将进程内限流器适配为异步接口。"""

    def __init__(self, delegate: LoginRateLimiter):
        self._delegate = delegate

    async def retry_after(self, key: str, max_attempts: int, window_seconds: int) -> int:
        return self._delegate.retry_after(key, max_attempts, window_seconds)

    async def record_failure(self, key: str, window_seconds: int) -> None:
        self._delegate.record_failure(key, window_seconds)

    async def reset(self, key: str) -> None:
        self._delegate.reset(key)


class MysqlLoginRateLimiter:
    """基于 MySQL 的共享滑动窗口，多个后端实例共享同一计数。"""

    async def retry_after(self, key: str, max_attempts: int, window_seconds: int) -> int:
        from app.db.session import AsyncSessionLocal
        from app.models import LoginFailure

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = now - timedelta(seconds=window_seconds)
        async with AsyncSessionLocal() as db:
            rows = (
                await db.execute(
                    select(LoginFailure.attempted_at)
                    .where(
                        LoginFailure.rate_key == key,
                        LoginFailure.attempted_at > cutoff,
                    )
                    .order_by(LoginFailure.attempted_at.asc())
                )
            ).scalars().all()
        if len(rows) >= max_attempts:
            wait = (rows[0] + timedelta(seconds=window_seconds) - now).total_seconds()
            return max(1, int(wait) + 1)
        return 0

    async def record_failure(self, key: str, window_seconds: int) -> None:
        from app.db.session import AsyncSessionLocal
        from app.models import LoginFailure

        now = datetime.now(timezone.utc).replace(tzinfo=None)
        cutoff = now - timedelta(seconds=window_seconds)
        async with AsyncSessionLocal() as db:
            await db.execute(
                delete(LoginFailure).where(
                    LoginFailure.rate_key == key,
                    LoginFailure.attempted_at <= cutoff,
                )
            )
            db.add(LoginFailure(rate_key=key, attempted_at=now))
            await db.commit()

    async def reset(self, key: str) -> None:
        from app.db.session import AsyncSessionLocal
        from app.models import LoginFailure

        async with AsyncSessionLocal() as db:
            await db.execute(delete(LoginFailure).where(LoginFailure.rate_key == key))
            await db.commit()


login_limiter = LoginRateLimiter()


def get_login_limiter() -> AsyncMemoryLoginRateLimiter | MysqlLoginRateLimiter:
    if get_settings().login_rate_limit_backend == "mysql":
        return MysqlLoginRateLimiter()
    return AsyncMemoryLoginRateLimiter(login_limiter)
