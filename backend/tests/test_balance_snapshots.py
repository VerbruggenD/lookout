"""Balance snapshot and current balance integration tests against PostgreSQL."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, BalanceSnapshot, User
from app.rate_limit import limiter

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="LOOKOUT_TEST_DATABASE_URL is required for PostgreSQL integration tests",
)

ADMIN_EMAIL = "bootstrap-admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"
MEMBER_EMAIL = "member@example.com"
MEMBER_PASSWORD = "member-password-123"

CHECKING_IBAN = "BE68 5390 0754 7034"
SAVINGS_IBAN = "BE71 0961 2345 6769"


@pytest.fixture
def clean_database(
    monkeypatch: pytest.MonkeyPatch,
) -> Iterator[async_sessionmaker[AsyncSession]]:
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

    async def clear_data() -> None:
        async with sessionmaker() as session:
            await session.execute(delete(Account))
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(clear_data())
    limiter.reset()
    try:
        yield sessionmaker
    finally:
        asyncio.run(clear_data())
        asyncio.run(engine.dispose())
        app.dependency_overrides.pop(get_session, None)


def _login(client: TestClient, email: str, password: str) -> None:
    response = client.post(
        "/api/auth/cookie/login",
        data={"username": email, "password": password},
    )
    assert response.status_code == 204


def _login_admin(client: TestClient) -> None:
    _login(client, ADMIN_EMAIL, ADMIN_PASSWORD)


def _create_member(admin_client: TestClient) -> int:
    response = admin_client.post(
        "/api/users",
        json={"email": MEMBER_EMAIL, "password": MEMBER_PASSWORD},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _create_account(
    client: TestClient,
    name: str = "Main checking",
    type_: str = "checking",
    iban: str = CHECKING_IBAN,
) -> int:
    response = client.post(
        "/api/accounts",
        json={"name": name, "type": type_, "iban": iban},
    )
    assert response.status_code == 201
    return response.json()["id"]


def _post_snapshot(
    client: TestClient,
    account_id: int,
    as_of_date: str,
    balance_cents: int,
) -> dict[str, object]:
    response = client.post(
        f"/api/accounts/{account_id}/snapshots",
        json={"as_of_date": as_of_date, "balance_cents": balance_cents},
    )
    assert response.status_code == 201
    return response.json()


def test_balance_endpoints_require_authentication(clean_database: object) -> None:
    with TestClient(app) as client:
        assert client.get("/api/accounts/balances").status_code == 401
        assert client.get("/api/accounts/1/snapshots").status_code == 401
        assert (
            client.post(
                "/api/accounts/1/snapshots",
                json={"as_of_date": "2026-01-01", "balance_cents": 100},
            ).status_code
            == 401
        )
        assert client.get("/api/accounts/1/balance").status_code == 401


def test_members_and_admins_can_record_and_read_snapshots(clean_database: object) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)
        account_id = _create_account(admin_client)
        _create_member(admin_client)

        with TestClient(app) as member_client:
            _login(member_client, MEMBER_EMAIL, MEMBER_PASSWORD)

            created = _post_snapshot(member_client, account_id, "2026-01-15", 123456)
            assert created["account_id"] == account_id
            assert created["as_of_date"] == "2026-01-15"
            assert created["balance_cents"] == 123456
            assert created["source"] == "manual"
            assert created["created_at"] is not None

            listed = member_client.get(f"/api/accounts/{account_id}/snapshots")
            assert listed.status_code == 200
            assert [item["id"] for item in listed.json()] == [created["id"]]

            member_balance = member_client.get(f"/api/accounts/{account_id}/balance")
            assert member_balance.status_code == 200
            assert member_balance.json() == {
                "balance_cents": 123456,
                "as_of_date": "2026-01-15",
                "source": "manual",
            }

            for path in (
                f"/api/accounts/{account_id}/snapshots",
                f"/api/accounts/{account_id}/balance",
            ):
                assert member_client.get(path).status_code == 200

        # Administrators can read the same shared data.
        admin_list = admin_client.get(f"/api/accounts/{account_id}/snapshots")
        assert admin_list.status_code == 200
        assert len(admin_list.json()) == 1
        admin_balance = admin_client.get(f"/api/accounts/{account_id}/balance")
        assert admin_balance.status_code == 200
        assert admin_balance.json()["balance_cents"] == 123456

        # Unknown accounts are a 404, not an empty result.
        unknown_snapshot = {"as_of_date": "2026-01-01", "balance_cents": 100}
        assert (
            admin_client.post("/api/accounts/9999/snapshots", json=unknown_snapshot).status_code
            == 404
        )
        assert admin_client.get("/api/accounts/9999/snapshots").status_code == 404
        assert admin_client.get("/api/accounts/9999/balance").status_code == 404


def test_latest_snapshot_wins_by_date_then_id(clean_database: object) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        empty = client.get(f"/api/accounts/{account_id}/balance")
        assert empty.status_code == 200
        assert empty.json() == {"balance_cents": None, "as_of_date": None, "source": None}

        # Insert out of date order; the newest as_of_date must still win.
        _post_snapshot(client, account_id, "2026-01-10", 1000)
        _post_snapshot(client, account_id, "2026-03-01", -250)
        _post_snapshot(client, account_id, "2026-02-01", 500)

        latest = client.get(f"/api/accounts/{account_id}/balance")
        assert latest.status_code == 200
        assert latest.json() == {
            "balance_cents": -250,
            "as_of_date": "2026-03-01",
            "source": "manual",
        }

        # A same-date snapshot with a higher id is newer.
        tie_breaker = _post_snapshot(client, account_id, "2026-03-01", 777)
        tied = client.get(f"/api/accounts/{account_id}/balance")
        assert tied.status_code == 200
        assert tied.json()["balance_cents"] == 777

        listed = client.get(f"/api/accounts/{account_id}/snapshots")
        assert listed.status_code == 200
        assert [(item["as_of_date"], item["balance_cents"]) for item in listed.json()] == [
            ("2026-03-01", 777),
            ("2026-03-01", -250),
            ("2026-02-01", 500),
            ("2026-01-10", 1000),
        ]
        assert listed.json()[0]["id"] == tie_breaker["id"]


def test_balances_summary_per_account_and_combined(clean_database: object) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client, "Household checking", "checking", CHECKING_IBAN)
        empty_id = _create_account(client, "Empty savings", "savings", SAVINGS_IBAN)
        savings_id = _create_account(client, "House deposit", "savings", "BE96 3700 0000 0001")

        _post_snapshot(client, checking_id, "2026-01-01", 100000)
        _post_snapshot(client, checking_id, "2026-02-01", 120000)
        _post_snapshot(client, savings_id, "2026-01-15", -20000)

        # /balances must be its own route, not captured by /{account_id}.
        response = client.get("/api/accounts/balances")
        assert response.status_code == 200
        summary = response.json()
        assert summary["combined_balance_cents"] == 100000

        by_id = {entry["id"]: entry for entry in summary["accounts"]}
        assert list(by_id) == [checking_id, empty_id, savings_id]

        assert by_id[checking_id]["name"] == "Household checking"
        assert by_id[checking_id]["type"] == "checking"
        assert by_id[checking_id]["is_active"] is True
        assert by_id[checking_id]["balance_cents"] == 120000
        assert by_id[checking_id]["as_of_date"] == "2026-02-01"
        assert by_id[checking_id]["source"] == "manual"

        # No snapshot means nulls, and nothing added to the combined total.
        assert by_id[empty_id]["balance_cents"] is None
        assert by_id[empty_id]["as_of_date"] is None
        assert by_id[empty_id]["source"] is None

        assert by_id[savings_id]["balance_cents"] == -20000
        assert by_id[savings_id]["as_of_date"] == "2026-01-15"


def test_deleting_account_cascades_snapshots(
    clean_database: async_sessionmaker[AsyncSession],
) -> None:
    async def snapshot_count(account_id: int) -> int:
        async with clean_database() as session:
            count = await session.scalar(
                select(func.count())
                .select_from(BalanceSnapshot)
                .where(BalanceSnapshot.account_id == account_id)
            )
        return count or 0

    async def delete_account_directly(account_id: int) -> None:
        async with clean_database() as session:
            await session.execute(delete(Account).where(Account.id == account_id))
            await session.commit()

    with TestClient(app) as client:
        _login_admin(client)

        # Database-level cascade: a raw DELETE bypasses the ORM relationship.
        direct_id = _create_account(client, "Direct delete", "checking", CHECKING_IBAN)
        _post_snapshot(client, direct_id, "2026-01-01", 1000)
        _post_snapshot(client, direct_id, "2026-02-01", 2000)
        assert asyncio.run(snapshot_count(direct_id)) == 2

        asyncio.run(delete_account_directly(direct_id))
        assert asyncio.run(snapshot_count(direct_id)) == 0
        assert client.get(f"/api/accounts/{direct_id}").status_code == 404

        # API delete also leaves no orphan snapshots.
        api_id = _create_account(client, "API delete", "savings", SAVINGS_IBAN)
        _post_snapshot(client, api_id, "2026-01-01", 500)
        assert client.delete(f"/api/accounts/{api_id}").status_code == 204
        assert asyncio.run(snapshot_count(api_id)) == 0


def test_snapshot_validation(clean_database: object) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        invalid_payloads: list[dict[str, object]] = [
            {"as_of_date": "2026-01-01"},
            {"balance_cents": 100},
            {"as_of_date": "not-a-date", "balance_cents": 100},
            {"as_of_date": "1800-01-01", "balance_cents": 100},
            {"as_of_date": "2101-01-01", "balance_cents": 100},
            {"as_of_date": "2026-01-01", "balance_cents": "lots"},
            {"as_of_date": "2026-01-01", "balance_cents": 100, "source": "import"},
            {"as_of_date": "2026-01-01", "balance_cents": 100, "source": "other"},
        ]
        for payload in invalid_payloads:
            response = client.post(f"/api/accounts/{account_id}/snapshots", json=payload)
            assert response.status_code == 422, payload

        assert client.get(f"/api/accounts/{account_id}/snapshots").json() == []

        explicit = client.post(
            f"/api/accounts/{account_id}/snapshots",
            json={"as_of_date": "2026-01-01", "balance_cents": 0, "source": "manual"},
        )
        assert explicit.status_code == 201
        assert explicit.json()["source"] == "manual"
