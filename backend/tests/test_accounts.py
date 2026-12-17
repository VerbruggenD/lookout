"""Accounts API integration tests against a real PostgreSQL database."""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import Account, User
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

VALID_ACCOUNT = {
    "name": "Main checking",
    "type": "checking",
    "iban": "BE68 5390 0754 7034",
    "currency": "eur",
}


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

    async def clear_data() -> None:
        async with sessionmaker() as session:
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


def _login_admin(client: TestClient) -> None:
    response = client.post(
        "/api/auth/cookie/login",
        data={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 204


def _create_member(admin_client: TestClient) -> int:
    response = admin_client.post(
        "/api/users",
        json={"email": MEMBER_EMAIL, "password": MEMBER_PASSWORD},
    )
    assert response.status_code == 201
    return response.json()["id"]


def test_accounts_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/accounts").status_code == 401
        assert client.get("/api/accounts/1").status_code == 401
        assert client.post("/api/accounts", json=VALID_ACCOUNT).status_code == 401
        assert client.patch("/api/accounts/1", json={"name": "Denied"}).status_code == 401
        assert client.delete("/api/accounts/1").status_code == 401


def test_admin_crud_and_member_read_access(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)

        empty = admin_client.get("/api/accounts")
        assert empty.status_code == 200
        assert empty.json() == []

        created = admin_client.post("/api/accounts", json=VALID_ACCOUNT)
        assert created.status_code == 201
        account = created.json()
        assert account["id"] > 0
        assert account["name"] == "Main checking"
        assert account["type"] == "checking"
        assert account["iban"] == "BE68539007547034"
        assert account["currency"] == "EUR"
        assert account["is_active"] is True
        assert account["created_at"] is not None

        savings = admin_client.post(
            "/api/accounts",
            json={
                "name": "Savings",
                "type": "savings",
                "iban": "BE71096123456769",
            },
        )
        assert savings.status_code == 201
        assert savings.json()["currency"] == "EUR"

        listed = admin_client.get("/api/accounts")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()] == [account["id"], savings.json()["id"]]

        fetched = admin_client.get(f"/api/accounts/{account['id']}")
        assert fetched.status_code == 200
        assert fetched.json()["name"] == "Main checking"

        patched = admin_client.patch(
            f"/api/accounts/{account['id']}",
            json={
                "name": "Household checking",
                "type": "savings",
                "iban": "be68 5390 0754 7034",
                "currency": "usd",
                "is_active": False,
            },
        )
        assert patched.status_code == 200
        updated = patched.json()
        assert updated["name"] == "Household checking"
        assert updated["type"] == "savings"
        assert updated["iban"] == "BE68539007547034"
        assert updated["currency"] == "USD"
        assert updated["is_active"] is False

        member_id = _create_member(admin_client)
        assert member_id > 0
        with TestClient(app) as member_client:
            login = member_client.post(
                "/api/auth/cookie/login",
                data={"username": MEMBER_EMAIL, "password": MEMBER_PASSWORD},
            )
            assert login.status_code == 204

            member_list = member_client.get("/api/accounts")
            assert member_list.status_code == 200
            assert len(member_list.json()) == 2
            member_read = member_client.get(f"/api/accounts/{account['id']}")
            assert member_read.status_code == 200
            assert member_read.json()["name"] == "Household checking"

            assert (
                member_client.post(
                    "/api/accounts",
                    json={
                        "name": "Forbidden",
                        "type": "checking",
                        "iban": "BE68539007547034",
                    },
                ).status_code
                == 403
            )
            assert (
                member_client.patch(
                    f"/api/accounts/{account['id']}", json={"name": "Forbidden"}
                ).status_code
                == 403
            )
            assert member_client.delete(f"/api/accounts/{account['id']}").status_code == 403

        assert admin_client.get(f"/api/accounts/{account['id']}").json()["name"] == (
            "Household checking"
        )

        deleted = admin_client.delete(f"/api/accounts/{account['id']}")
        assert deleted.status_code == 204
        assert admin_client.get(f"/api/accounts/{account['id']}").status_code == 404
        assert admin_client.delete(f"/api/accounts/{account['id']}").status_code == 404


def test_account_validation_and_not_found(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)

        invalid_payloads = [
            {**VALID_ACCOUNT, "name": ""},
            {**VALID_ACCOUNT, "name": "   "},
            {**VALID_ACCOUNT, "type": "cash"},
            {**VALID_ACCOUNT, "currency": "EURO"},
            {**VALID_ACCOUNT, "currency": "E1R"},
            {**VALID_ACCOUNT, "iban": "   "},
            {**VALID_ACCOUNT, "iban": "BE68-5390-0754-7034"},
            {"name": "Missing type", "iban": "BE68539007547034"},
        ]
        for payload in invalid_payloads:
            response = admin_client.post("/api/accounts", json=payload)
            assert response.status_code == 422, payload

        created = admin_client.post("/api/accounts", json=VALID_ACCOUNT)
        assert created.status_code == 201
        account_id = created.json()["id"]

        for patch in (
            {"name": "   "},
            {"type": "cash"},
            {"currency": "euro"},
            {"iban": ""},
            {"name": None},
        ):
            response = admin_client.patch(f"/api/accounts/{account_id}", json=patch)
            assert response.status_code == 422, patch

        assert admin_client.get("/api/accounts/9999").status_code == 404
        assert admin_client.patch("/api/accounts/9999", json={"name": "Nope"}).status_code == 404
        assert admin_client.delete("/api/accounts/9999").status_code == 404
