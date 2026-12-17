import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings

DB_URL = SecretStr("postgresql+asyncpg://u:p@localhost:5432/db")


def test_placeholder_secret_key_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(database_url=DB_URL, secret_key=SecretStr("change-me"))


def test_short_admin_password_is_rejected() -> None:
    with pytest.raises(ValidationError):
        Settings(
            database_url=DB_URL,
            secret_key=SecretStr("x" * 40),
            bootstrap_admin_password=SecretStr("short"),
        )
