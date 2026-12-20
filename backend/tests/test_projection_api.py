"""Projection API integration tests against PostgreSQL.

These tests seed accounts, snapshots and forecast items through the HTTP API and
check the projected series returned by ``GET /api/projection``.
"""

import asyncio
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import (
    Account,
    AgendaEntry,
    AllocationRule,
    ForecastItem,
    PotAllocation,
    User,
    VirtualAccount,
)
from app.rate_limit import limiter

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="LOOKOUT_TEST_DATABASE_URL is required for PostgreSQL integration tests",
)

ADMIN_EMAIL = "bootstrap-admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"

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
            await session.execute(delete(AgendaEntry))
            await session.execute(delete(PotAllocation))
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


def _login_admin(client: TestClient) -> None:
    response = client.post(
        "/api/auth/cookie/login",
        data={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
    )
    assert response.status_code == 204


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
) -> None:
    response = client.post(
        f"/api/accounts/{account_id}/snapshots",
        json={"as_of_date": as_of_date, "balance_cents": balance_cents},
    )
    assert response.status_code == 201


def _post_item(client: TestClient, account_id: int, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "account_id": account_id,
        "kind": "income",
        "description": "Salary",
        "amount_cents": 250000,
        "start_date": "2026-01-01",
    }
    payload.update(overrides)
    response = client.post("/api/forecast-items", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _post_agenda_goal(client: TestClient, **overrides: object) -> dict[str, object]:
    payload: dict[str, object] = {
        "title": "Cash target",
        "date": "2026-01-10",
        "goal_type": "cash_check",
        "target_kind": "unallocated",
        "target_account_id": overrides.pop("target_account_id"),
        "goal_amount_cents": 111_000,
    }
    payload.update(overrides)
    response = client.post("/api/agenda-entries", json=payload)
    assert response.status_code == 201, response.text
    return response.json()


def _projection(client: TestClient, **params: object) -> dict[str, Any]:
    query: dict[str, object] = {"start_date": "2026-01-01", "end_date": "2026-01-31"}
    query.update(params)
    response = client.get("/api/projection", params=query)
    assert response.status_code == 200, response.text
    return response.json()


def _points_by_date(entry: dict[str, Any]) -> dict[str, int]:
    points = entry["points"]
    assert isinstance(points, list)
    return {point["date"]: point["balance_cents"] for point in points}


def test_projection_requires_authentication(clean_database: None) -> None:
    with TestClient(app) as client:
        response = client.get(
            "/api/projection",
            params={"start_date": "2026-01-01", "end_date": "2026-01-31"},
        )
        assert response.status_code == 401


def test_empty_planner_returns_empty_series(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)

        # No accounts at all.
        empty = _projection(client)
        assert empty["accounts"] == []
        assert empty["combined_points"] == []
        assert empty["combined_min_balance_cents"] is None
        assert empty["combined_min_balance_date"] is None
        assert empty["combined_first_below_floor_date"] is None
        assert empty["excluded"] == []
        assert empty["start_date"] == "2026-01-01"
        assert empty["end_date"] == "2026-01-31"
        assert empty["granularity"] == "daily"
        assert empty["floor_cents"] == 0

        # An account without a snapshot still yields no series and no crash.
        _create_account(client)
        no_snapshots = _projection(client)
        assert no_snapshots["accounts"] == []
        assert no_snapshots["combined_points"] == []
        assert no_snapshots["combined_min_balance_cents"] is None


def test_single_account_exact_series_minimum_and_floor(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client, "Main checking")
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        _post_item(
            client,
            account_id,
            kind="income",
            description="Salary",
            amount_cents=50_000,
            start_date="2026-01-05",
        )
        _post_item(
            client,
            account_id,
            kind="expense",
            description="Rent",
            amount_cents=20_000,
            start_date="2026-01-10",
        )

        body = _projection(client, start_date="2026-01-01", end_date="2026-01-12")
        assert len(body["accounts"]) == 1
        entry = body["accounts"][0]
        assert entry["account_id"] == account_id
        assert entry["name"] == "Main checking"

        expected: dict[str, int] = {}
        for day in range(1, 13):
            if day < 5:
                expected[f"2026-01-{day:02d}"] = 100_000
            elif day < 10:
                expected[f"2026-01-{day:02d}"] = 150_000
            else:
                expected[f"2026-01-{day:02d}"] = 130_000
        assert _points_by_date(entry) == expected
        assert entry["min_balance_cents"] == 100_000
        assert entry["min_balance_date"] == "2026-01-01"
        assert entry["first_below_floor_date"] is None

        # The combined series mirrors the only account.
        assert body["combined_points"] == entry["points"]
        assert body["combined_min_balance_cents"] == 100_000
        assert body["combined_min_balance_date"] == "2026-01-01"
        assert body["combined_first_below_floor_date"] is None

        # A floor above the lowest balance warns from the first day.
        warned = _projection(
            client,
            start_date="2026-01-01",
            end_date="2026-01-12",
            floor_cents=140_000,
        )
        assert warned["floor_cents"] == 140_000
        assert warned["accounts"][0]["first_below_floor_date"] == "2026-01-01"
        assert warned["combined_first_below_floor_date"] == "2026-01-01"


def test_transfer_shifts_per_account_but_not_combined_total(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        checking_id = _create_account(client, "Main checking")
        savings_id = _create_account(client, "Savings", "savings", SAVINGS_IBAN)
        _post_snapshot(client, checking_id, "2026-01-01", 100_000)
        _post_snapshot(client, savings_id, "2026-01-01", 50_000)
        _post_item(
            client,
            checking_id,
            kind="transfer",
            transfer_to_account_id=savings_id,
            description="Monthly savings",
            amount_cents=30_000,
            start_date="2026-01-06",
        )

        body = _projection(client, start_date="2026-01-01", end_date="2026-01-08")
        assert [entry["account_id"] for entry in body["accounts"]] == [checking_id, savings_id]

        checking = _points_by_date(body["accounts"][0])
        savings = _points_by_date(body["accounts"][1])
        expected_checking = {}
        expected_savings = {}
        for day in range(1, 9):
            key = f"2026-01-{day:02d}"
            if day < 6:
                expected_checking[key] = 100_000
                expected_savings[key] = 50_000
            else:
                expected_checking[key] = 70_000
                expected_savings[key] = 80_000
        assert checking == expected_checking
        assert savings == expected_savings

        # The transfer moves money between accounts without changing the total.
        assert {point["balance_cents"] for point in body["combined_points"]} == {150_000}
        assert body["combined_min_balance_cents"] == 150_000
        assert body["excluded"] == []


def test_recurring_income_and_one_off_expense(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2025-12-31", 0)
        _post_item(
            client,
            account_id,
            kind="income",
            description="Monthly salary",
            amount_cents=200_000,
            start_date="2026-01-01",
            recurrence_rule={"frequency": "monthly", "day_of_month": 1},
        )
        _post_item(
            client,
            account_id,
            kind="expense",
            description="Annual insurance",
            amount_cents=10_000,
            start_date="2026-02-15",
        )

        body = _projection(
            client,
            start_date="2026-01-01",
            end_date="2026-03-31",
            granularity="weekly",
        )
        points = _points_by_date(body["accounts"][0])
        assert points == {
            "2026-01-01": 200_000,
            "2026-01-08": 200_000,
            "2026-01-15": 200_000,
            "2026-01-22": 200_000,
            "2026-01-29": 200_000,
            "2026-02-05": 400_000,
            "2026-02-12": 400_000,
            "2026-02-19": 390_000,
            "2026-02-26": 390_000,
            "2026-03-05": 590_000,
            "2026-03-12": 590_000,
            "2026-03-19": 590_000,
            "2026-03-26": 590_000,
            "2026-03-31": 590_000,
        }


def test_account_without_snapshot_is_excluded(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        known_id = _create_account(client, "Main checking")
        unknown_id = _create_account(client, "New savings", "savings", SAVINGS_IBAN)
        _post_snapshot(client, known_id, "2026-01-01", 100_000)
        item = _post_item(
            client,
            unknown_id,
            kind="income",
            description="Unknown balance income",
            amount_cents=25_000,
            start_date="2026-01-05",
        )

        body = _projection(client, start_date="2026-01-01", end_date="2026-01-10")
        assert [entry["account_id"] for entry in body["accounts"]] == [known_id]
        assert body["excluded"] == [{"item_id": item["id"], "reason": "account_balance_unknown"}]
        assert {point["balance_cents"] for point in body["combined_points"]} == {100_000}
        assert {point["balance_cents"] for point in body["unallocated_points"]} == {100_000}


def test_weekly_granularity_samples_every_seven_days_and_the_final_day(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 5_000)

        body = _projection(
            client, start_date="2026-01-01", end_date="2026-01-20", granularity="weekly"
        )
        assert body["granularity"] == "weekly"
        assert [point["date"] for point in body["accounts"][0]["points"]] == [
            "2026-01-01",
            "2026-01-08",
            "2026-01-15",
            "2026-01-20",
        ]
        assert body["accounts"][0]["points"][-1]["date"] == "2026-01-20"


def test_invalid_query_parameters_are_rejected(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 1_000)

        def get(**params: object) -> int:
            response = client.get("/api/projection", params=params)
            return response.status_code

        assert get(start_date="2026-02-01", end_date="2026-01-01") == 422
        assert get(end_date="2026-01-31") == 422
        assert get(start_date="2026-01-01") == 422
        assert get(start_date="not-a-date", end_date="2026-01-31") == 422
        assert get(start_date="2026-01-01", end_date="2026-01-31", granularity="monthly") == 422
        assert get(start_date="2026-01-01", end_date="2026-01-31", floor_cents="lots") == 422
        assert get(start_date="2026-01-01", end_date="2026-01-31", floor_cents="10.5") == 422

        # The window is capped at 3660 days between start and end.
        assert get(start_date="2016-01-01", end_date="2026-12-31") == 422
        assert (
            get(
                start_date="2016-01-01",
                end_date="2025-12-31",
                granularity="weekly",
            )
            == 200
        )


def test_deleted_forecast_items_no_longer_affect_the_projection(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        item = _post_item(
            client,
            account_id,
            kind="income",
            amount_cents=50_000,
            start_date="2026-01-05",
        )

        with_item = _projection(client, start_date="2026-01-01", end_date="2026-01-06")
        assert _points_by_date(with_item["accounts"][0])["2026-01-05"] == 150_000

        deleted = client.delete(f"/api/forecast-items/{item['id']}")
        assert deleted.status_code == 204

        without_item = _projection(client, start_date="2026-01-01", end_date="2026-01-06")
        assert {point["balance_cents"] for point in without_item["accounts"][0]["points"]} == {
            100_000
        }
        assert without_item["excluded"] == []


def test_projection_includes_pot_ledger_balance_and_backing_account(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        backing_id = _create_account(client, "Pot backing")
        response = client.post(
            "/api/virtual-accounts",
            json={
                "backing_account_id": backing_id,
                "name": "Rainy day",
                "kind": "savings",
            },
        )
        assert response.status_code == 201, response.text
        pot_id = response.json()["id"]
        for entry_date, kind, amount in (
            ("2025-12-31", "allocate", 12_500),
            ("2026-01-05", "allocate", 2_500),
            ("2026-01-12", "release", 4_000),
            ("2026-01-20", "allocate", 8_000),
        ):
            allocation = client.post(
                "/api/pot-allocations",
                json={
                    "virtual_account_id": pot_id,
                    "date": entry_date,
                    "kind": kind,
                    "amount_cents": amount,
                },
            )
            assert allocation.status_code == 201, allocation.text
        body = _projection(client)
        assert body["pots"] == [
            {
                "virtual_account_id": pot_id,
                "name": "Rainy day",
                "backing_account_id": backing_id,
                "backing_account_name": "Pot backing",
                "balance_cents": 11_000,
                "points": [
                    {"date": "2026-01-01", "balance_cents": 12_500},
                    {"date": "2026-01-08", "balance_cents": 15_000},
                    {"date": "2026-01-15", "balance_cents": 11_000},
                ],
            }
        ]
        assert body["unallocated_points"] == []


def test_projection_unallocated_conserves_cash_after_actual_and_planned_allocations(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        item = _post_item(
            client,
            account_id,
            amount_cents=1_003,
            start_date="2026-01-05",
        )
        pot_response = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "Reserve", "kind": "savings"},
        )
        assert pot_response.status_code == 201, pot_response.text
        pot_id = pot_response.json()["id"]
        allocation = client.post(
            "/api/pot-allocations",
            json={
                "virtual_account_id": pot_id,
                "date": "2026-01-01",
                "kind": "allocate",
                "amount_cents": 12_345,
            },
        )
        assert allocation.status_code == 201, allocation.text
        rule = client.post(
            "/api/allocation-rules",
            json={
                "scenario_id": 1,
                "virtual_account_id": pot_id,
                "source_item_id": item["id"],
                "mode": "fixed",
                "value": 2_007,
                "start_date": "2026-01-01",
            },
        )
        assert rule.status_code == 201, rule.text

        body = _projection(client, end_date="2026-01-08")
        cash_by_date = _points_by_date(body["accounts"][0])
        pot_by_date = _points_by_date(body["pots"][0])
        unallocated_by_date = {
            point["date"]: point["balance_cents"] for point in body["unallocated_points"]
        }
        assert cash_by_date["2026-01-05"] == 101_003
        assert pot_by_date["2026-01-01"] == 12_345
        assert pot_by_date["2026-01-05"] == 14_352
        assert unallocated_by_date["2026-01-01"] == 87_655
        assert unallocated_by_date["2026-01-05"] == 86_651
        assert all(
            unallocated_by_date[day] + pot_by_date[day] == cash
            for day, cash in cash_by_date.items()
        )


def test_projection_includes_three_case_agenda_goal_results(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        _post_item(
            client,
            account_id,
            kind="income",
            amount_cents=10_000,
            amount_low_cents=8_000,
            amount_high_cents=12_000,
            start_date="2026-01-10",
        )
        agenda = _post_agenda_goal(client, target_account_id=account_id)

        body = _projection(client, start_date="2026-01-01", end_date="2026-01-10")

        assert body["accounts"][0]["points"][0]["balance_cents"] == 100_000
        assert body["accounts"][0]["points"][-1]["balance_cents"] == 110_000
        assert body["goals"] == [
            {
                "agenda_entry_id": agenda["id"],
                "goal_type": "cash_check",
                "pessimistic": {"margin_cents": -3_000, "passed": False},
                "expected": {"margin_cents": -1_000, "passed": False},
                "optimistic": {"margin_cents": 1_000, "passed": True},
                "rating": "At risk",
                "extra_monthly_saving_cents": 0,
            }
        ]


def test_goal_likelihood_applies_income_slack_without_changing_expected_projection(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        _post_item(
            client,
            account_id,
            amount_cents=10_000,
            start_date="2026-01-10",
            slack_days=2,
        )
        _post_agenda_goal(
            client,
            target_account_id=account_id,
            date="2026-01-10",
            goal_amount_cents=110_000,
        )

        body = _projection(client, start_date="2026-01-01", end_date="2026-01-12")

        assert body["accounts"][0]["points"][9]["balance_cents"] == 110_000
        assert body["accounts"][0]["points"][11]["balance_cents"] == 110_000
        goal = body["goals"][0]
        assert goal["pessimistic"] == {"margin_cents": -10_000, "passed": False}
        assert goal["expected"] == {"margin_cents": 0, "passed": True}
        assert goal["optimistic"] == {"margin_cents": 0, "passed": True}
        assert goal["rating"] == "Likely"


def test_weekly_projection_evaluates_pot_target_at_exact_due_date(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        income = _post_item(
            client,
            account_id,
            amount_cents=20_000,
            start_date="2026-01-10",
        )
        pot_response = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "Vacation", "kind": "savings"},
        )
        assert pot_response.status_code == 201
        pot_id = pot_response.json()["id"]
        rule = client.post(
            "/api/allocation-rules",
            json={
                "scenario_id": 1,
                "virtual_account_id": pot_id,
                "source_item_id": income["id"],
                "mode": "fixed",
                "value": 20_000,
                "start_date": "2026-01-01",
            },
        )
        assert rule.status_code == 201
        agenda = client.post(
            "/api/agenda-entries",
            json={
                "title": "Vacation target",
                "date": "2026-01-10",
                "goal_type": "pot_target",
                "target_kind": "pot",
                "target_virtual_account_id": pot_id,
                "goal_amount_cents": 20_000,
            },
        )
        assert agenda.status_code == 201

        body = _projection(
            client,
            start_date="2026-01-01",
            end_date="2026-01-20",
            granularity="weekly",
        )

        assert [point["date"] for point in body["combined_points"]] == [
            "2026-01-01",
            "2026-01-08",
            "2026-01-15",
            "2026-01-20",
        ]
        goal = body["goals"][0]
        assert goal["agenda_entry_id"] == agenda.json()["id"]
        assert goal["expected"] == {"margin_cents": 0, "passed": True}


def test_weekly_projection_evaluates_floor_at_exact_window_boundaries(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        _post_snapshot(client, account_id, "2026-01-01", 100_000)
        _post_item(
            client,
            account_id,
            kind="expense",
            amount_cents=30_000,
            start_date="2026-01-10",
        )
        agenda = _post_agenda_goal(
            client,
            target_account_id=account_id,
            title="January floor",
            date="2026-01-20",
            goal_type="floor",
            window_start="2026-01-10",
            window_end="2026-01-18",
            goal_amount_cents=70_000,
        )

        body = _projection(
            client,
            start_date="2026-01-01",
            end_date="2026-01-20",
            granularity="weekly",
        )

        goal = body["goals"][0]
        assert goal["agenda_entry_id"] == agenda["id"]
        assert goal["expected"] == {"margin_cents": 0, "passed": True}


def test_empty_goals_and_unknown_balance_goal_use_known_semantics(
    clean_database: None,
) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        unknown_id = _create_account(client, "Unknown savings", "savings", SAVINGS_IBAN)

        empty = _projection(client, granularity="weekly")
        assert empty["goals"] == []

        agenda = _post_agenda_goal(
            client,
            target_account_id=unknown_id,
            date="2026-01-10",
            goal_amount_cents=50_000,
        )
        unknown = _projection(client, granularity="weekly")
        goal = unknown["goals"][0]
        assert goal["agenda_entry_id"] == agenda["id"]
        assert goal["pessimistic"] == {"margin_cents": None, "passed": False}
        assert goal["expected"] == {"margin_cents": None, "passed": False}
        assert goal["optimistic"] == {"margin_cents": None, "passed": False}


def test_projection_applies_recurring_source_rule_at_each_occurrence(clean_database: None) -> None:
    with TestClient(app) as client:
        _login_admin(client)
        account_id = _create_account(client)
        item = _post_item(
            client,
            account_id,
            amount_cents=10_000,
            recurrence_rule={"frequency": "monthly", "day_of_month": 5},
        )
        pot_response = client.post(
            "/api/virtual-accounts",
            json={"backing_account_id": account_id, "name": "Monthly savings", "kind": "savings"},
        )
        assert pot_response.status_code == 201, pot_response.text
        pot_id = pot_response.json()["id"]
        rule = client.post(
            "/api/allocation-rules",
            json={
                "scenario_id": 1,
                "virtual_account_id": pot_id,
                "source_item_id": item["id"],
                "mode": "fixed",
                "value": 2_000,
                "start_date": "2026-01-01",
            },
        )
        assert rule.status_code == 201, rule.text

        body = _projection(client, end_date="2026-03-31")
        points = _points_by_date(body["pots"][0])
        assert [points[day] for day in ("2026-01-05", "2026-02-05", "2026-03-05")] == [
            2_000,
            4_000,
            6_000,
        ]
