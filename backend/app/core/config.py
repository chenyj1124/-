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

    # 模型与搜索配置（真实上游 ID / 密钥来自环境变量）
    deepseek_api_key: str = ""
    deepseek_base_url: str = "https://api.deepseek.com"
    model_flash_upstream: str = ""
    model_v4_pro_upstream: str = ""
    model_deepseek_chat_upstream: str = "deepseek-chat"
    model_deepseek_reasoner_upstream: str = "deepseek-reasoner"
    search_provider: str = ""  # 空表示未配置；可选值如 "tavily" / "mock"
    search_api_key: str = ""
    search_base_url: str = ""
    search_timeout_seconds: float = 10.0
    model_timeout_seconds: float = 60.0
    model_max_tokens: int = 4096

    @model_validator(mode="after")
    def require_production_secret(self):
        insecure = {"", "development-only-change-me"}
        if self.environment != "development" and self.secret_key in insecure:
            raise ValueError("SECRET_KEY must be configured outside development")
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
