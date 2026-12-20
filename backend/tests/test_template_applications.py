"""PostgreSQL integration tests for template ownership and replacement."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from datetime import date

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, select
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


def test_template_replacement_never_cascades_to_unrelated_allocation_rule(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account = client.post("/api/accounts", json=VALID_ACCOUNT)
        assert account.status_code == 201
        account_id = account.json()["id"]
        payload = {
            "template_type": "home_cost",
            "application_id": "house-ownership-test",
            "name": "House",
            "backing_account_id": account_id,
            "fixed_monthly_savings_cents": 120000,
            "payday_date": "2027-01-25",
            "expense_items": [
                {
                    "description": "Notary",
                    "amount_cents": 250000,
                    "date": "2027-04-15",
                }
            ],
        }
        first = client.post("/api/templates/apply", json=payload)
        assert first.status_code == 200

        async def add_unrelated_rule() -> None:
            assert TEST_DATABASE_URL is not None
            engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
            sessionmaker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)
            async with sessionmaker() as session:
                pot = (await session.scalars(select(VirtualAccount))).first()
                expense = (
                    await session.scalars(
                        select(ForecastItem).where(
                            ForecastItem.template_application_id == "house-ownership-test"
                        )
                    )
                ).first()
                assert pot is not None
                assert expense is not None
                session.add(
                    AllocationRule(
                        scenario_id=1,
                        virtual_account_id=pot.id,
                        source_item_id=expense.id,
                        mode="fixed",
                        value=1,
                        start_date=date(2027, 1, 25),
                    )
                )
                await session.commit()
            await engine.dispose()

        asyncio.run(add_unrelated_rule())

        conflict = client.post(
            "/api/templates/apply",
            json={**payload, "replace_confirmed": True},
        )
        assert conflict.status_code == 409
        assert conflict.json()["detail"]["code"] == "replacement_ownership_conflict"


def test_template_replacement_preserves_shared_pot(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account = client.post("/api/accounts", json=VALID_ACCOUNT)
        assert account.status_code == 201
        account_id = account.json()["id"]

        shared_payload = {
            "template_type": "holiday_trip",
            "application_id": "holiday-shared-test",
            "name": "Shared holiday",
            "backing_account_id": account_id,
            "target_cents": 10000,
            "final_deadline": "2027-06-30",
            "cadence": "monthly",
            "interval": 1,
            "number_of_milestones": 2,
        }
        first = client.post("/api/templates/apply", json=shared_payload)
        assert first.status_code == 200
        pot_id = first.json()["virtual_account_id"]

        second_payload = {
            **shared_payload,
            "application_id": "holiday-second-template",
            "name": "Second holiday",
            "virtual_account_id": pot_id,
        }
        second = client.post("/api/templates/apply", json=second_payload)
        assert second.status_code == 200

        replacement = client.post(
            "/api/templates/apply",
            json={
                **shared_payload,
                "replace_confirmed": True,
                "virtual_account_id": None,
            },
        )
        assert replacement.status_code == 200

        assert client.get(f"/api/virtual-accounts/{pot_id}").status_code == 200
