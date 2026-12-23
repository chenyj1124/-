# 后端镜像：Python slim + FastAPI ASGI 服务（非 root 运行）。
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1

WORKDIR /app

# 先复制依赖清单与源码，充分利用层缓存
COPY backend/pyproject.toml backend/alembic.ini ./
COPY backend/alembic ./alembic
COPY backend/app ./app
COPY backend/docker-entrypoint.sh /usr/local/bin/docker-entrypoint

RUN pip install --no-cache-dir --upgrade pip && \
    pip install --no-cache-dir . && \
    chmod +x /usr/local/bin/docker-entrypoint && \
    useradd --create-home --uid 1000 appuser && \
    chown -R appuser:appuser /app

# 非 root 用户运行
USER appuser

EXPOSE 8000

ENTRYPOINT ["docker-entrypoint"]
CMD ["python", "-m", "uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
