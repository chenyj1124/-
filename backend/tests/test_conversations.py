import pytest
from sqlalchemy import inspect
from sqlalchemy.ext.asyncio import create_async_engine

DATABASE_URL = (
    "mysql+asyncmy://root:root@127.0.0.1:3306/deepseek_chat_test"
)


@pytest.mark.asyncio
async def test_initial_schema():
    engine = create_async_engine(DATABASE_URL)

    async with engine.connect() as conn:
        def _reflect(sync_conn):
            return set(inspect(sync_conn).get_table_names())

        tables = await conn.run_sync(_reflect)

    await engine.dispose()

    assert {"users", "conversations", "messages", "refresh_tokens"} <= tables


@pytest.mark.asyncio
async def test_unique_constraints_and_indexes():
    engine = create_async_engine(DATABASE_URL)

    async with engine.connect() as conn:
        def _reflect(sync_conn):
            insp = inspect(sync_conn)
            return {
                "users_uq": [c["name"] for c in insp.get_unique_constraints("users")],
                "conv_indexes": [i["name"] for i in insp.get_indexes("conversations")],
                "msg_indexes": [i["name"] for i in insp.get_indexes("messages")],
            }

        info = await conn.run_sync(_reflect)

    await engine.dispose()

    assert "ix_conversations_user_last" in info["conv_indexes"]
    assert "ix_messages_conversation_created" in info["msg_indexes"]
