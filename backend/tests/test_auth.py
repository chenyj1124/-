import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


@pytest.mark.asyncio
async def test_register_hashes_password_and_returns_user():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.post(
            "/api/auth/register",
            json={
                "username": "alice",
                "email": "alice@example.com",
                "password": "correct-horse-battery",
            },
        )

    assert response.status_code == 201
    body = response.json()
    assert body["username"] == "alice"
    assert body["email"] == "alice@example.com"
    assert "password" not in body
    assert "password_hash" not in body


@pytest.mark.asyncio
async def test_register_rejects_duplicate_email_case_insensitively():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        first = await client.post(
            "/api/auth/register",
            json={
                "username": "bob",
                "email": "bob@example.com",
                "password": "correct-horse-battery",
            },
        )
        second = await client.post(
            "/api/auth/register",
            json={
                "username": "bob2",
                "email": "BOB@example.com",
                "password": "correct-horse-battery",
            },
        )

    assert first.status_code == 201
    assert second.status_code in (409, 422)
    assert second.json()["detail"]["code"] == "EMAIL_ALREADY_EXISTS"


@pytest.mark.asyncio
async def test_login_rejects_wrong_password():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/auth/register",
            json={
                "username": "carol",
                "email": "carol@example.com",
                "password": "correct-horse-battery",
            },
        )
        response = await client.post(
            "/api/auth/login",
            json={"email": "carol@example.com", "password": "wrong-password"},
        )

    assert response.status_code == 401


@pytest.mark.asyncio
async def test_me_requires_access_token():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        no_token = await client.get("/api/auth/me")
        wrong_type = await client.get(
            "/api/auth/me", headers={"Authorization": "Basic abc"}
        )

    assert no_token.status_code == 401
    assert wrong_type.status_code == 401


@pytest.mark.asyncio
async def test_login_returns_access_token_and_cookie():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/auth/register",
            json={
                "username": "dave",
                "email": "dave@example.com",
                "password": "correct-horse-battery",
            },
        )
        response = await client.post(
            "/api/auth/login",
            json={"email": "dave@example.com", "password": "correct-horse-battery"},
        )

    assert response.status_code == 200
    body = response.json()
    assert body["access_token"]
    assert body["user"]["email"] == "dave@example.com"
    assert "refresh_token" in response.cookies


@pytest.mark.asyncio
async def test_me_with_valid_access_token():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/auth/register",
            json={
                "username": "eve",
                "email": "eve@example.com",
                "password": "correct-horse-battery",
            },
        )
        login = await client.post(
            "/api/auth/login",
            json={"email": "eve@example.com", "password": "correct-horse-battery"},
        )
        token = login.json()["access_token"]
        me = await client.get(
            "/api/auth/me", headers={"Authorization": f"Bearer {token}"}
        )

    assert me.status_code == 200
    assert me.json()["email"] == "eve@example.com"


@pytest.mark.asyncio
async def test_refresh_rotates_and_revokes_previous_token():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/auth/register",
            json={
                "username": "frank",
                "email": "frank@example.com",
                "password": "correct-horse-battery",
            },
        )
        await client.post(
            "/api/auth/login",
            json={"email": "frank@example.com", "password": "correct-horse-battery"},
        )
        old_cookie = client.cookies.get("refresh_token")

        first = await client.post("/api/auth/refresh")
        assert first.status_code == 200

        # Replay the OLD token explicitly: it must be revoked.
        replay = await client.post(
            "/api/auth/refresh", cookies={"refresh_token": old_cookie}
        )

    assert replay.status_code == 401


@pytest.mark.asyncio
async def test_logout_revokes_refresh_token():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await client.post(
            "/api/auth/register",
            json={
                "username": "grace",
                "email": "grace@example.com",
                "password": "correct-horse-battery",
            },
        )
        await client.post(
            "/api/auth/login",
            json={"email": "grace@example.com", "password": "correct-horse-battery"},
        )
        cookie = client.cookies.get("refresh_token")

        logout = await client.post("/api/auth/logout")
        assert logout.status_code == 204

        refresh_after = await client.post(
            "/api/auth/refresh", cookies={"refresh_token": cookie}
        )

    assert refresh_after.status_code == 401
