from typing import Any

from fastapi.testclient import TestClient
from pydantic import SecretStr, ValidationError

from app.auth import current_user
from app.config import Settings
from app.main import app
from app.models import User
from app.schemas import UserRead

DB_URL = SecretStr("postgresql+asyncpg://u:p@localhost:5432/db")


def test_bootstrap_admin_pair_must_be_provided_together() -> None:
    try:
        Settings(
            database_url=DB_URL,
            secret_key=SecretStr("x" * 40),
            bootstrap_admin_email="admin@example.com",
        )
    except ValidationError:
        pass
    else:
        raise AssertionError("expected ValidationError when only the email is set")


def test_users_me_requires_authentication() -> None:
    app.dependency_overrides.clear()
    with TestClient(app) as client:
        response = client.get("/api/users/me")
    assert response.status_code == 401


def test_auth_routes_match_the_contract() -> None:
    openapi = app.openapi()["paths"]
    assert "post" in openapi["/api/auth/cookie/login"]
    assert "post" in openapi["/api/auth/cookie/logout"]
    assert {"get", "patch"} <= set(openapi["/api/users/me"])
    assert {"get", "post"} <= set(openapi["/api/users"])
    assert {"get", "patch", "delete"} <= set(openapi["/api/users/{user_id}"])


def test_admin_routes_require_superuser() -> None:
    app.dependency_overrides[current_user] = lambda: User(
        id=1, email="user@example.com", hashed_password="x", is_superuser=False
    )
    try:
        with TestClient(app) as client:
            assert client.get("/api/users").status_code == 403
    finally:
        app.dependency_overrides.clear()


def test_users_me_returns_current_user() -> None:
    user = User(
        id=7,
        email="user@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=False,
        is_verified=False,
    )
    app.dependency_overrides[current_user] = lambda: user
    try:
        with TestClient(app) as client:
            response = client.get("/api/users/me")
        assert response.status_code == 200
        assert response.json() == UserRead.model_validate(user).model_dump(mode="json")
    finally:
        app.dependency_overrides.clear()


def test_admin_cannot_demote_or_delete_self() -> None:
    from app.deps import require_admin
    from app.routers import users as users_router

    admin = User(
        id=1,
        email="admin@example.com",
        hashed_password="x",
        is_active=True,
        is_superuser=True,
        is_verified=True,
    )

    class FakeManager:
        async def get(self, user_id: int) -> User:
            return admin

        async def update(self, *_: Any, **__: Any) -> User:
            raise AssertionError("update should not be called")

        async def delete(self, *_: Any, **__: Any) -> None:
            raise AssertionError("delete should not be called")

    async def fake_manager() -> Any:
        yield FakeManager()

    app.dependency_overrides[require_admin] = lambda: admin
    app.dependency_overrides[users_router.get_user_manager] = fake_manager
    try:
        with TestClient(app) as client:
            response = client.patch("/api/users/1", json={"is_superuser": False})
            assert response.status_code == 400
            assert client.delete("/api/users/1").status_code == 400
    finally:
        app.dependency_overrides.clear()


def test_bootstrap_admin_creates_only_when_no_users(monkeypatch: Any) -> None:
    from app import auth as auth_module

    created: list[Any] = []

    class FakeSession:
        def __init__(self, count: int) -> None:
            self.count = count

        async def scalar(self, _: Any) -> int:
            return self.count

        def add(self, obj: Any) -> None:
            created.append(obj)

        async def commit(self) -> None:
            return None

        async def __aenter__(self) -> "FakeSession":
            return self

        async def __aexit__(self, *_: Any) -> None:
            return None

    settings = auth_module.get_settings()
    monkeypatch.setattr(settings, "bootstrap_admin_email", "admin@example.com")
    monkeypatch.setattr(settings, "bootstrap_admin_password", SecretStr("a-long-password"))
    monkeypatch.setattr(auth_module, "AsyncSessionLocal", lambda: FakeSession(0))

    import asyncio

    asyncio.run(auth_module.ensure_bootstrap_admin())
    assert len(created) == 1
    assert created[0].email == "admin@example.com"
    assert created[0].is_superuser is True

    created.clear()
    monkeypatch.setattr(auth_module, "AsyncSessionLocal", lambda: FakeSession(2))
    asyncio.run(auth_module.ensure_bootstrap_admin())
    assert created == []
