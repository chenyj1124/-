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
