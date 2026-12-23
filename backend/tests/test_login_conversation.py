"""登录成功后自动创建全新空白会话的契约测试。"""

import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app

PASSWORD = "correct-horse-battery"


def _auth(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


async def _register(client: AsyncClient, username: str, email: str) -> None:
    response = await client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": PASSWORD},
    )
    assert response.status_code == 201


@pytest.mark.asyncio
async def test_login_creates_one_blank_conversation_and_returns_it():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "login_blank", "login_blank@example.com")
        login = await client.post(
            "/api/auth/login",
            json={"email": "login_blank@example.com", "password": PASSWORD},
        )
        assert login.status_code == 200
        conv = login.json()["conversation"]
        assert conv is not None
        assert conv["title"] == "新会话"
        assert conv["model_id"] == "flash"
        token = login.json()["access_token"]

        listed = await client.get("/api/conversations", headers=_auth(token))
        assert listed.status_code == 200
        assert [c["id"] for c in listed.json()] == [conv["id"]]

        messages = await client.get(
            f"/api/conversations/{conv['id']}/messages", headers=_auth(token)
        )
        assert messages.status_code == 200
        assert messages.json() == []


@pytest.mark.asyncio
async def test_failed_login_creates_no_conversation():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "login_fail", "login_fail@example.com")
        bad = await client.post(
            "/api/auth/login",
            json={"email": "login_fail@example.com", "password": "wrong-password"},
        )
        assert bad.status_code == 401
        assert "conversation" not in bad.json()

        good = await client.post(
            "/api/auth/login",
            json={"email": "login_fail@example.com", "password": PASSWORD},
        )
        assert good.status_code == 200
        listed = await client.get(
            "/api/conversations", headers=_auth(good.json()["access_token"])
        )
        assert len(listed.json()) == 1


@pytest.mark.asyncio
async def test_each_login_creates_distinct_conversation_and_keeps_history():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "login_again", "login_again@example.com")
        first = await client.post(
            "/api/auth/login",
            json={"email": "login_again@example.com", "password": PASSWORD},
        )
        first_conv_id = first.json()["conversation"]["id"]
        first_token = first.json()["access_token"]

        # 在第一次登录的会话中写入历史对话（通过重命名标记旧会话）
        renamed = await client.patch(
            f"/api/conversations/{first_conv_id}",
            json={"title": "上一次的历史会话"},
            headers=_auth(first_token),
        )
        assert renamed.status_code == 200

        second = await client.post(
            "/api/auth/login",
            json={"email": "login_again@example.com", "password": PASSWORD},
        )
        second_conv = second.json()["conversation"]
        second_token = second.json()["access_token"]
        assert second_conv["id"] != first_conv_id
        assert second_conv["title"] == "新会话"

        listed = await client.get("/api/conversations", headers=_auth(second_token))
        assert listed.status_code == 200
        ids = {c["id"] for c in listed.json()}
        assert ids == {first_conv_id, second_conv["id"]}
        old = next(c for c in listed.json() if c["id"] == first_conv_id)
        assert old["title"] == "上一次的历史会话"


@pytest.mark.asyncio
async def test_refresh_reuses_login_conversation_without_creating_another():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "refresh_conv", "refresh_conv@example.com")
        login = await client.post(
            "/api/auth/login",
            json={"email": "refresh_conv@example.com", "password": PASSWORD},
        )
        conv_id = login.json()["conversation"]["id"]
        token = login.json()["access_token"]

        first_refresh = await client.post("/api/auth/refresh")
        assert first_refresh.status_code == 200
        assert first_refresh.json()["conversation"]["id"] == conv_id

        second_refresh = await client.post("/api/auth/refresh")
        assert second_refresh.status_code == 200
        assert second_refresh.json()["conversation"]["id"] == conv_id

        listed = await client.get("/api/conversations", headers=_auth(token))
        assert len(listed.json()) == 1


@pytest.mark.asyncio
async def test_refresh_after_login_conversation_deleted_returns_no_conversation():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        await _register(client, "refresh_deleted", "refresh_deleted@example.com")
        login = await client.post(
            "/api/auth/login",
            json={"email": "refresh_deleted@example.com", "password": PASSWORD},
        )
        conv_id = login.json()["conversation"]["id"]
        deleted = await client.delete(
            f"/api/conversations/{conv_id}",
            headers=_auth(login.json()["access_token"]),
        )
        assert deleted.status_code == 204

        refreshed = await client.post("/api/auth/refresh")
        assert refreshed.status_code == 200
        assert refreshed.json()["conversation"] is None
