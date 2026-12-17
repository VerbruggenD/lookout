"""Forecast item API integration tests against PostgreSQL."""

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
from app.models import Account, ForecastItem, User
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
) -> Iterator[None]:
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
            # Forecast items reference accounts with ON DELETE RESTRICT.
            await session.execute(delete(ForecastItem))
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


def _payload(account_id: int, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "account_id": account_id,
        "kind": "income",
        "description": "Salary",
        "amount_cents": 250000,
        "start_date": "2026-01-01",
    }
    payload.update(overrides)
    return payload


def _post_item(client: TestClient, account_id: int, **overrides: object) -> dict[str, object]:
    response = client.post("/api/forecast-items", json=_payload(account_id, **overrides))
    assert response.status_code == 201, response.text
    return response.json()


def test_forecast_item_endpoints_require_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        assert client.get("/api/forecast-items").status_code == 401
        assert client.get("/api/forecast-items/1").status_code == 401
        assert client.post("/api/forecast-items", json=_payload(1)).status_code == 401
        assert (
            client.patch("/api/forecast-items/1", json={"description": "Denied"}).status_code == 401
        )
        assert client.delete("/api/forecast-items/1").status_code == 401


def test_member_and_admin_can_crud_forecast_items(clean_database: None) -> None:
    with TestClient(app) as admin_client:
        _login_admin(admin_client)
        account_id = _create_account(admin_client)
        _create_member(admin_client)

        with TestClient(app) as member_client:
            _login(member_client, MEMBER_EMAIL, MEMBER_PASSWORD)

            created = _post_item(member_client, account_id)
            item_id = created["id"]
            assert created["account_id"] == account_id
            assert created["transfer_to_account_id"] is None
            assert created["kind"] == "income"
            assert created["description"] == "Salary"
            assert created["amount_cents"] == 250000
            assert created["amount_low_cents"] is None
            assert created["amount_high_cents"] is None
            assert created["slack_days"] == 0
            assert created["start_date"] == "2026-01-01"
            assert created["end_date"] is None
            assert created["recurrence_rule"] is None
            assert created["is_confirmed"] is False
            assert created["created_at"] is not None
            assert created["updated_at"] is not None

            fetched = member_client.get(f"/api/forecast-items/{item_id}")
            assert fetched.status_code == 200
            assert fetched.json()["description"] == "Salary"

            listed = member_client.get("/api/forecast-items")
            assert listed.status_code == 200
            assert [entry["id"] for entry in listed.json()] == [item_id]

            patched = member_client.patch(
                f"/api/forecast-items/{item_id}",
                json={"description": "Monthly salary", "is_confirmed": True},
            )
            assert patched.status_code == 200
            assert patched.json()["description"] == "Monthly salary"
            assert patched.json()["is_confirmed"] is True

            deleted = member_client.delete(f"/api/forecast-items/{item_id}")
            assert deleted.status_code == 204
            assert member_client.get(f"/api/forecast-items/{item_id}").status_code == 404

        # The administrator can create, read, update and delete the same shared data.
        admin_created = _post_item(admin_client, account_id, kind="expense")
        admin_id = admin_created["id"]
        assert admin_client.get(f"/api/forecast-items/{admin_id}").status_code == 200
        admin_patched = admin_client.patch(
            f"/api/forecast-items/{admin_id}",
            json={"amount_cents": 12345},
        )
        assert admin_patched.status_code == 200
        assert admin_patched.json()["amount_cents"] == 12345
        assert admin_client.delete(f"/api/forecast-items/{admin_id}").status_code == 204
        assert admin_client.get(f"/api/forecast-items/{admin_id}").status_code == 404


def test_transfer_validation(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client)
        savings_id = _create_account(client, "Savings", "savings", SAVINGS_IBAN)

        # Transfer requires a target that differs from the source account.
        missing = client.post(
            "/api/forecast-items",
            json=_payload(checking_id, kind="transfer"),
        )
        assert missing.status_code == 422

        same = client.post(
            "/api/forecast-items",
            json=_payload(checking_id, kind="transfer", transfer_to_account_id=checking_id),
        )
        assert same.status_code == 422

        # Non-transfer kinds must not carry a transfer target.
        for kind in ("income", "expense"):
            stray = client.post(
                "/api/forecast-items",
                json=_payload(checking_id, kind=kind, transfer_to_account_id=savings_id),
            )
            assert stray.status_code == 422, kind

        transfer = _post_item(
            client,
            checking_id,
            kind="transfer",
            transfer_to_account_id=savings_id,
        )
        item_id = transfer["id"]
        assert transfer["transfer_to_account_id"] == savings_id

        # Partial updates are validated on the merged result.
        income = _post_item(client, checking_id)
        income_id = income["id"]

        to_transfer_missing_target = client.patch(
            f"/api/forecast-items/{income_id}",
            json={"kind": "transfer"},
        )
        assert to_transfer_missing_target.status_code == 422

        to_transfer_same_account = client.patch(
            f"/api/forecast-items/{income_id}",
            json={"kind": "transfer", "transfer_to_account_id": checking_id},
        )
        assert to_transfer_same_account.status_code == 422

        valid_to_transfer = client.patch(
            f"/api/forecast-items/{income_id}",
            json={"kind": "transfer", "transfer_to_account_id": savings_id},
        )
        assert valid_to_transfer.status_code == 200
        assert valid_to_transfer.json()["transfer_to_account_id"] == savings_id

        # Leaving transfer kind while a target lingers is rejected...
        lingering = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"kind": "expense"},
        )
        assert lingering.status_code == 422

        # ...but clearing the target in the same request is accepted.
        cleared = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"kind": "expense", "transfer_to_account_id": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["kind"] == "expense"
        assert cleared.json()["transfer_to_account_id"] is None

        # Clearing the target while staying a transfer is rejected.
        clear_while_transfer = client.patch(
            f"/api/forecast-items/{income_id}",
            json={"transfer_to_account_id": None},
        )
        assert clear_while_transfer.status_code == 422

        # Adding a target to a non-transfer is rejected.
        add_to_income = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"transfer_to_account_id": savings_id},
        )
        assert add_to_income.status_code == 422


def test_amount_and_slack_bounds(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        invalid_amounts: list[dict[str, object]] = [
            {"amount_cents": 0},
            {"amount_cents": -100},
            {"amount_cents": 1000, "amount_low_cents": 0},
            {"amount_cents": 1000, "amount_high_cents": 0},
            {"amount_cents": 1000, "amount_low_cents": -1},
            {"amount_cents": 1000, "amount_high_cents": -1},
            {"amount_cents": 1000, "amount_low_cents": 1200, "amount_high_cents": 1100},
            {"amount_cents": 1000, "amount_low_cents": 1100},
            {"amount_cents": 1000, "amount_high_cents": 900},
            {"amount_cents": 1000, "slack_days": -1},
        ]
        for overrides in invalid_amounts:
            response = client.post("/api/forecast-items", json=_payload(account_id, **overrides))
            assert response.status_code == 422, overrides

        ranged = _post_item(
            client,
            account_id,
            amount_cents=1000,
            amount_low_cents=900,
            amount_high_cents=1200,
        )
        assert ranged["amount_low_cents"] == 900
        assert ranged["amount_high_cents"] == 1200

        low_only = _post_item(client, account_id, amount_cents=1000, amount_low_cents=1000)
        assert low_only["amount_low_cents"] == 1000
        assert low_only["amount_high_cents"] is None

        high_only = _post_item(client, account_id, amount_cents=1000, amount_high_cents=1000)
        assert high_only["amount_high_cents"] == 1000

        # PATCH is revalidated against the merged range.
        item_id = ranged["id"]
        above_high = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"amount_cents": 1500},
        )
        assert above_high.status_code == 422

        clear_high = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"amount_high_cents": None},
        )
        assert clear_high.status_code == 200
        assert clear_high.json()["amount_high_cents"] is None

        raised = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"amount_cents": 1500},
        )
        assert raised.status_code == 200
        assert raised.json()["amount_cents"] == 1500

        below_low = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"amount_low_cents": 1600},
        )
        assert below_low.status_code == 422

        negative_low = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"amount_low_cents": 0},
        )
        assert negative_low.status_code == 422


def test_date_bounds_and_past_dates(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        end_before_start = client.post(
            "/api/forecast-items",
            json=_payload(account_id, start_date="2026-03-10", end_date="2026-03-09"),
        )
        assert end_before_start.status_code == 422

        same_day = _post_item(
            client,
            account_id,
            start_date="2026-03-10",
            end_date="2026-03-10",
        )
        assert same_day["start_date"] == "2026-03-10"
        assert same_day["end_date"] == "2026-03-10"

        # Past start dates are allowed to record already-happened plan income.
        past = _post_item(
            client,
            account_id,
            start_date="2020-01-15",
            end_date="2021-01-15",
        )
        assert past["start_date"] == "2020-01-15"

        item_id = same_day["id"]

        start_after_end = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"start_date": "2026-03-11"},
        )
        assert start_after_end.status_code == 422

        moved = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"start_date": "2026-03-11", "end_date": "2026-03-12"},
        )
        assert moved.status_code == 200
        assert moved.json()["start_date"] == "2026-03-11"
        assert moved.json()["end_date"] == "2026-03-12"


def test_recurrence_rule_validation(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        weekly = _post_item(
            client,
            account_id,
            recurrence_rule={"frequency": "weekly"},
        )
        assert weekly["recurrence_rule"] == {
            "frequency": "weekly",
            "interval": 1,
            "day_of_month": None,
        }

        weekly_explicit_null_day = _post_item(
            client,
            account_id,
            recurrence_rule={"frequency": "weekly", "day_of_month": None},
        )
        assert weekly_explicit_null_day["recurrence_rule"] == {
            "frequency": "weekly",
            "interval": 1,
            "day_of_month": None,
        }

        monthly = _post_item(
            client,
            account_id,
            recurrence_rule={"frequency": "monthly", "interval": 2, "day_of_month": 31},
        )
        assert monthly["recurrence_rule"] == {
            "frequency": "monthly",
            "interval": 2,
            "day_of_month": 31,
        }

        yearly = _post_item(
            client,
            account_id,
            recurrence_rule={"frequency": "yearly", "day_of_month": 1},
        )
        assert yearly["recurrence_rule"] == {
            "frequency": "yearly",
            "interval": 1,
            "day_of_month": 1,
        }

        invalid_rules: list[object] = [
            {"frequency": "daily"},
            {},
            {"interval": 1},
            {"frequency": "monthly", "interval": 0},
            {"frequency": "monthly", "interval": -2},
            {"frequency": "monthly", "interval": "2"},
            {"frequency": "monthly", "interval": True},
            {"frequency": "monthly", "interval": 1.5},
            {"frequency": "weekly", "day_of_month": 15},
            {"frequency": "monthly", "day_of_month": 0},
            {"frequency": "monthly", "day_of_month": 32},
            {"frequency": "monthly", "day_of_month": "15"},
            {"frequency": "monthly", "unknown": 1},
            {"frequency": "weekly", "interval": 1, "extra": None},
            "monthly",
            ["frequency", "weekly"],
        ]
        for rule in invalid_rules:
            response = client.post(
                "/api/forecast-items",
                json=_payload(account_id, recurrence_rule=rule),
            )
            assert response.status_code == 422, rule

        # Explicit null clears recurrence; invalid PATCH leaves the rule intact.
        item_id = monthly["id"]
        still_there = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"recurrence_rule": {"frequency": "weekly", "day_of_month": 5}},
        )
        assert still_there.status_code == 422

        cleared = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"recurrence_rule": None},
        )
        assert cleared.status_code == 200
        assert cleared.json()["recurrence_rule"] is None

        yearly_id = yearly["id"]
        patched = client.patch(
            f"/api/forecast-items/{yearly_id}",
            json={"recurrence_rule": {"frequency": "monthly", "interval": 3, "day_of_month": 15}},
        )
        assert patched.status_code == 200
        assert patched.json()["recurrence_rule"] == {
            "frequency": "monthly",
            "interval": 3,
            "day_of_month": 15,
        }


def test_is_confirmed_default_and_update(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        default_item = _post_item(client, account_id)
        assert default_item["is_confirmed"] is False

        confirmed = _post_item(client, account_id, is_confirmed=True)
        assert confirmed["is_confirmed"] is True

        item_id = default_item["id"]
        turned_on = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"is_confirmed": True},
        )
        assert turned_on.status_code == 200
        assert turned_on.json()["is_confirmed"] is True

        turned_off = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"is_confirmed": False},
        )
        assert turned_off.status_code == 200
        assert turned_off.json()["is_confirmed"] is False

        explicit_null = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"is_confirmed": None},
        )
        assert explicit_null.status_code == 422


def test_description_validation_and_trimming(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        for bad in ("", "   "):
            response = client.post(
                "/api/forecast-items",
                json=_payload(account_id, description=bad),
            )
            assert response.status_code == 422, bad

        created = _post_item(client, account_id, description="  Groceries every week  ")
        assert created["description"] == "Groceries every week"

        item_id = created["id"]
        blank_patch = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"description": "   "},
        )
        assert blank_patch.status_code == 422

        trimmed_patch = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"description": "  Rent  "},
        )
        assert trimmed_patch.status_code == 200
        assert trimmed_patch.json()["description"] == "Rent"


def test_patch_rejects_explicit_nulls_for_required_fields(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        created = _post_item(
            client,
            account_id,
            amount_cents=150,
            amount_low_cents=100,
            amount_high_cents=200,
            end_date="2026-06-01",
            recurrence_rule={"frequency": "monthly", "day_of_month": 1},
        )
        item_id = created["id"]

        for field in (
            "account_id",
            "kind",
            "description",
            "amount_cents",
            "slack_days",
            "start_date",
            "is_confirmed",
        ):
            response = client.patch(
                f"/api/forecast-items/{item_id}",
                json={field: None},
            )
            assert response.status_code == 422, field

        cleared = client.patch(
            f"/api/forecast-items/{item_id}",
            json={
                "amount_low_cents": None,
                "amount_high_cents": None,
                "end_date": None,
                "recurrence_rule": None,
            },
        )
        assert cleared.status_code == 200
        updated = cleared.json()
        assert updated["amount_low_cents"] is None
        assert updated["amount_high_cents"] is None
        assert updated["end_date"] is None
        assert updated["recurrence_rule"] is None


def test_list_filters_and_ordering(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client)
        savings_id = _create_account(client, "Savings", "savings", SAVINGS_IBAN)

        late_income = _post_item(
            client,
            checking_id,
            kind="income",
            description="Late income",
            start_date="2026-03-01",
        )
        early_expense = _post_item(
            client,
            checking_id,
            kind="expense",
            description="Early expense",
            start_date="2026-01-01",
        )
        tie_expense = _post_item(
            client,
            checking_id,
            kind="expense",
            description="Same day expense",
            start_date="2026-01-01",
        )
        savings_transfer = _post_item(
            client,
            savings_id,
            kind="transfer",
            transfer_to_account_id=checking_id,
            description="Savings transfer",
            start_date="2026-02-01",
        )

        all_items = client.get("/api/forecast-items")
        assert all_items.status_code == 200
        assert [item["id"] for item in all_items.json()] == [
            early_expense["id"],
            tie_expense["id"],
            savings_transfer["id"],
            late_income["id"],
        ]

        by_kind = client.get("/api/forecast-items", params={"kind": "expense"})
        assert by_kind.status_code == 200
        assert [item["id"] for item in by_kind.json()] == [
            early_expense["id"],
            tie_expense["id"],
        ]

        by_account = client.get(
            "/api/forecast-items",
            params={"account_id": savings_id},
        )
        assert by_account.status_code == 200
        assert [item["id"] for item in by_account.json()] == [savings_transfer["id"]]

        combined = client.get(
            "/api/forecast-items",
            params={"account_id": checking_id, "kind": "income"},
        )
        assert combined.status_code == 200
        assert [item["id"] for item in combined.json()] == [late_income["id"]]

        no_match = client.get("/api/forecast-items", params={"account_id": 9999})
        assert no_match.status_code == 200
        assert no_match.json() == []

        bad_kind = client.get("/api/forecast-items", params={"kind": "refund"})
        assert bad_kind.status_code == 422


def test_not_found_and_missing_account_references(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client)
        savings_id = _create_account(client, "Savings", "savings", SAVINGS_IBAN)

        assert client.get("/api/forecast-items/9999").status_code == 404
        assert (
            client.patch("/api/forecast-items/9999", json={"description": "Gone"}).status_code
            == 404
        )
        assert client.delete("/api/forecast-items/9999").status_code == 404

        missing_account = client.post("/api/forecast-items", json=_payload(9999))
        assert missing_account.status_code == 404

        missing_target = client.post(
            "/api/forecast-items",
            json=_payload(
                checking_id,
                kind="transfer",
                transfer_to_account_id=9999,
            ),
        )
        assert missing_target.status_code == 404

        # Failed creates wrote nothing.
        assert client.get("/api/forecast-items").json() == []

        created = _post_item(client, checking_id, kind="expense")
        item_id = created["id"]

        missing_patch_account = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"account_id": 9999},
        )
        assert missing_patch_account.status_code == 404

        missing_patch_target = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"kind": "transfer", "transfer_to_account_id": 9999},
        )
        assert missing_patch_target.status_code == 404

        # Failed patches left the item untouched.
        unchanged = client.get(f"/api/forecast-items/{item_id}").json()
        assert unchanged["account_id"] == checking_id
        assert unchanged["kind"] == "expense"
        assert unchanged["transfer_to_account_id"] is None

        retargeted = client.patch(
            f"/api/forecast-items/{item_id}",
            json={
                "account_id": savings_id,
                "kind": "transfer",
                "transfer_to_account_id": checking_id,
            },
        )
        assert retargeted.status_code == 200
        assert retargeted.json()["account_id"] == savings_id
        assert retargeted.json()["transfer_to_account_id"] == checking_id


def test_booleans_rejected_for_numeric_fields(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        created = _post_item(client, account_id)
        item_id = created["id"]

        fields = ("amount_cents", "amount_low_cents", "amount_high_cents", "slack_days")
        for value in (True, False):
            for field in fields:
                payload = _payload(account_id, **{field: value})
                response = client.post("/api/forecast-items", json=payload)
                assert response.status_code == 422, (field, value)

                patched = client.patch(
                    f"/api/forecast-items/{item_id}",
                    json={field: value},
                )
                assert patched.status_code == 422, (field, value)

        # Strings and floats are not accepted for integer cent columns either.
        for field in fields:
            for bad in ("1000", 10.5):
                response = client.post(
                    "/api/forecast-items",
                    json=_payload(account_id, **{field: bad}),
                )
                assert response.status_code == 422, (field, bad)


def test_int32_bounds_for_amounts_and_slack_days(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        created = _post_item(client, account_id)
        item_id = created["id"]

        fields = ("amount_cents", "amount_low_cents", "amount_high_cents", "slack_days")
        for too_big in (2_147_483_648, 3_000_000_000):
            for field in fields:
                response = client.post(
                    "/api/forecast-items",
                    json=_payload(account_id, **{field: too_big}),
                )
                assert response.status_code == 422, (field, too_big)

                patched = client.patch(
                    f"/api/forecast-items/{item_id}",
                    json={field: too_big},
                )
                assert patched.status_code == 422, (field, too_big)

        at_max = _post_item(
            client,
            account_id,
            amount_cents=2_147_483_647,
            amount_low_cents=2_147_483_647,
            amount_high_cents=2_147_483_647,
            slack_days=2_147_483_647,
        )
        assert at_max["amount_cents"] == 2_147_483_647
        assert at_max["slack_days"] == 2_147_483_647


def test_unknown_fields_rejected(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        created = _post_item(client, account_id)
        item_id = created["id"]

        for extra in ({"scenario_id": 1}, {"category_id": 1}, {"unexpected": "value"}):
            response = client.post(
                "/api/forecast-items",
                json=_payload(account_id, **extra),
            )
            assert response.status_code == 422, extra

            patched = client.patch(
                f"/api/forecast-items/{item_id}",
                json=extra,
            )
            assert patched.status_code == 422, extra

        # Failed requests did not write anything.
        listed = client.get("/api/forecast-items")
        assert [item["id"] for item in listed.json()] == [item_id]


def test_patch_replaces_whole_recurrence_rule(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)

        created = _post_item(
            client,
            account_id,
            recurrence_rule={"frequency": "monthly", "interval": 2, "day_of_month": 15},
        )
        item_id = created["id"]

        # The new rule is validated on its own and replaces the old object
        # wholesale: omitted fields fall back to defaults, not the old values.
        replaced = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"recurrence_rule": {"frequency": "monthly"}},
        )
        assert replaced.status_code == 200
        assert replaced.json()["recurrence_rule"] == {
            "frequency": "monthly",
            "interval": 1,
            "day_of_month": None,
        }

        replaced_again = client.patch(
            f"/api/forecast-items/{item_id}",
            json={"recurrence_rule": {"frequency": "yearly", "day_of_month": 5}},
        )
        assert replaced_again.status_code == 200
        assert replaced_again.json()["recurrence_rule"] == {
            "frequency": "yearly",
            "interval": 1,
            "day_of_month": 5,
        }


def test_deleting_account_with_forecast_items_returns_409(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client)
        savings_id = _create_account(client, "Savings", "savings", SAVINGS_IBAN)
        created = _post_item(
            client,
            checking_id,
            kind="transfer",
            transfer_to_account_id=savings_id,
        )
        item_id = created["id"]

        # Source account referenced by a forecast item.
        blocked_source = client.delete(f"/api/accounts/{checking_id}")
        assert blocked_source.status_code == 409
        assert "forecast items" in blocked_source.json()["detail"]

        # Target account referenced by a transfer is protected as well.
        blocked_target = client.delete(f"/api/accounts/{savings_id}")
        assert blocked_target.status_code == 409
        assert "forecast items" in blocked_target.json()["detail"]

        # Both accounts and the item still exist untouched.
        assert client.get(f"/api/accounts/{checking_id}").status_code == 200
        assert client.get(f"/api/accounts/{savings_id}").status_code == 200
        still_there = client.get(f"/api/forecast-items/{item_id}")
        assert still_there.status_code == 200
        assert still_there.json()["transfer_to_account_id"] == savings_id

        # Once the item is gone the accounts can be deleted again.
        assert client.delete(f"/api/forecast-items/{item_id}").status_code == 204
        assert client.delete(f"/api/accounts/{savings_id}").status_code == 204
        assert client.delete(f"/api/accounts/{checking_id}").status_code == 204


def test_deleted_item_is_gone(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        kept = _post_item(client, account_id, description="Kept")
        removed = _post_item(client, account_id, description="Removed")

        assert client.delete(f"/api/forecast-items/{removed['id']}").status_code == 204
        assert client.get(f"/api/forecast-items/{removed['id']}").status_code == 404
        assert client.delete(f"/api/forecast-items/{removed['id']}").status_code == 404

        listed = client.get("/api/forecast-items")
        assert listed.status_code == 200
        assert [item["id"] for item in listed.json()] == [kept["id"]]
