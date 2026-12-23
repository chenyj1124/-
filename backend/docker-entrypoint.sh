#!/usr/bin/env bash
# 容器启动入口：等待 MySQL 就绪后执行 Alembic 迁移，再启动 ASGI 服务。
set -euo pipefail

# 等待 MySQL 就绪（健康检查已保证，这里做二次确认以防竞态）
echo "等待数据库就绪..."
python - <<'PY'
import time
import pymysql
from urllib.parse import urlparse

url = urlparse("${DATABASE_URL}".replace("mysql+asyncmy://", "mysql+pymysql://"))
for _ in range(120):
    try:
        conn = pymysql.connect(
            host=url.hostname,
            port=url.port or 3306,
            user=url.username,
            password=url.password,
            database=url.path.lstrip("/"),
            charset="utf8mb4",
        )
        conn.close()
        print("数据库已就绪")
        break
    except Exception as exc:  # noqa: BLE001
        print(f"等待数据库: {exc}")
        time.sleep(2)
else:
    raise SystemExit("数据库未就绪，退出")
PY

# 执行迁移（Alembic 内部将 asyncmy 切换为 pymysql 同步驱动）
echo "执行数据库迁移..."
python -m alembic -c alembic.ini upgrade head

echo "启动应用..."
exec "$@"
