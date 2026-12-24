"""Planner API integration tests against a real PostgreSQL database."""

import asyncio
import datetime as dt
import os
from collections.abc import AsyncIterator, Iterator
from typing import Any

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import delete, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool

from app import auth as auth_module
from app.db import get_session
from app.main import app
from app.models import (
    CloseBalance,
    Envelope,
    Household,
    Milestone,
    MonthClose,
    Move,
    Person,
    PlannedItem,
    RealAccount,
    User,
)
from app.rate_limit import limiter
from app.routers.common import today

TEST_DATABASE_URL = os.environ.get("LOOKOUT_TEST_DATABASE_URL")
pytestmark = pytest.mark.skipif(
    TEST_DATABASE_URL is None,
    reason="LOOKOUT_TEST_DATABASE_URL is required for PostgreSQL integration tests",
)

ADMIN_EMAIL = "bootstrap-admin@example.com"
ADMIN_PASSWORD = "bootstrap-password-123"
TODAY = dt.date(2027, 1, 15)
AFTER_JANUARY = dt.date(2027, 2, 15)
CLOCK = {"today": TODAY}


@pytest.fixture
def client(monkeypatch: pytest.MonkeyPatch) -> Iterator[TestClient]:
    assert TEST_DATABASE_URL is not None
    engine = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    sessionmaker = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async def get_test_session() -> AsyncIterator[AsyncSession]:
        async with sessionmaker() as session:
            yield session

    app.dependency_overrides[get_session] = get_test_session
    CLOCK["today"] = TODAY
    app.dependency_overrides[today] = lambda: CLOCK["today"]
    monkeypatch.setattr(auth_module, "AsyncSessionLocal", sessionmaker)
    monkeypatch.setattr(auth_module.get_settings(), "bootstrap_admin_email", ADMIN_EMAIL)
    monkeypatch.setattr(
        auth_module.get_settings(), "bootstrap_admin_password", SecretStr(ADMIN_PASSWORD)
    )

    async def clear() -> None:
        async with sessionmaker() as session:
            for model in (Move, CloseBalance, MonthClose, Milestone, PlannedItem, RealAccount):
                await session.execute(delete(model))
            await session.execute(delete(Envelope).where(Envelope.kind != "buffer"))
            await session.execute(
                update(Envelope).values(name="Buffer", opening_balance_cents=0, is_archived=False)
            )
            await session.execute(update(Household).values(month_start_day=1))
            await session.execute(delete(Person))
            await session.execute(delete(User))
            await session.commit()

    asyncio.run(clear())
    limiter.reset()
    try:
        with TestClient(app) as test_client:
            response = test_client.post(
                "/api/auth/cookie/login",
                data={"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
            )
            assert response.status_code == 204
            yield test_client
    finally:
        asyncio.run(clear())
        asyncio.run(engine.dispose())
        app.dependency_overrides.pop(get_session, None)
        app.dependency_overrides.pop(today, None)


def post(client: TestClient, url: str, body: dict[str, Any], code: int = 201) -> Any:
    response = client.post(url, json=body)
    assert response.status_code == code, response.text
    return response.json()


def setup_plan(client: TestClient) -> dict[str, int]:
    """The plan page example: EUR 4,045 saved, EUR 1,925 free."""
    post(client, "/api/people", {"name": "A", "net_income_cents": 290_000, "save_bp": 8_000})
    post(client, "/api/people", {"name": "B", "net_income_cents": 230_000, "save_bp": 7_500})
    ids = {}
    for key, body in {
        "home": {
            "name": "Home costs",
            "kind": "fixed_costs",
            "rule_mode": "fixed",
            "rule_value": 190_000,
        },
        "energy": {
            "name": "Energy",
            "kind": "fixed_costs",
            "rule_mode": "fixed",
            "rule_value": 22_000,
        },
        "phone": {
            "name": "Phone",
            "kind": "one_time_purchase",
            "rule_mode": "fixed",
            "rule_value": 25_000,
            "target_cents": 90_000,
            "target_date": "2027-03-31",
        },
        "reno": {
            "name": "Renovation",
            "kind": "savings_goal",
            "rule_mode": "percent",
            "rule_value": 4_000,
        },
        "vac": {
            "name": "Vacation",
            "kind": "savings_goal",
            "rule_mode": "remainder",
            "target_cents": 750_000,
        },
    }.items():
        ids[key] = post(client, "/api/envelopes", body)["id"]
    buffer = next(e for e in client.get("/api/envelopes").json() if e["kind"] == "buffer")
    ids["buffer"] = buffer["id"]
    return ids


def allocations(month: dict[str, Any]) -> dict[int, int]:
    return {i["envelope_id"]: i["allocated_cents"] for i in month["items"]}


def test_planner_routes_need_login() -> None:
    with TestClient(app) as anonymous:
        assert anonymous.get("/api/envelopes").status_code == 401
        assert anonymous.get("/api/projection").status_code == 401


def test_projection_runs_the_waterfall(client: TestClient) -> None:
    ids = setup_plan(client)

    data = client.get("/api/projection?months=3").json()

    assert data["first_month"] == "2027-01-01"
    assert data["last_closed_month"] is None
    assert data["monthly_savings_cents"] == 404_500
    jan = data["months"][0]
    assert jan["actual"] is False
    assert jan["free_cents"] == 192_500
    assert allocations(jan) == {
        ids["home"]: 190_000,
        ids["energy"]: 22_000,
        ids["phone"]: 25_000,
        ids["reno"]: 77_000,
        ids["vac"]: 90_500,
        ids["buffer"]: 0,
    }
    locked = {e["id"]: e["locked"] for e in data["envelopes"]}
    assert locked[ids["home"]] is True and locked[ids["vac"]] is False


def test_milestones_and_expenses_show_in_projection(client: TestClient) -> None:
    ids = setup_plan(client)
    post(
        client,
        "/api/milestones",
        {
            "envelope_id": ids["vac"],
            "title": "Deposit",
            "date": "2027-03-01",
            "amount_cents": 290_000,
        },
    )
    post(
        client,
        "/api/planned",
        {
            "envelope_id": ids["phone"],
            "direction": "out",
            "title": "Buy phone",
            "amount_cents": 90_000,
            "date": "2027-03-20",
        },
    )

    data = client.get("/api/projection?months=3").json()

    [milestone] = data["milestones"]
    assert milestone["status"] == "close"
    assert milestone["projected_cents"] == 271_500
    assert milestone["extra_per_month_cents"] == 6_167
    assert data["expenses"] == [
        {
            "planned_item_id": data["expenses"][0]["planned_item_id"],
            "envelope_id": ids["phone"],
            "title": "Buy phone",
            "month": "2027-03-01",
            "amount_cents": 90_000,
        }
    ]


def test_envelope_rules_are_validated(client: TestClient) -> None:
    bad_fixed_costs = {
        "name": "Rent",
        "kind": "fixed_costs",
        "rule_mode": "percent",
        "rule_value": 1_000,
    }
    no_target = {
        "name": "TV",
        "kind": "one_time_purchase",
        "rule_mode": "fixed",
        "rule_value": 1_000,
    }
    too_much = {"name": "X", "kind": "savings_goal", "rule_mode": "percent", "rule_value": 10_001}
    for body in (bad_fixed_costs, no_target, too_much):
        assert client.post("/api/envelopes", json=body).status_code == 422

    ids = setup_plan(client)
    response = client.patch(f"/api/envelopes/{ids['home']}", json={"rule_mode": "remainder"})
    assert response.status_code == 400
    assert client.delete(f"/api/envelopes/{ids['buffer']}").status_code == 400


def test_reorder_envelopes(client: TestClient) -> None:
    ids = setup_plan(client)
    order = [ids["vac"], ids["reno"], ids["phone"], ids["energy"], ids["home"]]

    assert client.put("/api/envelopes/order", json={"ids": order[:2]}).status_code == 400
    response = client.put("/api/envelopes/order", json={"ids": order})

    assert response.status_code == 200
    assert [e["id"] for e in response.json()] == [*order, ids["buffer"]]


def close_body(account_id: int, total: int, **extra: Any) -> dict[str, Any]:
    return {
        "month": "2027-01-01",
        "balances": [{"real_account_id": account_id, "balance_cents": total}],
        **extra,
    }


def test_month_close_small_difference_goes_to_buffer(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    ids = setup_plan(client)
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]

    preview = client.get("/api/closes/preview?month=2027-01").json()
    assert preview["savings_cents"] == 404_500
    assert preview["auto_buffer_limit_cents"] == 5_000

    close = post(client, "/api/closes", close_body(account, 404_500 - 3_000))
    assert close["planned_total_cents"] == 404_500
    assert close["difference_cents"] == -3_000

    balances = {e["id"]: e["balance_cents"] for e in client.get("/api/envelopes").json()}
    assert balances[ids["buffer"]] == -3_000
    assert balances[ids["vac"]] == 90_500
    assert sum(balances.values()) == 404_500 - 3_000

    data = client.get("/api/projection?months=2").json()
    assert data["last_closed_month"] == "2027-01-01"
    assert data["first_month"] == "2027-02-01"
    assert data["months"][0]["actual"] is True
    assert data["months"][0]["total_cents"] == 401_500


def test_month_close_large_difference_needs_flexible_adjustments(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    ids = setup_plan(client)
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    post(
        client,
        "/api/planned",
        {
            "envelope_id": ids["energy"],
            "direction": "out",
            "title": "Energy bill",
            "amount_cents": 20_000,
            "date": "2027-01-10",
        },
    )
    preview = client.get("/api/closes/preview?month=2027-01").json()
    [bill] = preview["planned_expenses"]
    spent = [
        {
            "envelope_id": ids["energy"],
            "amount_cents": 21_000,
            "planned_item_id": bill["planned_item_id"],
        }
    ]
    actual = 404_500 - 21_000 - 42_000  # EUR 420 less than planned

    post(client, "/api/closes", close_body(account, actual, spent=spent), 400)
    post(
        client,
        "/api/closes",
        close_body(
            account,
            actual,
            spent=spent,
            adjustments=[{"envelope_id": ids["home"], "amount_cents": -42_000}],
        ),
        400,
    )
    post(
        client,
        "/api/closes",
        close_body(
            account,
            actual,
            spent=spent,
            adjustments=[{"envelope_id": ids["vac"], "amount_cents": -40_000}],
        ),
        400,
    )
    close = post(
        client,
        "/api/closes",
        close_body(
            account,
            actual,
            spent=spent,
            adjustments=[
                {"envelope_id": ids["vac"], "amount_cents": -30_000},
                {"envelope_id": ids["reno"], "amount_cents": -12_000},
            ],
        ),
    )

    assert close["difference_cents"] == -42_000
    balances = {e["id"]: e["balance_cents"] for e in client.get("/api/envelopes").json()}
    assert balances[ids["energy"]] == 22_000 - 21_000
    assert balances[ids["vac"]] == 90_500 - 30_000
    assert balances[ids["reno"]] == 77_000 - 12_000
    assert sum(balances.values()) == actual


def test_months_close_in_order_and_only_once_ended(client: TestClient) -> None:
    setup_plan(client)
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    post(client, "/api/closes", close_body(account, 404_500), 400)  # January is still running

    CLOCK["today"] = AFTER_JANUARY
    future = {**close_body(account, 404_500), "month": "2027-02-01"}
    post(client, "/api/closes", future, 400)
    post(client, "/api/closes", close_body(account, 404_500))
    skipped = {**close_body(account, 404_500), "month": "2027-03-01"}
    post(client, "/api/closes", skipped, 400)
    assert client.get("/api/closes/preview?month=2027-03").status_code == 400

    assert client.delete("/api/closes/latest").status_code == 204
    assert client.get("/api/closes").json() == []
    balances = [e["balance_cents"] for e in client.get("/api/envelopes").json()]
    assert set(balances) == {0}


def test_archiving_moves_the_balance_to_the_buffer(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    ids = setup_plan(client)
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    post(client, "/api/closes", close_body(account, 404_500))

    assert client.delete(f"/api/envelopes/{ids['vac']}").status_code == 204

    envelopes = {e["id"]: e for e in client.get("/api/envelopes").json()}
    assert ids["vac"] not in envelopes
    assert envelopes[ids["buffer"]]["balance_cents"] == 90_500
    archived = client.get("/api/envelopes?archived=true").json()
    assert any(e["id"] == ids["vac"] and e["is_archived"] for e in archived)


def test_undoing_a_close_after_archiving_takes_the_money_back_from_the_buffer(
    client: TestClient,
) -> None:
    CLOCK["today"] = AFTER_JANUARY
    ids = setup_plan(client)
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    post(client, "/api/closes", close_body(account, 404_500))
    assert client.delete(f"/api/envelopes/{ids['vac']}").status_code == 204

    assert client.delete("/api/closes/latest").status_code == 204

    everything = client.get("/api/envelopes?archived=true").json()
    assert {e["balance_cents"] for e in everything} == {0}


def test_transfer_between_envelopes(client: TestClient) -> None:
    ids = setup_plan(client)

    moved = post(
        client,
        "/api/transfers",
        {"from_envelope_id": ids["reno"], "to_envelope_id": ids["phone"], "amount_cents": 5_000},
    )

    assert [e["balance_cents"] for e in moved] == [-5_000, 5_000]
    post(
        client,
        "/api/transfers",
        {"from_envelope_id": ids["reno"], "to_envelope_id": ids["reno"], "amount_cents": 1},
        422,
    )


def test_month_start_day_shifts_budget_months(client: TestClient) -> None:
    ids = setup_plan(client)
    response = client.patch("/api/household", json={"month_start_day": 10})
    assert response.json() == {"month_start_day": 10}
    assert client.patch("/api/household", json={"month_start_day": 29}).status_code == 422
    # Paid on 5 February: with months starting on the 10th that is still January.
    post(
        client,
        "/api/planned",
        {
            "envelope_id": ids["energy"],
            "direction": "out",
            "title": "Bill",
            "amount_cents": 10_000,
            "date": "2027-02-05",
        },
    )

    CLOCK["today"] = dt.date(2027, 2, 5)
    data = client.get("/api/projection?months=2").json()
    assert data["month_start_day"] == 10
    assert data["current_month"] == "2027-01-01"
    assert data["first_month"] == "2027-01-01"
    assert data["expenses"][0]["month"] == "2027-01-01"
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    post(client, "/api/closes", close_body(account, 0), 400)  # January runs until 9 February

    CLOCK["today"] = dt.date(2027, 2, 10)
    preview = client.get("/api/closes/preview?month=2027-01").json()
    assert [p["title"] for p in preview["planned_expenses"]] == ["Bill"]


def test_loan_envelope_is_paid_out_every_month(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    post(client, "/api/people", {"name": "A", "net_income_cents": 300_000, "save_bp": 10_000})
    loan = post(
        client,
        "/api/envelopes",
        {
            "name": "Home loan",
            "kind": "fixed_costs",
            "rule_mode": "fixed",
            "rule_value": 145_000,
            "spend_monthly": True,
        },
    )
    bad = {"name": "Trip", "kind": "savings_goal", "rule_mode": "remainder", "spend_monthly": True}
    assert client.post("/api/envelopes", json=bad).status_code == 422

    data = client.get("/api/projection?months=3").json()
    rows = [next(i for i in m["items"] if i["envelope_id"] == loan["id"]) for m in data["months"]]
    assert [r["allocated_cents"] for r in rows] == [145_000] * 3
    assert [r["balance_cents"] for r in rows] == [0, 0, 0]

    preview = client.get("/api/closes/preview?month=2027-01").json()
    assert preview["planned_expenses"] == [
        {
            "planned_item_id": None,
            "envelope_id": loan["id"],
            "title": "Home loan",
            "amount_cents": 145_000,
        }
    ]
    account = post(client, "/api/real-accounts", {"name": "Current"})["id"]
    spent = [{"envelope_id": loan["id"], "amount_cents": 145_000}]
    close = post(client, "/api/closes", close_body(account, 155_000, spent=spent))
    assert close["difference_cents"] == 0
    balances = {e["id"]: e["balance_cents"] for e in client.get("/api/envelopes").json()}
    assert balances[loan["id"]] == 0
