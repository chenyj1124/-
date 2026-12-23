"""MySQL 共享登录限流后端与配置边界测试。"""

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError
from sqlalchemy import select

from app.core.config import Settings, get_settings
from app.core.rate_limit import MysqlLoginRateLimiter
from app.db.session import AsyncSessionLocal
from app.main import app
from app.models import LoginFailure

PASSWORD = "correct-horse-battery"


async def _cleanup(key: str):
    limiter = MysqlLoginRateLimiter()
    await limiter.reset(key)


@pytest.mark.asyncio
async def test_mysql_limiter_shared_between_instances():
    key = f"shared-{uuid.uuid4().hex}"
    first = MysqlLoginRateLimiter()
    second = MysqlLoginRateLimiter()
    try:
        for _ in range(3):
            await first.record_failure(key, 300)
        assert await second.retry_after(key, 5, 300) == 0

        for _ in range(2):
            await second.record_failure(key, 300)
        assert await first.retry_after(key, 5, 300) > 0

        # 任一实例成功重置后，其他实例立即放行
        await second.reset(key)
        assert await first.retry_after(key, 5, 300) == 0
    finally:
        await _cleanup(key)


@pytest.mark.asyncio
async def test_mysql_limiter_ignores_expired_attempts():
    key = f"expired-{uuid.uuid4().hex}"
    limiter = MysqlLoginRateLimiter()
    async with AsyncSessionLocal() as db:
        db.add(
            LoginFailure(
                rate_key=key,
                attempted_at=datetime.now(timezone.utc).replace(tzinfo=None)
                - timedelta(seconds=301),
            )
        )
        await db.commit()
    try:
        for _ in range(4):
            await limiter.record_failure(key, 300)
        assert await limiter.retry_after(key, 5, 300) == 0

        await limiter.record_failure(key, 300)
        assert await limiter.retry_after(key, 5, 300) > 0
    finally:
        await _cleanup(key)


@pytest.mark.asyncio
async def test_mysql_limiter_isolated_between_keys():
    key_a = f"iso-a-{uuid.uuid4().hex}"
    key_b = f"iso-b-{uuid.uuid4().hex}"
    limiter = MysqlLoginRateLimiter()
    try:
        for _ in range(5):
            await limiter.record_failure(key_a, 300)
        assert await limiter.retry_after(key_a, 5, 300) > 0
        assert await limiter.retry_after(key_b, 5, 300) == 0
    finally:
        await _cleanup(key_a)
        await _cleanup(key_b)


@pytest.mark.asyncio
async def test_api_login_rate_limit_with_mysql_backend(monkeypatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT_BACKEND", "mysql")
    get_settings.cache_clear()
    email = f"shared-{uuid.uuid4().hex[:8]}@example.com"
    limiter = MysqlLoginRateLimiter()
    try:
        async with AsyncClient(
            transport=ASGITransport(app=app), base_url="http://test"
        ) as client:
            reg = await client.post(
                "/api/auth/register",
                json={
                    "username": email.split("@")[0],
                    "email": email,
                    "password": PASSWORD,
                },
            )
            assert reg.status_code == 201
            for _ in range(5):
                bad = await client.post(
                    "/api/auth/login",
                    json={"email": email, "password": "wrong-password"},
                )
                assert bad.status_code == 401

            async with AsyncSessionLocal() as db:
                stored = (
                    await db.execute(select(LoginFailure).where(LoginFailure.rate_key.like(f"%:{email}")))
                ).scalars().all()
            assert len(stored) == 5

            blocked = await client.post(
                "/api/auth/login",
                json={"email": email, "password": PASSWORD},
            )
            assert blocked.status_code == 429
            assert blocked.json()["detail"]["code"] == "TOO_MANY_ATTEMPTS"
            assert int(blocked.headers["retry-after"]) > 0
    finally:
        get_settings.cache_clear()
        async with AsyncSessionLocal() as db:
            from sqlalchemy import delete

            await db.execute(
                delete(LoginFailure).where(LoginFailure.rate_key.like(f"%:{email}"))
            )
            await db.commit()


def test_invalid_rate_limit_backend_rejected(monkeypatch):
    monkeypatch.setenv("LOGIN_RATE_LIMIT_BACKEND", "redis")
    with pytest.raises(ValidationError, match="LOGIN_RATE_LIMIT_BACKEND"):
        Settings(_env_file=None, ENVIRONMENT="development")
