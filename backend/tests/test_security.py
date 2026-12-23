import pytest
from httpx import ASGITransport, AsyncClient
from pydantic import ValidationError

from app.core.config import Settings
from app.main import app


def test_settings_require_secret_in_non_development():
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key="")


@pytest.mark.parametrize(
    "weak_secret",
    [
        "short-secret",
        "smoke-test-secret-key-for-container-validation-only-2026",
        "replace-with-a-long-random-secret-value-123456",
        "development-only-change-me-change-me-change-me",
    ],
)
def test_settings_reject_weak_or_placeholder_secret_outside_development(weak_secret):
    with pytest.raises(ValidationError):
        Settings(environment="production", secret_key=weak_secret)


def test_settings_accept_strong_secret_outside_development():
    settings = Settings(
        environment="production",
        secret_key="a3f1c9d8e7b6a5f4c3d2e1b0a9f8e7d6c5b4a3f2e1d0c9b8",
    )
    assert settings.environment == "production"


def test_env_example_has_no_weak_compose_defaults():
    from pathlib import Path

    example = (Path(__file__).resolve().parents[2] / ".env.example").read_text(
        encoding="utf-8"
    )
    assert "MYSQL_ROOT_PASSWORD=\n" in example
    assert "MYSQL_PASSWORD=\n" in example
    assert "MYSQL_ROOT_PASSWORD=root" not in example
    assert "MYSQL_PASSWORD=deepseek" not in example


def test_compose_does_not_publish_database_or_backend_ports():
    import yaml
    from pathlib import Path

    compose = yaml.safe_load(
        (Path(__file__).resolve().parents[2] / "docker-compose.yml").read_text(
            encoding="utf-8"
        )
    )
    services = compose["services"]
    assert "ports" not in services["mysql"]
    assert "ports" not in services["backend"]
    assert services["frontend"]["ports"] == ["80:80"]


@pytest.mark.asyncio
async def test_health():
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        response = await client.get("/api/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}
