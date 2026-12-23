"""登录失败限流与密码强度边界测试。"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

PASSWORD = "correct-horse-battery"


async def _register(client: AsyncClient, username: str, email: str, password: str = PASSWORD):
    return await client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": password},
    )


@pytest.mark.asyncio
async def test_register_rejects_short_password_and_accepts_ten_chars():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        too_short = await _register(
            client, "shortpw_user", "shortpw@example.com", "abcd1234"  # 8 chars
        )
        assert too_short.status_code == 422
        ok = await _register(
            client, "tenpw_user", "tenpw@example.com", "abcd123456"
        )
        assert ok.status_code == 201


@pytest.mark.asyncio
async def test_login_rate_limited_after_five_failures(monkeypatch):
    from app.core.rate_limit import login_limiter

    login_limiter._failures.clear()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        reg = await _register(client, "lock_user", "lock@example.com")
        assert reg.status_code == 201
        for _ in range(5):
            bad = await client.post(
                "/api/auth/login",
                json={"email": "lock@example.com", "password": "wrong-password"},
            )
            assert bad.status_code == 401

        blocked = await client.post(
            "/api/auth/login",
            json={"email": "lock@example.com", "password": PASSWORD},
        )
        assert blocked.status_code == 429
        assert blocked.json()["detail"]["code"] == "TOO_MANY_ATTEMPTS"
        assert int(blocked.headers["retry-after"]) > 0

        # 被限流时同样不能创建空白会话
        from app.db.session import AsyncSessionLocal
        from app.models import User, Conversation
        from sqlalchemy import func, select

        async with AsyncSessionLocal() as db:
            user = (
                await db.execute(select(User).where(User.email == "lock@example.com"))
            ).scalar_one()
            count = (
                await db.execute(
                    select(func.count())
                    .select_from(Conversation)
                    .where(Conversation.user_id == user.id)
                )
            ).scalar_one()
        assert count == 0


@pytest.mark.asyncio
async def test_successful_login_resets_failure_counter(monkeypatch):
    from app.core.rate_limit import login_limiter

    login_limiter._failures.clear()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "reset_user", "reset@example.com")
        for _ in range(4):
            bad = await client.post(
                "/api/auth/login",
                json={"email": "reset@example.com", "password": "wrong-password"},
            )
            assert bad.status_code == 401
        ok = await client.post(
            "/api/auth/login",
            json={"email": "reset@example.com", "password": PASSWORD},
        )
        assert ok.status_code == 200

        # 成功登录后计数清零，仍允许继续尝试，不会立刻触发 429
        bad_after = await client.post(
            "/api/auth/login",
            json={"email": "reset@example.com", "password": "wrong-password"},
        )
        assert bad_after.status_code == 401


@pytest.mark.asyncio
async def test_limiter_is_isolated_between_accounts():
    from app.core.rate_limit import login_limiter

    login_limiter._failures.clear()
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "lock_a", "lock_a@example.com")
        await _register(client, "lock_b", "lock_b@example.com")
        for _ in range(5):
            await client.post(
                "/api/auth/login",
                json={"email": "lock_a@example.com", "password": "wrong-password"},
            )
        blocked_a = await client.post(
            "/api/auth/login",
            json={"email": "lock_a@example.com", "password": PASSWORD},
        )
        ok_b = await client.post(
            "/api/auth/login",
            json={"email": "lock_b@example.com", "password": PASSWORD},
        )
    assert blocked_a.status_code == 429
    assert ok_b.status_code == 200
