"""PostgreSQL integration tests for template ownership and replacement."""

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
from app.models import (
    Account,
    AgendaEntry,
    AllocationRule,
    ForecastItem,
    PotAllocation,
    TemplateApplication,
    User,
    VirtualAccount,
)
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
            await session.execute(delete(PotAllocation))
            await session.execute(delete(AgendaEntry))
            await session.execute(delete(ForecastItem))
            await session.execute(delete(TemplateApplication))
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


def test_template_preview_requires_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        response = client.post("/api/templates/preview", json={})
        assert response.status_code == 401


def test_template_apply_requires_exact_replacement_confirmation(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account = client.post("/api/accounts", json=VALID_ACCOUNT)
        assert account.status_code == 201
        account_id = account.json()["id"]
        payload = {
            "template_type": "home_cost",
            "application_id": "house-confirmation-test",
            "name": "House",
            "backing_account_id": account_id,
            "fixed_monthly_savings_cents": 120000,
            "payday_date": "2027-01-25",
            "expense_items": [],
        }
        first = client.post("/api/templates/apply", json=payload)
        assert first.status_code == 200

        second = client.post("/api/templates/apply", json={**payload, "replace_confirmed": 1})
        assert second.status_code == 409
        assert second.json()["detail"]["code"] == "replacement_confirmation_required"

        mismatch_pot = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "Spending pot", "kind": "spending"},
        )
        assert mismatch_pot.status_code == 201
        incompatible = client.post(
            "/api/templates/apply",
            json={
                **payload,
                "replace_confirmed": True,
                "virtual_account_id": mismatch_pot.json()["id"],
            },
        )
        assert incompatible.status_code == 422
