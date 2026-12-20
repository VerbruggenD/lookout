"""Allocation rule API integration tests against PostgreSQL."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool
from test_accounts import VALID_ACCOUNT, _create_member, _login_admin

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, AllocationRule, ForecastItem, User, VirtualAccount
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
            await session.execute(delete(AllocationRule))
            await session.execute(delete(ForecastItem))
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


def _fixtures(client: TestClient) -> tuple[int, int]:
    account = client.post("/api/accounts", json=VALID_ACCOUNT)
    assert account.status_code == 201
    virtual = client.post(
        "/api/virtual-accounts",
        json={"backing_account_id": account.json()["id"], "name": "Holiday", "kind": "savings"},
    )
    assert virtual.status_code == 201
    forecast = client.post(
        "/api/forecast-items",
        json={
            "account_id": account.json()["id"],
            "name": "Bonus",
            "amount_cents": 100000,
            "date": "2026-12-01",
            "kind": "income",
        },
    )
    assert forecast.status_code == 201
    return virtual.json()["id"], forecast.json()["id"]


def _payload(virtual_id: int, source_id: int, **changes: object) -> dict[str, object]:
    return {
        "scenario_id": 1,
        "virtual_account_id": virtual_id,
        "source_item_id": source_id,
        "mode": "fixed",
        "value": 2500,
        "start_date": "2026-12-01",
        **changes,
    }


def test_allocation_rules_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/allocation-rules").status_code == 401
        assert client.get("/api/allocation-rules/1").status_code == 401
        assert client.post("/api/allocation-rules", json={}).status_code == 401


def test_authenticated_create_list_read(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        virtual_id, source_id = _fixtures(client)
        created = client.post("/api/allocation-rules", json=_payload(virtual_id, source_id))
        assert created.status_code == 201
        row = created.json()
        assert client.get("/api/allocation-rules").json() == [row]
        assert client.get(f"/api/allocation-rules/{row['id']}").json() == row
        updated = client.put(
            f"/api/allocation-rules/{row['id']}",
            json=_payload(virtual_id, source_id, mode="percent", value=5000),
        )
        assert updated.status_code == 200
        assert updated.json()["mode"] == "percent"
        assert updated.json()["value"] == 5000
        assert (
            client.put(
                f"/api/allocation-rules/{row['id']}", json=_payload(999999, source_id)
            ).status_code
            == 422
        )
        assert (
            client.put(
                f"/api/allocation-rules/{row['id']}", json=_payload(virtual_id, 999999)
            ).status_code
            == 422
        )
        assert (
            client.put(
                "/api/allocation-rules/999999", json=_payload(virtual_id, source_id)
            ).status_code
            == 404
        )
        assert client.delete(f"/api/allocation-rules/{row['id']}").status_code == 204
        assert client.delete(f"/api/allocation-rules/{row['id']}").status_code == 404


def test_member_can_read_and_create_shared_allocation_rules(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)
        _create_member(admin_client)
        virtual_id, source_id = _fixtures(admin_client)
        admin_created = admin_client.post(
            "/api/allocation-rules", json=_payload(virtual_id, source_id)
        )
        assert admin_created.status_code == 201
        admin_row = admin_created.json()

    with TestClient(app) as member_client:
        login = member_client.post(
            "/api/auth/cookie/login",
            data={"username": "member@example.com", "password": "member-password-123"},
        )
        assert login.status_code == 204
        assert member_client.get("/api/allocation-rules").json() == [admin_row]
        assert member_client.get(f"/api/allocation-rules/{admin_row['id']}").json() == admin_row
        member_created = member_client.post(
            "/api/allocation-rules", json=_payload(virtual_id, source_id, value=5000)
        )
        assert member_created.status_code == 201
        assert [row["id"] for row in member_client.get("/api/allocation-rules").json()] == [
            admin_row["id"],
            member_created.json()["id"],
        ]


def test_allocation_rule_validation_and_missing_references(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        virtual_id, source_id = _fixtures(client)
        for changes in (
            {"mode": "fixed", "value": 0},
            {"mode": "fixed", "value": -1},
            {"mode": "percent", "value": 10001},
            {"start_date": "2026-12-02", "end_date": "2026-12-01"},
        ):
            assert (
                client.post(
                    "/api/allocation-rules", json=_payload(virtual_id, source_id, **changes)
                ).status_code
                == 422
            )
        assert (
            client.post("/api/allocation-rules", json=_payload(999999, source_id)).status_code
            == 422
        )
        assert (
            client.post("/api/allocation-rules", json=_payload(virtual_id, 999999)).status_code
            == 422
        )
