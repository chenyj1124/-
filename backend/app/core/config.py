from functools import lru_cache

from pydantic import model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env", env_prefix="", extra="ignore"
    )

    app_name: str = "DeepSeek Chat"
    environment: str = "development"
    secret_key: str = "development-only-change-me"
    database_url: str = (
        "mysql+asyncmy://root:root@127.0.0.1:3306/deepseek_chat"
    )
    frontend_origins: str = "http://localhost:5173"
    access_token_expire_minutes: int = 30
    refresh_token_expire_days: int = 7
    cookie_secure: bool = False
    login_max_attempts: int = 5
    login_window_seconds: int = 300
    login_rate_limit_backend: str = "memory"  # memory | mysql

    # 模型与搜索配置（真实上游 ID / 密钥来自环境变量）
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    model_flash_upstream: str = ""
    model_v4_pro_upstream: str = ""
    model_deepseek_chat_upstream: str = "deepseek-flash"
    model_deepseek_reasoner_upstream: str = "deepseek-v4-pro"
    search_provider: str = ""  # 空表示未配置；可选值如 "bing" / "tavily" / "mock"
    search_api_key: str = ""
    search_base_url: str = ""
    search_timeout_seconds: float = 10.0
    model_timeout_seconds: float = 60.0
    model_max_tokens: int = 4096

    @model_validator(mode="after")
    def require_production_secret(self):
        if self.environment == "development":
            return self
        weak_markers = (
            "change-me",
            "replace-with",
            "smoke-test",
            "dev-secret",
            "e2e-secret",
            "development-only",
        )
        lowered = self.secret_key.lower()
        if len(self.secret_key) < 32 or any(m in lowered for m in weak_markers):
            raise ValueError(
                "SECRET_KEY must be a strong random value (>=32 chars, no placeholders) outside development"
            )
        return self

    @model_validator(mode="after")
    def require_secure_cookie_for_https(self):
        if self.environment == "development":
            return self
        if (
            any(origin.startswith("https://") for origin in self.origins)
            and not self.cookie_secure
        ):
            raise ValueError(
                "COOKIE_SECURE=true is required when FRONTEND_ORIGINS contains https://"
            )
        return self

    @model_validator(mode="after")
    def validate_rate_limit_backend(self):
        if self.login_rate_limit_backend not in ("memory", "mysql"):
            raise ValueError(
                "LOGIN_RATE_LIMIT_BACKEND must be 'memory' or 'mysql'"
            )
        return self

    @property
    def origins(self) -> list[str]:
        return [
            origin.strip()
            for origin in self.frontend_origins.split(",")
            if origin.strip()
        ]


@lru_cache
def get_settings() -> Settings:
    return Settings()
