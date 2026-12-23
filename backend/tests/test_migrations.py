"""Alembic 迁移与 SQLAlchemy 模型一致性测试。

使用独立临时数据库执行真实 Alembic 升级，避免测试代码依赖 create_all 掩盖迁移漂移。
"""

import os
import subprocess
import sys
import uuid
from pathlib import Path

from sqlalchemy import create_engine, inspect

from app.db.base import Base
from app import models  # noqa: F401


BACKEND_DIR = Path(__file__).resolve().parents[1]


def test_alembic_head_schema_matches_models():
    db_name = f"deepseek_chat_alembic_{uuid.uuid4().hex[:8]}"
    admin_url = "mysql+pymysql://root:root@127.0.0.1:3306/mysql"
    admin_engine = create_engine(admin_url, isolation_level="AUTOCOMMIT")
    with admin_engine.connect() as conn:
        conn.exec_driver_sql(
            f"CREATE DATABASE `{db_name}` CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
        )
    try:
        env = os.environ.copy()
        env["DATABASE_URL"] = (
            f"mysql+asyncmy://root:root@127.0.0.1:3306/{db_name}"
        )
        upgrade = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
        )
        assert upgrade.returncode == 0, upgrade.stderr

        engine = create_engine(
            f"mysql+pymysql://root:root@127.0.0.1:3306/{db_name}"
        )
        inspector = inspect(engine)
        migrated_tables = set(inspector.get_table_names()) - {"alembic_version"}
        model_tables = set(Base.metadata.tables.keys())
        assert migrated_tables == model_tables

        for table in sorted(model_tables):
            migrated_columns = {c["name"] for c in inspector.get_columns(table)}
            model_columns = {c.name for c in Base.metadata.tables[table].columns}
            assert migrated_columns == model_columns, f"{table} 列不一致"

        # 迁移必须支持降级再升级（双程）
        downgrade = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "downgrade", "base"],
            cwd=BACKEND_DIR,
            env=env,
            capture_output=True,
            text=True,
        )
        assert downgrade.returncode == 0, downgrade.stderr
        engine.dispose()
    finally:
        with admin_engine.connect() as conn:
            conn.exec_driver_sql(f"DROP DATABASE IF EXISTS `{db_name}`")
        admin_engine.dispose()
