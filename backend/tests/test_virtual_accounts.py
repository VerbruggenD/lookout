"""Virtual-account API integration tests against PostgreSQL."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_accounts import (
    VALID_ACCOUNT,
    _login_admin,
)

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, User, VirtualAccount
from app.rate_limit import limiter

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(TEST_DATABASE_URL is None, reason="PostgreSQL required")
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
        auth_module.get_settings(), "bootstrap_admin_password", SecretStr(ADMIN_PASSWORD)
    )

    async def clear_data() -> None:
        async with sessionmaker() as session:
            await session.execute(delete(VirtualAccount))
            await session.execute(delete(Account))
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(clear_data())
    limiter.reset()
    try:
        yield
    finally:
        asyncio.run(clear_data())
        asyncio.run(engine.dispose())
        app.dependency_overrides.pop(get_session, None)


def _account(client: TestClient, *, active: bool = True) -> int:
    payload = {**VALID_ACCOUNT, "is_active": active}
    response = client.post("/api/accounts", json=payload)
    assert response.status_code == 201
    return response.json()["id"]


def test_virtual_accounts_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/virtual-accounts").status_code == 401
        assert client.get("/api/virtual-accounts/1").status_code == 401
        assert client.post("/api/virtual-accounts", json={}).status_code == 401
        assert client.patch("/api/virtual-accounts/1", json={}).status_code == 401
        assert client.delete("/api/virtual-accounts/1").status_code == 401


def test_virtual_account_crud_and_shared_access(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _account(client)
        created = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "  Holiday  ", "kind": "savings"},
        )
        assert created.status_code == 201
        item = created.json()
        assert item["name"] == "Holiday" and item["is_active"] is True
        assert client.get("/api/virtual-accounts").json() == [item]
        assert client.get(f"/api/virtual-accounts/{item['id']}").json() == item
        updated = client.patch(
            f"/api/virtual-accounts/{item['id']}", json={"kind": "spending", "is_active": False}
        )
        assert updated.status_code == 200
        assert updated.json()["kind"] == "spending" and updated.json()["is_active"] is False
        assert client.delete(f"/api/virtual-accounts/{item['id']}").status_code == 204
        assert client.get(f"/api/virtual-accounts/{item['id']}").status_code == 404
        assert client.delete(f"/api/virtual-accounts/{item['id']}").status_code == 404


def test_backing_account_must_exist_and_be_active(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        inactive_id = _account(client, active=False)
        for account_id in (999999, inactive_id):
            result = client.post(
                "/api/virtual-accounts",
                json={"backing_account_id": account_id, "name": "Pot", "kind": "savings"},
            )
            assert result.status_code == 422
        active_id = _account(client)
        created = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": active_id, "name": "Pot", "kind": "savings"},
        )
        item_id = created.json()["id"]
        assert (
            client.patch(
                f"/api/virtual-accounts/{item_id}", json={"backing_account_id": inactive_id}
            ).status_code
            == 422
        )
        assert (
            client.patch(f"/api/virtual-accounts/{item_id}", json={"name": "  "}).status_code == 422
        )
