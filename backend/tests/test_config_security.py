"""生产安全配置边界测试：HTTPS 起源强制 Secure Cookie。"""

import pytest
from pydantic import ValidationError

from app.core.config import Settings

STRONG_SECRET = "a-strong-random-production-secret-key-0123456789"


def _settings(monkeypatch, **overrides):
    values = {
        "ENVIRONMENT": "production",
        "SECRET_KEY": STRONG_SECRET,
        "FRONTEND_ORIGINS": "https://chat.example.com",
        "COOKIE_SECURE": "true",
    }
    values.update(overrides)
    for key, value in values.items():
        monkeypatch.setenv(key, value)
    return Settings(_env_file=None)


def test_https_origin_requires_secure_cookie(monkeypatch):
    with pytest.raises(ValidationError, match="COOKIE_SECURE=true"):
        _settings(monkeypatch, COOKIE_SECURE="false")


def test_https_origin_accepts_secure_cookie(monkeypatch):
    settings = _settings(monkeypatch, COOKIE_SECURE="true")
    assert settings.cookie_secure is True
    assert settings.origins == ["https://chat.example.com"]


def test_multiple_origins_with_one_https_requires_secure_cookie(monkeypatch):
    with pytest.raises(ValidationError, match="COOKIE_SECURE=true"):
        _settings(
            monkeypatch,
            FRONTEND_ORIGINS="http://localhost:5173,https://chat.example.com",
            COOKIE_SECURE="false",
        )


def test_http_only_origin_allows_insecure_cookie(monkeypatch):
    settings = _settings(
        monkeypatch, FRONTEND_ORIGINS="http://localhost", COOKIE_SECURE="false"
    )
    assert settings.cookie_secure is False


def test_development_origin_allows_insecure_cookie(monkeypatch):
    settings = _settings(
        monkeypatch,
        ENVIRONMENT="development",
        SECRET_KEY="dev-secret",
        FRONTEND_ORIGINS="https://localhost:5173",
        COOKIE_SECURE="false",
    )
    assert settings.cookie_secure is False
