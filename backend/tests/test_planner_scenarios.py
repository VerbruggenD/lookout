# ruff: noqa: F811  (the imported client fixture is a parameter of every test)
"""Planner API scenarios against PostgreSQL: starting out, goals that end, month closes.

One person saves exactly EUR 1,000 a month. Today is 15 January 2027 unless a
test moves the clock; January can be closed from February on.
"""

import asyncio
import datetime as dt
from collections import defaultdict
from collections.abc import Iterator
from contextlib import contextmanager
from typing import Any

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app import engine as plan_engine
from app.models import Envelope, Household, MonthClose, Move
from tests.test_planner_api import (  # noqa: F401 - the client fixture is used by name
    AFTER_JANUARY,
    CLOCK,
    TEST_DATABASE_URL,
    client,
    post,
    pytestmark,
)

JANUARY = "2027-01-01"


# Bookkeeping checks -------------------------------------------------------------


async def _load() -> tuple[list[Envelope], list[Move], list[MonthClose], int]:
    assert TEST_DATABASE_URL is not None
    db = create_async_engine(TEST_DATABASE_URL, poolclass=NullPool)
    try:
        async with AsyncSession(db) as session:
            envelopes = list((await session.scalars(select(Envelope))).all())
            moves = list((await session.scalars(select(Move).order_by(Move.id))).all())
            closes = list(
                (await session.scalars(select(MonthClose).order_by(MonthClose.month))).all()
            )
            start_day = await session.scalar(select(Household.month_start_day)) or 1
    finally:
        await db.dispose()
    return envelopes, moves, closes, start_day


def audit() -> None:
    """Where money comes from and goes to, checked on the stored moves.

    Money enters only through the starting point (the buffer's opening balance)
    and changes only through month closes. Everything else is a transfer that
    takes from one envelope exactly what it gives another.
    """
    envelopes, moves, closes, start_day = asyncio.run(_load())
    buffer = next(e for e in envelopes if e.kind == "buffer")
    balance = {e.id: e.opening_balance_cents for e in envelopes}
    for move in moves:
        balance[move.envelope_id] += move.amount_cents

    # 1. No envelope but the buffer starts with money of its own.
    assert {
        e.name: e.opening_balance_cents
        for e in envelopes
        if e.kind != "buffer" and e.opening_balance_cents
    } == {}

    # 2. Transfers come in pairs that cancel out.
    pairs: dict[tuple[dt.date, str | None], list[int]] = defaultdict(list)
    for move in moves:
        if move.close_id is None:
            assert move.reason == "transfer"
            pairs[(move.date, move.note)].append(move.amount_cents)
    for key, amounts in pairs.items():
        assert sum(amounts) == 0, f"transfer {key} does not cancel out: {amounts}"

    # 3. Each close changes the total from the previous bank total to its own,
    #    and its rebalance moves are exactly the difference with the plan.
    previous = buffer.opening_balance_cents
    for close in closes:
        own = [m for m in moves if m.close_id == close.id]
        assert sum(m.amount_cents for m in own) == close.actual_total_cents - previous, close.month
        rebalance = sum(m.amount_cents for m in own if m.reason == "rebalance")
        assert rebalance == close.actual_total_cents - close.planned_total_cents, close.month
        previous = close.actual_total_cents

    # 4. So the total now is the starting point or the latest bank total.
    assert sum(balance.values()) == previous

    # 5. Archived envelopes hold nothing; their money went somewhere.
    assert {e.name: balance[e.id] for e in envelopes if e.is_archived and balance[e.id]} == {}

    # 6. Goals and purchases whose month is closed are closed too.
    last = closes[-1].month if closes else None
    for e in envelopes:
        if (
            last is None
            or e.target_date is None
            or e.kind not in ("savings_goal", "one_time_purchase")
        ):
            continue
        if plan_engine.period_of(e.target_date, start_day) <= last:
            assert e.is_archived, f"{e.name} reached its month but is still open"


@pytest.fixture(autouse=True)
def _audit_every_scenario(client: TestClient) -> Iterator[None]:
    yield
    audit()


@contextmanager
def flow(client: TestClient, expected: dict[str, int], *, total_change: int = 0) -> Iterator[None]:
    """Assert exactly which envelopes gain or lose how much during the block.

    ``total_change`` must stay 0 except for the starting point and month closes.
    """
    before = balances(client, archived=True)
    yield
    after = balances(client, archived=True)
    changes = {
        name: after.get(name, 0) - before.get(name, 0)
        for name in before.keys() | after.keys()
        if after.get(name, 0) != before.get(name, 0)
    }
    assert changes == {k: v for k, v in expected.items() if v}
    assert sum(changes.values()) == total_change


def saver(client: TestClient) -> None:
    post(client, "/api/people", {"name": "A", "net_income_cents": 100_000, "save_bp": 10_000})


def envelope(client: TestClient, code: int = 201, **body: Any) -> Any:
    return post(client, "/api/envelopes", {"rule_mode": "fixed", "rule_value": 0, **body}, code)


def buffer_id(client: TestClient) -> int:
    return next(e["id"] for e in client.get("/api/envelopes").json() if e["kind"] == "buffer")


def balances(client: TestClient, archived: bool = False) -> dict[str, int]:
    url = "/api/envelopes?archived=true" if archived else "/api/envelopes"
    return {e["name"]: e["balance_cents"] for e in client.get(url).json()}


def start(client: TestClient, bank: int) -> None:
    """The Starting point panel: today's bank total, before anything sits in envelopes."""
    response = client.patch(
        f"/api/envelopes/{buffer_id(client)}", json={"opening_balance_cents": bank}
    )
    assert response.status_code == 200, response.text


def total(client: TestClient) -> int:
    return sum(balances(client, archived=True).values())


def account(client: TestClient, name: str = "Current") -> int:
    return post(client, "/api/real-accounts", {"name": name})["id"]


def close(client: TestClient, bank: int, code: int = 201, **extra: Any) -> Any:
    body = {
        "month": JANUARY,
        "balances": [{"real_account_id": extra.pop("account_id"), "balance_cents": bank}],
        **extra,
    }
    return post(client, "/api/closes", body, code)


def projection(client: TestClient, months: int = 6) -> Any:
    response = client.get(f"/api/projection?months={months}")
    assert response.status_code == 200, response.text
    return response.json()


def month(data: Any, iso: str) -> dict[int, dict[str, Any]]:
    found = next(m for m in data["months"] if m["month"] == iso)
    return {i["envelope_id"]: i for i in found["items"]}


# Money already saved ----------------------------------------------------------


def test_a_goal_can_hold_money_already_saved_without_saving_more(client: TestClient) -> None:
    saver(client)
    start(client, 1_000_000)
    car = envelope(client, name="Car", kind="savings_goal", from_buffer_cents=500_000)

    assert car["rule_value"] == 0
    assert car["balance_cents"] == 500_000
    assert balances(client) == {"Car": 500_000, "Buffer": 500_000}
    assert total(client) == 1_000_000
    data = projection(client)
    for m in data["months"]:
        item = next(i for i in m["items"] if i["envelope_id"] == car["id"])
        assert item["allocated_cents"] == 0
        assert item["shortfall_cents"] == 0
        assert item["balance_cents"] == 500_000


def test_a_purchase_already_paid_for_needs_no_monthly_amount(client: TestClient) -> None:
    saver(client)
    start(client, 90_000)
    phone = envelope(
        client,
        name="Phone",
        kind="one_time_purchase",
        target_cents=90_000,
        target_date="2027-03-20",
        from_buffer_cents=90_000,
    )
    assert phone["balance_cents"] == 90_000
    assert balances(client) == {"Phone": 90_000, "Buffer": 0}


def test_fixed_costs_still_need_a_monthly_amount(client: TestClient) -> None:
    envelope(client, 422, name="Energy", kind="fixed_costs")
    envelope(client, 422, name="Energy", kind="fixed_costs", rule_value=-1)


def test_rule_validation(client: TestClient) -> None:
    envelope(client, 422, name="X", kind="savings_goal", rule_mode="percent", rule_value=0)
    envelope(client, 422, name="X", kind="savings_goal", rule_mode="percent", rule_value=10_001)
    envelope(client, 422, name="X", kind="one_time_purchase", rule_value=100)  # no target/date
    envelope(
        client,
        422,
        name="X",
        kind="one_time_purchase",
        rule_mode="remainder",
        target_cents=100,
        target_date="2027-05-01",
    )
    envelope(client, 422, name="X", kind="fixed_costs", rule_mode="percent", rule_value=100)
    envelope(client, 422, name="X", kind="savings_goal", spend_monthly=True)
    envelope(client, 422, name="X", kind="buffer")
    envelope(client, 422, name="  ", kind="savings_goal")
    envelope(client, 201, name="X", kind="savings_goal", rule_mode="percent", rule_value=10_000)


def test_paid_every_month_only_for_fixed_costs_when_editing(client: TestClient) -> None:
    goal = envelope(client, name="Vacation", kind="savings_goal")
    response = client.patch(f"/api/envelopes/{goal['id']}", json={"spend_monthly": True})
    assert response.status_code == 400


def test_a_goal_can_be_edited_down_to_no_monthly_amount(client: TestClient) -> None:
    goal = envelope(client, name="Vacation", kind="savings_goal", rule_value=20_000)
    response = client.patch(f"/api/envelopes/{goal['id']}", json={"rule_value": 0})
    assert response.status_code == 200, response.text
    assert response.json()["rule_value"] == 0


# Starting point -----------------------------------------------------------------


def test_starting_point_puts_the_rest_of_the_bank_in_the_buffer(client: TestClient) -> None:
    saver(client)
    envelope(client, name="Car", kind="savings_goal", from_buffer_cents=300_000)
    buffer = buffer_id(client)
    assert balances(client) == {"Car": 300_000, "Buffer": -300_000}

    # The Starting point panel: EUR 10,000 in the bank. The car's EUR 3,000 already
    # came out of the buffer, so the buffer's opening balance is the full 10,000.
    response = client.patch(f"/api/envelopes/{buffer}", json={"opening_balance_cents": 1_000_000})
    assert response.status_code == 200
    assert balances(client) == {"Car": 300_000, "Buffer": 700_000}

    CLOCK["today"] = AFTER_JANUARY
    bank = account(client)
    preview = client.get("/api/closes/preview?month=2027-01").json()
    starts = {e["envelope_id"]: e["start_cents"] for e in preview["envelopes"]}
    assert starts[buffer] == 700_000
    # January saved EUR 1,000 more and nothing was spent: no difference at all.
    created = close(client, 1_100_000, account_id=bank)
    assert created["planned_total_cents"] == 1_100_000
    assert created["actual_total_cents"] == 1_100_000


def test_the_buffer_only_takes_a_name_colour_and_starting_amount(client: TestClient) -> None:
    buffer = buffer_id(client)
    assert client.patch(f"/api/envelopes/{buffer}", json={"rule_value": 5}).status_code == 400
    assert client.patch(f"/api/envelopes/{buffer}", json={"name": "Spare"}).status_code == 200
    assert client.delete(f"/api/envelopes/{buffer}").status_code == 400


# Goals that end ---------------------------------------------------------------


def vacation_in_january(client: TestClient, **extra: Any) -> int:
    start(client, 50_000)
    return envelope(
        client,
        name="Vacation",
        kind="savings_goal",
        rule_value=20_000,
        from_buffer_cents=50_000,
        target_date="2027-01-20",
        **extra,
    )["id"]


def test_a_goal_disappears_from_the_projection_after_its_month(client: TestClient) -> None:
    saver(client)
    vacation = vacation_in_january(client)

    data = projection(client)
    january = month(data, JANUARY)[vacation]
    assert january["allocated_cents"] == 20_000
    assert january["spent_cents"] == 70_000
    assert january["balance_cents"] == 0
    for m in data["months"][1:]:
        assert vacation not in {i["envelope_id"] for i in m["items"]}
    # The money it no longer takes goes to the buffer.
    assert month(data, "2027-02-01")[buffer_id(client)]["allocated_cents"] == 100_000


def test_milestones_after_the_goal_month_are_still_listed(client: TestClient) -> None:
    saver(client)
    vacation = vacation_in_january(client)
    post(
        client,
        "/api/milestones",
        {"envelope_id": vacation, "title": "Deposit", "date": "2027-01-10", "amount_cents": 60_000},
    )
    data = projection(client)
    assert [m["status"] for m in data["milestones"]] == ["reached"]


def test_closing_the_goal_month_spends_it_and_hides_the_envelope(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    vacation = vacation_in_january(client)
    bank = account(client)

    preview = client.get("/api/closes/preview?month=2027-01").json()
    offered = [p for p in preview["planned_expenses"] if p["envelope_id"] == vacation]
    assert offered == [
        {
            "planned_item_id": None,
            "envelope_id": vacation,
            "title": "Vacation",
            "amount_cents": 70_000,
        }
    ]

    # The trip cost EUR 600 of the EUR 700 saved: EUR 100 goes back to the buffer.
    spent = [{"envelope_id": vacation, "amount_cents": 60_000}]
    created = close(client, 90_000, account_id=bank, spent=spent)
    assert created["actual_total_cents"] == created["planned_total_cents"] == 90_000

    assert "Vacation" not in balances(client)
    assert balances(client)["Buffer"] == 90_000
    archived = {e["id"]: e for e in client.get("/api/envelopes?archived=true").json()}
    assert archived[vacation]["is_archived"] is True
    assert archived[vacation]["balance_cents"] == 0

    data = projection(client)
    assert [e["id"] for e in data["past_envelopes"]] == [vacation]
    assert month(data, JANUARY)[vacation]["spent_cents"] == 60_000
    assert all(
        vacation not in {i["envelope_id"] for i in m["items"]}
        for m in data["months"]
        if not m["actual"]
    )


def test_a_goal_that_cost_more_takes_the_difference_from_the_buffer(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    vacation = vacation_in_january(client)
    bank = account(client)

    close(
        client, 65_000, account_id=bank, spent=[{"envelope_id": vacation, "amount_cents": 85_000}]
    )

    assert balances(client)["Buffer"] == 65_000
    assert balances(client, archived=True)["Vacation"] == 0


def test_undoing_the_close_brings_the_goal_back(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    vacation = vacation_in_january(client)
    bank = account(client)
    close(
        client, 90_000, account_id=bank, spent=[{"envelope_id": vacation, "amount_cents": 60_000}]
    )

    assert client.delete("/api/closes/latest").status_code == 204

    assert balances(client) == {"Vacation": 50_000, "Buffer": 0}
    restored = next(e for e in client.get("/api/envelopes").json() if e["id"] == vacation)
    assert restored["is_archived"] is False


def test_closing_a_purchase_month_returns_the_leftover(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 90_000)
    phone = envelope(
        client,
        name="Phone",
        kind="one_time_purchase",
        target_cents=90_000,
        target_date="2027-01-20",
        from_buffer_cents=90_000,
    )["id"]
    buy = post(
        client,
        "/api/planned",
        {
            "envelope_id": phone,
            "direction": "out",
            "title": "Buy Phone",
            "amount_cents": 90_000,
            "date": "2027-01-20",
        },
    )
    bank = account(client)

    preview = client.get("/api/closes/preview?month=2027-01").json()
    assert [p["planned_item_id"] for p in preview["planned_expenses"]] == [buy["id"]]

    spent = [{"envelope_id": phone, "amount_cents": 80_000, "planned_item_id": buy["id"]}]
    close(client, 110_000, account_id=bank, spent=spent)

    assert balances(client) == {"Buffer": 110_000}
    assert balances(client, archived=True)["Phone"] == 0


def test_a_goal_due_later_is_not_finished_by_an_earlier_close(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    envelope(
        client, name="Vacation", kind="savings_goal", rule_value=20_000, target_date="2027-07-01"
    )
    bank = account(client)
    close(client, 100_000, account_id=bank)
    assert balances(client) == {"Vacation": 20_000, "Buffer": 80_000}


def test_a_goal_with_a_planned_booking_offers_only_the_rest(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    vacation = vacation_in_january(client)
    post(
        client,
        "/api/planned",
        {
            "envelope_id": vacation,
            "direction": "out",
            "title": "Flights",
            "amount_cents": 30_000,
            "date": "2027-01-05",
        },
    )
    preview = client.get("/api/closes/preview?month=2027-01").json()
    amounts = {p["title"]: p["amount_cents"] for p in preview["planned_expenses"]}
    assert amounts == {"Vacation": 40_000, "Flights": 30_000}


# Month close rules ----------------------------------------------------------


def test_close_validation(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    energy = envelope(client, name="Energy", kind="fixed_costs", rule_value=20_000)["id"]
    trip = envelope(client, name="Trip", kind="savings_goal", rule_mode="remainder")["id"]
    bank = account(client)
    other = account(client, "Savings")

    def body(**extra: Any) -> dict[str, Any]:
        return {
            "month": JANUARY,
            "balances": [{"real_account_id": bank, "balance_cents": 100_000}],
            **extra,
        }

    post(client, "/api/closes", body(balances=[]), 422)
    post(
        client,
        "/api/closes",
        body(
            balances=[
                {"real_account_id": bank, "balance_cents": 1},
                {"real_account_id": bank, "balance_cents": 1},
            ]
        ),
        400,
    )
    post(
        client,
        "/api/closes",
        body(balances=[{"real_account_id": 999_999, "balance_cents": 1}]),
        400,
    )
    post(client, "/api/closes", body(spent=[{"envelope_id": 999_999, "amount_cents": 1}]), 400)
    post(
        client,
        "/api/closes",
        body(spent=[{"envelope_id": trip, "amount_cents": 1, "planned_item_id": 999_999}]),
        400,
    )
    post(client, "/api/closes", body(spent=[{"envelope_id": trip, "amount_cents": 0}]), 422)
    post(client, "/api/closes", {**body(), "month": "2027-01-15"}, 400)
    # EUR 400 missing: too much for the buffer alone, and must be spread exactly.
    short = {"real_account_id": bank, "balance_cents": 60_000}
    post(client, "/api/closes", body(balances=[short]), 400)
    post(
        client,
        "/api/closes",
        body(balances=[short], adjustments=[{"envelope_id": trip, "amount_cents": -30_000}]),
        400,
    )
    post(
        client,
        "/api/closes",
        body(balances=[short], adjustments=[{"envelope_id": energy, "amount_cents": -40_000}]),
        400,
    )
    post(
        client,
        "/api/closes",
        body(balances=[short], adjustments=[{"envelope_id": trip, "amount_cents": -40_000}]),
    )
    post(client, "/api/closes", body(), 400)  # January is already closed
    assert other


def test_a_small_difference_either_way_goes_to_the_buffer(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    bank = account(client)
    close(client, 100_000 - 5_000, account_id=bank)  # exactly EUR 50 less
    assert balances(client)["Buffer"] == 95_000


def test_several_bank_accounts_add_up(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    first, second = account(client), account(client, "Savings")
    created = post(
        client,
        "/api/closes",
        {
            "month": JANUARY,
            "balances": [
                {"real_account_id": first, "balance_cents": 30_000},
                {"real_account_id": second, "balance_cents": 70_000},
            ],
        },
    )
    assert created["actual_total_cents"] == 100_000
    assert {b["balance_cents"] for b in created["balances"]} == {30_000, 70_000}


def test_undo_without_a_close_is_not_found(client: TestClient) -> None:
    assert client.delete("/api/closes/latest").status_code == 404


def test_only_the_latest_close_is_undone_and_months_reopen_in_order(client: TestClient) -> None:
    CLOCK["today"] = dt.date(2027, 3, 15)
    saver(client)
    bank = account(client)
    close(client, 100_000, account_id=bank)
    post(
        client,
        "/api/closes",
        {"month": "2027-02-01", "balances": [{"real_account_id": bank, "balance_cents": 200_000}]},
    )
    assert client.delete("/api/closes/latest").status_code == 204
    assert [c["month"] for c in client.get("/api/closes").json()] == [JANUARY]
    assert projection(client)["first_month"] == "2027-02-01"


def test_with_months_starting_on_the_10th_january_closes_on_10_february(client: TestClient) -> None:
    saver(client)
    client.patch("/api/household", json={"month_start_day": 10})
    bank = account(client)
    CLOCK["today"] = dt.date(2027, 2, 9)
    close(client, 100_000, 400, account_id=bank)
    CLOCK["today"] = dt.date(2027, 2, 10)
    close(client, 100_000, account_id=bank)


def test_month_start_day_limits(client: TestClient) -> None:
    for day, code in ((0, 422), (1, 200), (28, 200), (29, 422)):
        assert client.patch("/api/household", json={"month_start_day": day}).status_code == code
    assert client.get("/api/household").json() == {"month_start_day": 28}


def test_projection_reports_the_budget_month_of_today(client: TestClient) -> None:
    client.patch("/api/household", json={"month_start_day": 10})
    CLOCK["today"] = dt.date(2027, 1, 5)
    data = projection(client)
    assert data["current_month"] == "2026-12-01"
    assert data["first_month"] == "2026-12-01"


# Deleting and moving money ------------------------------------------------------


def test_an_empty_envelope_without_history_is_deleted_for_good(client: TestClient) -> None:
    goal = envelope(client, name="Idea", kind="savings_goal")["id"]
    assert client.delete(f"/api/envelopes/{goal}").status_code == 204
    assert goal not in {e["id"] for e in client.get("/api/envelopes?archived=true").json()}


def test_deleting_an_envelope_with_money_returns_it_to_the_buffer(client: TestClient) -> None:
    start(client, 100_000)
    goal = envelope(client, name="Idea", kind="savings_goal", from_buffer_cents=10_000)["id"]
    assert balances(client)["Buffer"] == 90_000
    assert client.delete(f"/api/envelopes/{goal}").status_code == 204
    assert balances(client) == {"Buffer": 100_000}
    assert balances(client, archived=True)["Idea"] == 0


def test_transfers_need_two_active_envelopes(client: TestClient) -> None:
    start(client, 10_000)
    a = envelope(client, name="A", kind="savings_goal", from_buffer_cents=10_000)["id"]
    b = envelope(client, name="B", kind="savings_goal")["id"]
    moved = post(
        client,
        "/api/transfers",
        {"from_envelope_id": a, "to_envelope_id": b, "amount_cents": 4_000},
    )
    assert [e["balance_cents"] for e in moved] == [6_000, 4_000]
    # A has history now, so deleting archives it and its EUR 60 moves to the buffer.
    assert client.delete(f"/api/envelopes/{a}").status_code == 204
    assert balances(client)["Buffer"] == 6_000
    post(
        client,
        "/api/transfers",
        {"from_envelope_id": a, "to_envelope_id": b, "amount_cents": 1},
        404,
    )
    post(
        client,
        "/api/transfers",
        {"from_envelope_id": b, "to_envelope_id": b, "amount_cents": 1},
        422,
    )
    post(
        client,
        "/api/transfers",
        {"from_envelope_id": b, "to_envelope_id": a, "amount_cents": 0},
        422,
    )


# People and planned items ---------------------------------------------------


def test_people_validation(client: TestClient) -> None:
    post(client, "/api/people", {"name": "A", "net_income_cents": 100_000, "save_bp": 10_001}, 422)
    post(client, "/api/people", {"name": "A", "net_income_cents": -1, "save_bp": 5_000}, 422)
    post(client, "/api/people", {"name": "", "net_income_cents": 1, "save_bp": 5_000}, 422)
    person = post(client, "/api/people", {"name": "A", "net_income_cents": 0, "save_bp": 0})
    assert projection(client)["monthly_savings_cents"] == 0
    assert client.delete(f"/api/people/{person['id']}").status_code == 204


def test_planned_item_validation(client: TestClient) -> None:
    goal = envelope(client, name="Trip", kind="savings_goal")["id"]
    base = {"title": "Bill", "amount_cents": 1_000, "date": "2027-03-01"}
    post(client, "/api/planned", {**base, "direction": "out"}, 422)  # an expense needs an envelope
    post(
        client,
        "/api/planned",
        {**base, "direction": "out", "envelope_id": goal, "end_date": "2027-02-01"},
        422,
    )
    post(
        client,
        "/api/planned",
        {**base, "direction": "out", "envelope_id": goal, "amount_cents": 0},
        422,
    )
    post(client, "/api/planned", {**base, "direction": "in"})  # an income may go to the waterfall


def test_a_one_time_income_for_the_waterfall_is_split_like_savings(client: TestClient) -> None:
    saver(client)
    trip = envelope(
        client, name="Trip", kind="savings_goal", rule_mode="percent", rule_value=5_000
    )["id"]
    post(
        client,
        "/api/planned",
        {"direction": "in", "title": "Bonus", "amount_cents": 50_000, "date": "2027-01-25"},
    )
    january = month(projection(client), JANUARY)
    assert january[trip]["allocated_cents"] == 75_000


# The total only changes through the starting point and month closes ---------


def test_nothing_but_the_starting_point_and_closes_changes_the_total(client: TestClient) -> None:
    """Creating, editing, moving, reordering and deleting envelopes keeps the total."""
    saver(client)
    start(client, 1_000_000)
    assert total(client) == 1_000_000

    car = envelope(client, name="Car", kind="savings_goal", from_buffer_cents=250_000)["id"]
    assert total(client) == 1_000_000
    loan = envelope(
        client, name="Loan", kind="fixed_costs", rule_value=145_000, spend_monthly=True
    )["id"]
    energy = envelope(
        client, name="Energy", kind="fixed_costs", rule_value=11_000, from_buffer_cents=40_000
    )["id"]
    phone = envelope(
        client,
        name="Phone",
        kind="one_time_purchase",
        target_cents=90_000,
        target_date="2027-06-01",
        from_buffer_cents=90_000,
    )["id"]
    assert total(client) == 1_000_000
    assert balances(client)["Buffer"] == 1_000_000 - 250_000 - 40_000 - 90_000

    client.patch(f"/api/envelopes/{car}", json={"rule_value": 10_000, "name": "New car"})
    client.put("/api/envelopes/order", json=[phone, car, energy, loan])
    post(
        client,
        "/api/transfers",
        {"from_envelope_id": car, "to_envelope_id": phone, "amount_cents": 5_000},
    )
    post(
        client,
        "/api/milestones",
        {"envelope_id": car, "title": "Half", "date": "2027-09-01", "amount_cents": 100_000},
    )
    post(
        client,
        "/api/planned",
        {
            "envelope_id": energy,
            "direction": "out",
            "title": "Bill",
            "amount_cents": 120_000,
            "date": "2027-06-15",
            "repeat": "yearly",
        },
    )
    assert total(client) == 1_000_000

    for envelope_id in (car, energy, phone, loan):
        assert client.delete(f"/api/envelopes/{envelope_id}").status_code == 204
        assert total(client) == 1_000_000
    assert balances(client) == {"Buffer": 1_000_000}


def test_a_starting_amount_cannot_be_typed_over(client: TestClient) -> None:
    start(client, 100_000)
    car = envelope(client, name="Car", kind="savings_goal", from_buffer_cents=50_000)["id"]
    response = client.patch(f"/api/envelopes/{car}", json={"opening_balance_cents": 80_000})
    assert response.status_code == 400
    assert "transfer" in response.json()["detail"]
    assert total(client) == 100_000


def test_already_saved_cannot_be_negative(client: TestClient) -> None:
    envelope(client, 422, name="Car", kind="savings_goal", from_buffer_cents=-1)


def test_already_saved_can_be_more_than_the_buffer_holds(client: TestClient) -> None:
    """Before the starting point is set the buffer goes negative; the total stays."""
    envelope(client, name="Car", kind="savings_goal", from_buffer_cents=50_000)
    assert balances(client) == {"Car": 50_000, "Buffer": -50_000}
    assert total(client) == 0


def test_the_starting_point_is_fixed_after_the_first_close(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 100_000)
    start(client, 120_000)  # can be set again before the first close
    bank = account(client)
    close(client, 220_000, account_id=bank)
    response = client.patch(
        f"/api/envelopes/{buffer_id(client)}", json={"opening_balance_cents": 0}
    )
    assert response.status_code == 400
    assert (
        client.patch(f"/api/envelopes/{buffer_id(client)}", json={"name": "Spare"}).status_code
        == 200
    )


def test_a_close_moves_the_total_to_the_bank_total(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 500_000)
    envelope(client, name="Car", kind="savings_goal", rule_value=20_000, from_buffer_cents=100_000)
    bank = account(client)
    close(client, 600_000 - 3_000, account_id=bank)  # EUR 30 less than planned
    assert total(client) == 597_000


# Money flows, action by action ----------------------------------------------


def test_money_flow_of_a_whole_year_start(client: TestClient) -> None:
    """Follow every euro from the starting point through two closes."""
    saver(client)
    with flow(client, {"Buffer": 1_000_000}, total_change=1_000_000):
        start(client, 1_000_000)

    with flow(client, {"Buffer": -300_000, "Car": 300_000}):
        car = envelope(
            client, name="Car", kind="savings_goal", rule_value=20_000, from_buffer_cents=300_000
        )["id"]
    with flow(client, {}):
        loan = envelope(
            client, name="Loan", kind="fixed_costs", rule_value=40_000, spend_monthly=True
        )["id"]
    with flow(client, {"Buffer": -60_000, "Trip": 60_000}):
        trip = envelope(
            client,
            name="Trip",
            kind="savings_goal",
            rule_value=10_000,
            target_date="2027-02-15",
            from_buffer_cents=60_000,
        )["id"]
    with flow(client, {"Car": -5_000, "Trip": 5_000}):
        post(
            client,
            "/api/transfers",
            {"from_envelope_id": car, "to_envelope_id": trip, "amount_cents": 5_000},
        )
    with flow(client, {}):
        client.patch(f"/api/envelopes/{car}", json={"rule_value": 30_000})
        client.patch(f"/api/envelopes/{car}", json={"rule_value": 20_000})
        client.put("/api/envelopes/order", json=[trip, car, loan])

    # January: EUR 1,000 saved -> loan 400 (paid out), trip 100, car 200, buffer 300.
    # The bank shows EUR 20 less than planned: the buffer takes it.
    CLOCK["today"] = AFTER_JANUARY
    bank = account(client)
    with flow(
        client, {"Trip": 10_000, "Car": 20_000, "Buffer": 30_000 - 2_000}, total_change=58_000
    ):
        close(
            client,
            1_000_000 + 60_000 - 2_000,
            account_id=bank,
            spent=[{"envelope_id": loan, "amount_cents": 40_000}],
        )

    # February: the trip month. It holds 650 + 100 (January) + 100 (February) = 850,
    # is offered at that, and cost EUR 700: EUR 150 goes back to the buffer and the
    # trip closes. Bank: 10,580 + 1,000 saved - 400 loan - 700 trip = 10,480.
    CLOCK["today"] = dt.date(2027, 3, 15)
    preview = client.get("/api/closes/preview?month=2027-02").json()
    assert {p["title"]: p["amount_cents"] for p in preview["planned_expenses"]} == {
        "Loan": 40_000,
        "Trip": 85_000,
    }
    with flow(
        client, {"Trip": -75_000, "Car": 20_000, "Buffer": 30_000 + 15_000}, total_change=-10_000
    ):
        post(
            client,
            "/api/closes",
            {
                "month": "2027-02-01",
                "balances": [{"real_account_id": bank, "balance_cents": 1_048_000}],
                "spent": [
                    {"envelope_id": loan, "amount_cents": 40_000},
                    {"envelope_id": trip, "amount_cents": 70_000},
                ],
            },
        )
    assert "Trip" not in balances(client)
    assert balances(client, archived=True)["Trip"] == 0

    # Undoing February puts every euro back where it was, trip included.
    with flow(client, {"Trip": 75_000, "Car": -20_000, "Buffer": -45_000}, total_change=10_000):
        assert client.delete("/api/closes/latest").status_code == 204
    assert balances(client)["Trip"] == 75_000


def test_money_flow_of_deleting(client: TestClient) -> None:
    start(client, 100_000)
    with flow(client, {"Buffer": -40_000, "Car": 40_000}):
        car = envelope(client, name="Car", kind="savings_goal", from_buffer_cents=40_000)["id"]
    with flow(client, {"Buffer": 40_000, "Car": -40_000}):
        client.delete(f"/api/envelopes/{car}")
    with flow(client, {}):
        empty = envelope(client, name="Empty", kind="savings_goal")["id"]
        client.delete(f"/api/envelopes/{empty}")


def test_money_flow_of_a_purchase(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 50_000)
    with flow(client, {"Buffer": -50_000, "Phone": 50_000}):
        phone = envelope(
            client,
            name="Phone",
            kind="one_time_purchase",
            rule_value=40_000,
            target_cents=90_000,
            target_date="2027-01-20",
            from_buffer_cents=50_000,
        )["id"]
    buy = post(
        client,
        "/api/planned",
        {
            "envelope_id": phone,
            "direction": "out",
            "title": "Buy Phone",
            "amount_cents": 90_000,
            "date": "2027-01-20",
        },
    )
    bank = account(client)
    # January: phone gets 400 (now 900) and costs 850, buffer gets 600 + the 50 left.
    with flow(client, {"Phone": -50_000, "Buffer": 60_000 + 5_000}, total_change=15_000):
        close(
            client,
            65_000,
            account_id=bank,
            spent=[{"envelope_id": phone, "amount_cents": 85_000, "planned_item_id": buy["id"]}],
        )


def test_money_flow_when_the_bank_differs_a_lot(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 200_000)
    envelope(client, name="Energy", kind="fixed_costs", rule_value=10_000)
    a = envelope(client, name="A", kind="savings_goal", rule_mode="remainder")["id"]
    b = envelope(client, name="B", kind="savings_goal", rule_mode="remainder")["id"]
    bank = account(client)
    # Planned: 2,000 + 1,000 saved = 3,000. The bank shows 2,500: EUR 500 spread over A and B.
    with flow(
        client, {"Energy": 10_000, "A": 45_000 - 30_000, "B": 45_000 - 20_000}, total_change=50_000
    ):
        close(
            client,
            250_000,
            account_id=bank,
            adjustments=[
                {"envelope_id": a, "amount_cents": -30_000},
                {"envelope_id": b, "amount_cents": -20_000},
            ],
        )


# Start dates --------------------------------------------------------------------


def test_an_envelope_with_a_start_date_waits_and_moves_no_money(client: TestClient) -> None:
    saver(client)
    with flow(client, {}):
        trip = envelope(
            client,
            name="Trip",
            kind="savings_goal",
            rule_value=25_000,
            start_date="2027-03-20",
            target_date="2027-05-15",
        )
    assert trip["start_date"] == "2027-03-20"
    data = projection(client)
    allocated = {
        m["month"]: month(data, m["month"])[trip["id"]]["allocated_cents"]
        for m in data["months"]
        if trip["id"] in month(data, m["month"])
    }
    assert allocated == {
        "2027-01-01": 0,
        "2027-02-01": 0,
        "2027-03-01": 25_000,
        "2027-04-01": 25_000,
        "2027-05-01": 25_000,
    }


def test_a_start_date_follows_our_month(client: TestClient) -> None:
    saver(client)
    client.patch("/api/household", json={"month_start_day": 10})
    goal = envelope(
        client, name="Car", kind="savings_goal", rule_value=10_000, start_date="2027-03-05"
    )["id"]
    data = projection(client)
    first = next(
        m["month"] for m in data["months"] if month(data, m["month"])[goal]["allocated_cents"]
    )
    assert first == "2027-02-01"  # 5 March belongs to February (10 Feb - 9 Mar)


def test_a_start_date_can_be_changed_and_cleared(client: TestClient) -> None:
    saver(client)
    goal = envelope(client, name="Car", kind="savings_goal", rule_value=10_000)["id"]
    response = client.patch(f"/api/envelopes/{goal}", json={"start_date": "2027-06-01"})
    assert response.json()["start_date"] == "2027-06-01"
    assert month(projection(client), JANUARY)[goal]["allocated_cents"] == 0
    response = client.patch(f"/api/envelopes/{goal}", json={"start_date": None})
    assert response.json()["start_date"] is None
    assert month(projection(client), JANUARY)[goal]["allocated_cents"] == 10_000


def test_a_start_date_must_come_before_the_goal_date(client: TestClient) -> None:
    envelope(
        client,
        422,
        name="Trip",
        kind="savings_goal",
        start_date="2027-08-01",
        target_date="2027-07-01",
    )
    trip = envelope(client, name="Trip", kind="savings_goal", target_date="2027-07-01")["id"]
    response = client.patch(f"/api/envelopes/{trip}", json={"start_date": "2027-08-01"})
    assert response.status_code == 400
    envelope(
        client,
        name="Same day",
        kind="savings_goal",
        start_date="2027-07-01",
        target_date="2027-07-01",
    )


def test_a_closed_month_before_the_start_gives_the_envelope_nothing(client: TestClient) -> None:
    CLOCK["today"] = AFTER_JANUARY
    saver(client)
    start(client, 50_000)
    with flow(client, {"Buffer": -20_000, "Later": 20_000}):
        envelope(
            client,
            name="Later",
            kind="savings_goal",
            rule_value=30_000,
            start_date="2027-02-01",
            from_buffer_cents=20_000,
        )
    bank = account(client)
    with flow(client, {"Buffer": 100_000}, total_change=100_000):
        close(client, 150_000, account_id=bank)


# A purchase's own expense follows its price -------------------------------------


def purchase_like_the_dialog(client: TestClient, name: str, price: int, day: str) -> int:
    phone = envelope(
        client,
        name=name,
        kind="one_time_purchase",
        target_cents=price,
        target_date=day,
        from_buffer_cents=price,
    )["id"]
    post(
        client,
        "/api/milestones",
        {"envelope_id": phone, "title": f"Buy {name}", "date": day, "amount_cents": price},
    )
    post(
        client,
        "/api/planned",
        {
            "envelope_id": phone,
            "direction": "out",
            "title": f"Buy {name}",
            "amount_cents": price,
            "date": day,
        },
    )
    return phone


def test_changing_a_purchase_price_changes_its_expense_and_milestone(client: TestClient) -> None:
    saver(client)
    start(client, 200_000)
    trip = purchase_like_the_dialog(client, "Vacation", 112_500, "2027-01-30")
    other = post(
        client,
        "/api/planned",
        {
            "envelope_id": trip,
            "direction": "out",
            "title": "Insurance",
            "amount_cents": 4_000,
            "date": "2027-01-05",
        },
    )["id"]
    with flow(client, {"Vacation": -32_500, "Buffer": 32_500}):
        post(
            client,
            "/api/transfers",
            {"from_envelope_id": trip, "to_envelope_id": buffer_id(client), "amount_cents": 32_500},
        )

    response = client.patch(
        f"/api/envelopes/{trip}", json={"target_cents": 80_000, "name": "Vacation december"}
    )
    assert response.status_code == 200, response.text

    planned = {p["id"]: p for p in client.get("/api/planned").json()}
    buy = next(p for p in planned.values() if p["id"] != other)
    assert (buy["title"], buy["amount_cents"], buy["date"]) == (
        "Buy Vacation december",
        80_000,
        "2027-01-30",
    )
    assert planned[other]["amount_cents"] == 4_000  # not the purchase: left alone
    milestone = client.get("/api/milestones").json()[0]
    assert (milestone["title"], milestone["amount_cents"]) == ("Buy Vacation december", 80_000)

    # The purchase month pays EUR 800 + 40 from EUR 800: only the insurance is short.
    january = month(projection(client), JANUARY)[trip]
    assert january["spent_cents"] == 84_000
    assert january["balance_cents"] == -4_000


def test_moving_a_purchase_date_moves_its_expense(client: TestClient) -> None:
    saver(client)
    start(client, 100_000)
    phone = purchase_like_the_dialog(client, "Phone", 90_000, "2027-03-20")
    client.patch(f"/api/envelopes/{phone}", json={"target_date": "2027-05-02"})
    assert client.get("/api/planned").json()[0]["date"] == "2027-05-02"
    assert client.get("/api/milestones").json()[0]["date"] == "2027-05-02"


def test_editing_other_fields_of_a_purchase_leaves_its_rows(client: TestClient) -> None:
    saver(client)
    start(client, 100_000)
    phone = purchase_like_the_dialog(client, "Phone", 90_000, "2027-03-20")
    client.patch(f"/api/envelopes/{phone}", json={"rule_value": 10_000, "color": "#123456"})
    assert client.get("/api/planned").json()[0]["amount_cents"] == 90_000
    assert client.get("/api/planned").json()[0]["title"] == "Buy Phone"


def test_a_hand_edited_expense_title_is_kept(client: TestClient) -> None:
    saver(client)
    start(client, 100_000)
    phone = purchase_like_the_dialog(client, "Phone", 90_000, "2027-03-20")
    item = client.get("/api/planned").json()[0]
    client.patch(f"/api/planned/{item['id']}", json={"title": "New phone for B"})
    client.patch(f"/api/envelopes/{phone}", json={"target_cents": 70_000, "name": "Gift"})
    item = client.get("/api/planned").json()[0]
    assert (item["title"], item["amount_cents"]) == ("New phone for B", 70_000)
