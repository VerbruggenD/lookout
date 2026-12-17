"""Typed settings. All configuration comes from environment variables."""

from functools import lru_cache
from typing import Literal

from pydantic import SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

_PLACEHOLDER_PREFIX = "change"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore", env_ignore_empty=True)

    environment: Literal["development", "test", "production"] = "development"
    database_url: SecretStr
    secret_key: SecretStr
    cookie_name: str = "lookout-session"
    cookie_secure: bool = True
    session_lifetime_seconds: int = 60 * 60 * 24 * 7
    login_rate_limit: str = "5/minute"
    bootstrap_admin_email: str | None = None
    bootstrap_admin_password: SecretStr | None = None

    @field_validator("secret_key")
    @classmethod
    def _check_secret_key(cls, value: SecretStr) -> SecretStr:
        raw = value.get_secret_value()
        if len(raw) < 32 or raw.lower().startswith(_PLACEHOLDER_PREFIX):
            raise ValueError("SECRET_KEY must be a real value of at least 32 characters")
        return value

    @field_validator("bootstrap_admin_password")
    @classmethod
    def _check_admin_password(cls, value: SecretStr | None) -> SecretStr | None:
        if value is None:
            return value
        raw = value.get_secret_value()
        if len(raw) < 12 or raw.lower().startswith(_PLACEHOLDER_PREFIX):
            raise ValueError("BOOTSTRAP_ADMIN_PASSWORD must be a real value of 12+ characters")
        return value

    @model_validator(mode="after")
    def _check_bootstrap_admin_pair(self) -> "Settings":
        if (self.bootstrap_admin_email is None) != (self.bootstrap_admin_password is None):
            raise ValueError(
                "BOOTSTRAP_ADMIN_EMAIL and BOOTSTRAP_ADMIN_PASSWORD must be set together"
            )
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()  # pyright: ignore[reportCallIssue]
