"""Shared append-only pot allocation API tests."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_accounts import VALID_ACCOUNT, _login_admin

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, PotAllocation, User, VirtualAccount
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
            await session.execute(delete(PotAllocation))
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


def _account(client: TestClient) -> int:
    response = client.post("/api/accounts", json=VALID_ACCOUNT)
    assert response.status_code == 201
    return response.json()["id"]


def test_pot_allocations_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/pot-allocations").status_code == 401
        assert client.get("/api/pot-allocations/1").status_code == 401
        assert client.post("/api/pot-allocations", json={}).status_code == 401


def test_shared_allocation_list_read_and_create(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _account(client)
        virtual = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "Holiday", "kind": "savings"},
        ).json()
        balance_url = f"/api/virtual-accounts/{virtual['id']}/balance"
        assert client.get(balance_url).json() == {"balance_cents": 0}
        rows = []
        for day, kind, cents in (("2026-12-02", "allocate", 2500), ("2026-12-01", "release", 700)):
            response = client.post(
                "/api/pot-allocations",
                json={
                    "virtual_account_id": virtual["id"],
                    "date": day,
                    "amount_cents": cents,
                    "kind": kind,
                    "note": "test",
                },
            )
            assert response.status_code == 201
            rows.append(response.json())
        assert client.get("/api/pot-allocations").json() == [rows[1], rows[0]]
        assert client.get(f"/api/pot-allocations/{rows[0]['id']}").json() == rows[0]
        assert client.get(balance_url).json() == {"balance_cents": 1800}


def test_invalid_allocation_payload_and_missing_virtual_account(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        base = {
            "virtual_account_id": 999999,
            "date": "2026-12-01",
            "amount_cents": 1,
            "kind": "allocate",
        }
        for changes in (
            {"amount_cents": 0},
            {"amount_cents": -1},
            {"kind": "transfer"},
            {"date": "not-a-date"},
        ):
            assert client.post("/api/pot-allocations", json={**base, **changes}).status_code == 422
        assert client.post("/api/pot-allocations", json=base).status_code == 422
