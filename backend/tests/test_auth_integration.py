"""Opt-in auth integration tests against a real PostgreSQL database.

Run with LOOKOUT_TEST_DATABASE_URL set to an empty/migrated test database, or in CI.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import User
from app.rate_limit import limiter

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="LOOKOUT_TEST_DATABASE_URL is required for PostgreSQL integration tests",
)

ADMIN_EMAIL = "bootstrap-admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"


@pytest.fixture
def clean_database(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    assert TEST_DATABASE_URL is not None
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    sessionmaker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def get_test_session() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    monkeypatch.setattr(auth_module, "AsyncSessionLocal", sessionmaker)
    monkeypatch.setattr(auth_module.get_settings(), "bootstrap_admin_email", ADMIN_EMAIL)
    monkeypatch.setattr(
        auth_module.get_settings(),
        "bootstrap_admin_password",
        SecretStr(ADMIN_PASSWORD),
    )

    async def clear_users() -> None:
        async with sessionmaker() as session:
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(clear_users())
    limiter.reset()
    try:
        yield
    finally:
        asyncio.run(clear_users())
        asyncio.run(engine.dispose())
        app.dependency_overrides.pop(get_session, None)


def test_bootstrap_login_and_user_management(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        # Lifespan created the bootstrap admin from env.
        async def admin_in_db() -> User | None:
            async with auth_module.AsyncSessionLocal() as session:
                users = (await session.scalars(select(User))).all()
                return next((user for user in users if user.email == ADMIN_EMAIL), None)

        admin = asyncio.run(admin_in_db())
        assert admin is not None
        assert admin.is_superuser is True

        login = admin_client.post(
            "/api/auth/cookie/login",
            data={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
        )
        assert login.status_code == 204

        me = admin_client.get("/api/users/me")
        assert me.status_code == 200
        assert me.json()["email"] == ADMIN_EMAIL
        assert me.json()["is_superuser"] is True

        # Admin creates a household member.
        created = admin_client.post(
            "/api/users",
            json={"email": "member@example.com", "password": "member-password-123"},
        )
        assert created.status_code == 201
        member = created.json()
        assert member["is_superuser"] is False

        # Member can log in but cannot use admin routes.
        with TestClient(app) as member_client:
            member_login = member_client.post(
                "/api/auth/cookie/login",
                data={"username": "member@example.com", "password": "member-password-123"},
            )
            assert member_login.status_code == 204
            assert member_client.get("/api/users/me").status_code == 200
            assert member_client.get("/api/users").status_code == 403
            assert (
                member_client.patch(
                    "/api/users/me", json={"password": "new-password-456"}
                ).status_code
                == 200
            )

            # Admin cannot lock themselves out.
            assert (
                admin_client.patch(
                    f"/api/users/{admin.id}", json={"is_superuser": False}
                ).status_code
                == 400
            )
            assert admin_client.delete(f"/api/users/{admin.id}").status_code == 400

            # Deactivating a member revokes access.
            deactivated = admin_client.patch(
                f"/api/users/{member['id']}", json={"is_active": False}
            )
            assert deactivated.status_code == 200
            assert deactivated.json()["is_active"] is False
            assert member_client.get("/api/users/me").status_code == 401

            # Logout clears the session.
            assert admin_client.post("/api/auth/cookie/logout").status_code == 204
            assert admin_client.get("/api/users/me").status_code == 401


def test_login_is_rate_limited(clean_database: None) -> None:
    with TestClient(app) as client:
        statuses = [
            client.post(
                "/api/auth/cookie/login",
                data={"username": "nobody@example.com", "password": "wrong-password"},
            ).status_code
            for _ in range(6)
        ]
    assert statuses[:5] == [400] * 5
    assert statuses[5] == 429
