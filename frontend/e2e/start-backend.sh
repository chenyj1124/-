#!/usr/bin/env bash
# E2E 后端启动脚本：准备数据库、执行迁移、启动 uvicorn。
# 供 Playwright webServer 调用，不参与生产部署。
set -euo pipefail

cd "$(dirname "$0")/../../backend"   # 切到 backend 目录

export ENVIRONMENT="${ENVIRONMENT:-development}"
export SECRET_KEY="${SECRET_KEY:-e2e-secret-key-that-is-long-enough-for-hs256}"
export DATABASE_URL="${DATABASE_URL:-mysql+asyncmy://root:root@127.0.0.1:3306/deepseek_chat_e2e}"

# 指向本地 Mock 上游
export DEEPSEEK_API_KEY="${DEEPSEEK_API_KEY:-mock-key}"
export DEEPSEEK_BASE_URL="${DEEPSEEK_BASE_URL:-http://localhost:9099}"
export MODEL_FLASH_UPSTREAM="mock-flash"
export MODEL_V4_PRO_UPSTREAM="mock-v4-pro"
export MODEL_DEEPSEEK_CHAT_UPSTREAM="mock-chat"
export MODEL_DEEPSEEK_REASONER_UPSTREAM="mock-reasoner"
export SEARCH_PROVIDER="${SEARCH_PROVIDER:-mock}"

# 优先使用 venv 内的解释器，否则用系统 python
PY=".venv/Scripts/python.exe"
if [ ! -x "$PY" ]; then
  PY="python"
fi

# 等待 MySQL 就绪并创建 E2E 数据库（用 PyMySQL 同步驱动）
"$PY" - <<PY
import time, sys
import pymysql
from urllib.parse import urlparse

raw = "${DATABASE_URL}"
url = urlparse(raw.replace("mysql+asyncmy://", "mysql+pymysql://"))
dbname = url.path.lstrip("/") or "deepseek_chat_e2e"
for _ in range(60):
    try:
        conn = pymysql.connect(
            host=url.hostname, port=url.port or 3306,
            user=url.username, password=url.password, charset="utf8mb4",
        )
        with conn.cursor() as cur:
            cur.execute(
                f"CREATE DATABASE IF NOT EXISTS \`{dbname}\` "
                "CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci"
            )
        conn.close()
        break
    except Exception as exc:  # noqa: BLE001
        print(f"waiting for mysql: {exc}", file=sys.stderr)
        time.sleep(1)
else:
    print("mysql not ready", file=sys.stderr)
    sys.exit(1)
PY

# 执行迁移
"$PY" -m alembic -c alembic.ini upgrade head

# 启动后端
exec "$PY" -m uvicorn app.main:app --host 127.0.0.1 --port 8000
