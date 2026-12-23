import pytest
from httpx import ASGITransport, AsyncClient

from app.main import app


async def _register_and_login(client: AsyncClient, username: str, email: str) -> str:
    await client.post(
        "/api/auth/register",
        json={"username": username, "email": email, "password": "correct-horse-battery"},
    )
    login = await client.post(
        "/api/auth/login",
        json={"email": email, "password": "correct-horse-battery"},
    )
    return login.json()["access_token"]


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


@pytest.mark.asyncio
async def test_create_conversation_uses_flash_default():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(
            client, "convo_user", "convo_user@example.com"
        )
        response = await client.post(
            "/api/conversations", json={}, headers=_auth(token)
        )

    assert response.status_code == 201
    body = response.json()
    assert body["model_id"] == "flash"
    assert body["title"] == "新会话"


@pytest.mark.asyncio
async def test_conversation_list_only_contains_current_user():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client_a:
        token_a = await _register_and_login(
            client_a, "list_a", "list_a@example.com"
        )
        await client_a.post("/api/conversations", json={}, headers=_auth(token_a))

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client_b:
        token_b = await _register_and_login(
            client_b, "list_b", "list_b@example.com"
        )
        await client_b.post("/api/conversations", json={}, headers=_auth(token_b))
        await client_b.post("/api/conversations", json={}, headers=_auth(token_b))

        list_b = await client_b.get("/api/conversations", headers=_auth(token_b))

    assert list_b.status_code == 200
    # 登录自动创建 1 个空白会话 + 手动创建 2 个
    assert len(list_b.json()) == 3


@pytest.mark.asyncio
async def test_user_b_cannot_read_patch_delete_user_a_conversation():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client_a:
        token_a = await _register_and_login(client_a, "owner_a", "owner_a@example.com")
        created = await client_a.post(
            "/api/conversations", json={}, headers=_auth(token_a)
        )
        conv_id = created.json()["id"]

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client_b:
        token_b = await _register_and_login(client_b, "intruder_b", "intruder_b@example.com")
        read = await client_b.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token_b)
        )
        patch = await client_b.patch(
            f"/api/conversations/{conv_id}", json={"title": "hacked"}, headers=_auth(token_b)
        )
        delete = await client_b.delete(
            f"/api/conversations/{conv_id}", headers=_auth(token_b)
        )

    assert read.status_code == 404
    assert patch.status_code == 404
    assert delete.status_code == 404


@pytest.mark.asyncio
async def test_rename_trims_and_validates():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "rename_user", "rename_user@example.com")
        created = await client.post(
            "/api/conversations", json={}, headers=_auth(token)
        )
        conv_id = created.json()["id"]

        renamed = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "  我的会话  "},
            headers=_auth(token),
        )

    assert renamed.status_code == 200
    assert renamed.json()["title"] == "我的会话"


@pytest.mark.asyncio
async def test_delete_conversation_cascades_messages():
    from app.db.session import AsyncSessionLocal
    from sqlalchemy import select

    from app.models import Message

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "del_user", "del_user@example.com")
        created = await client.post(
            "/api/conversations", json={}, headers=_auth(token)
        )
        conv_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                Message(
                    conversation_id=conv_id,
                    role="user",
                    content="hello",
                    status="completed",
                )
            )
            await db.commit()

        delete = await client.delete(
            f"/api/conversations/{conv_id}", headers=_auth(token)
        )
        assert delete.status_code == 204

        async with AsyncSessionLocal() as db:
            result = await db.execute(
                select(Message).where(Message.conversation_id == conv_id)
            )
            remaining = result.scalars().all()

    assert remaining == []


@pytest.mark.asyncio
async def test_messages_are_returned_in_chronological_order():
    from datetime import datetime, timedelta

    from app.db.session import AsyncSessionLocal

    from app.models import Message

    base = datetime(2026, 1, 1, 0, 0, 0)

    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "order_user", "order_user@example.com")
        created = await client.post(
            "/api/conversations", json={}, headers=_auth(token)
        )
        conv_id = created.json()["id"]

        async with AsyncSessionLocal() as db:
            db.add(
                Message(
                    conversation_id=conv_id,
                    role="user",
                    content="first",
                    status="completed",
                    created_at=base,
                )
            )
            db.add(
                Message(
                    conversation_id=conv_id,
                    role="assistant",
                    content="second",
                    status="completed",
                    created_at=base + timedelta(seconds=1),
                )
            )
            await db.commit()

        messages = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )

    assert messages.status_code == 200
    contents = [m["content"] for m in messages.json()]
    assert contents == ["first", "second"]


@pytest.mark.asyncio
async def test_rename_rejects_blank_title_and_keeps_original():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "blank_title", "blank_title@example.com")
        created = await client.post(
            "/api/conversations", json={"title": "原标题"}, headers=_auth(token)
        )
        conv_id = created.json()["id"]

        rejected = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"title": "    "},
            headers=_auth(token),
        )
        listed = await client.get("/api/conversations", headers=_auth(token))

    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "INVALID_TITLE"
    current = next(c for c in listed.json() if c["id"] == conv_id)
    assert current["title"] == "原标题"


@pytest.mark.asyncio
async def test_update_rejects_unknown_model_id():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "bad_model", "bad_model@example.com")
        created = await client.post(
            "/api/conversations", json={}, headers=_auth(token)
        )
        conv_id = created.json()["id"]

        rejected = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"model_id": "no-such-model"},
            headers=_auth(token),
        )
        listed = await client.get("/api/conversations", headers=_auth(token))

    assert rejected.status_code == 422
    assert rejected.json()["detail"]["code"] == "MODEL_NOT_FOUND"
    current = next(c for c in listed.json() if c["id"] == conv_id)
    assert current["model_id"] == "flash"
