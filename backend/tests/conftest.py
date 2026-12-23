import asyncio
import os

import pytest
from sqlalchemy import text

os.environ["DATABASE_URL"] = (
    "mysql+asyncmy://root:root@127.0.0.1:3306/deepseek_chat_test"
)
os.environ["ENVIRONMENT"] = "development"
os.environ["SECRET_KEY"] = "test-secret-key-that-is-long-enough-for-hs256-signing"


@pytest.fixture(scope="session", autouse=True)
def _prepare_database():
    from app import models  # noqa: F401
    from app.db.base import Base
    from app.db.session import engine

    async def _run():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_run())
    yield
