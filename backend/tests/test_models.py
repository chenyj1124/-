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


async def test_models_returns_four_logical_models_and_availability():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        resp = await client.get("/api/models")

    assert resp.status_code == 200
    models = resp.json()
    ids = {m["id"] for m in models}
    assert {"flash", "v4-pro", "deepseek-chat", "deepseek-reasoner"} <= ids
    # 每个模型都有能力与可用性字段
    for m in models:
        assert "display_name" in m
        assert "supports_reasoning" in m
        assert "available" in m
    reasoning_by_id = {m["id"]: m["supports_reasoning"] for m in models}
    assert reasoning_by_id["flash"] is True
    assert reasoning_by_id["v4-pro"] is True
    assert reasoning_by_id["deepseek-reasoner"] is True
    assert reasoning_by_id["deepseek-chat"] is False


async def test_flash_accepts_deep_thinking():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "flash_reason", "flash_reason@example.com")
        created = await client.post("/api/conversations", json={}, headers=_auth(token))
        conv_id = created.json()["id"]
        resp = await client.post(
            f"/api/conversations/{conv_id}/messages/stream",
            json={
                "content": "你好",
                "model_id": "flash",
                "deep_thinking": True,
                "web_search": False,
            },
            headers=_auth(token),
        )
        body = "".join([chunk async for chunk in resp.aiter_text()])

    # Flash 支持深度思考，能力校验不应返回 422；测试环境无密钥时止于 MODEL_NOT_CONFIGURED
    assert resp.status_code == 200
    assert "REASONING_NOT_SUPPORTED" not in body
    assert '"code": "MODEL_NOT_CONFIGURED"' in body


async def test_reasoning_rejected_for_unsupported_model():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "reason_user", "reason_user@example.com")
        created = await client.post("/api/conversations", json={}, headers=_auth(token))
        conv_id = created.json()["id"]
        resp = await client.post(
            f"/api/conversations/{conv_id}/messages/stream",
            json={
                "content": "你好",
                "model_id": "deepseek-chat",
                "deep_thinking": True,
                "web_search": False,
            },
            headers=_auth(token),
        )

    # deepseek-chat 不支持推理，deep_thinking=true 时应被拒绝
    assert resp.status_code == 422
    assert resp.json()["detail"]["code"] == "REASONING_NOT_SUPPORTED"


async def test_conversation_model_change_does_not_rewrite_history():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        token = await _register_and_login(client, "model_user", "model_user@example.com")
        created = await client.post("/api/conversations", json={}, headers=_auth(token))
        conv = created.json()
        conv_id = conv["id"]
        assert conv["model_id"] == "flash"

        # 修改会话模型
        patched = await client.patch(
            f"/api/conversations/{conv_id}",
            json={"model_id": "v4-pro"},
            headers=_auth(token),
        )
        assert patched.json()["model_id"] == "v4-pro"

        # 历史消息列表为空，但模型切换不应改变既有会话结构
        messages = await client.get(
            f"/api/conversations/{conv_id}/messages", headers=_auth(token)
        )
        assert messages.status_code == 200
        assert messages.json() == []
