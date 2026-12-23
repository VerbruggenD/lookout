"""Unit tests for the pure monthly envelope engine."""

from dataclasses import replace
from datetime import date

from app.engine import (
    Direction,
    Envelope,
    Kind,
    MilestoneStatus,
    Mode,
    Person,
    PlannedItem,
    Repeat,
    add_months,
    evaluate_milestone,
    months_between,
    occurrences_in_month,
    period_of,
    project,
    simulate_month,
    suggested_monthly_cents,
)

JAN = date(2027, 1, 1)
PEOPLE = [Person(290_000, 8_000), Person(230_000, 7_500)]  # 2320 + 1725 = 4045 saved


def env(
    id: int,
    kind: Kind,
    mode: Mode,
    value: int = 0,
    priority: int | None = None,
    **kwargs: object,
) -> Envelope:
    return Envelope(
        id=id,
        kind=kind,
        mode=mode,
        value=value,
        priority=id if priority is None else priority,
        **kwargs,  # pyright: ignore[reportArgumentType]
    )


HOME = env(1, Kind.FIXED_COSTS, Mode.FIXED, 190_000)
ENERGY = env(2, Kind.FIXED_COSTS, Mode.FIXED, 22_000)
PHONE = env(3, Kind.ONE_TIME_PURCHASE, Mode.FIXED, 25_000, target_cents=90_000)
RENO = env(4, Kind.SAVINGS_GOAL, Mode.PERCENT, 4_000)
VAC = env(5, Kind.SAVINGS_GOAL, Mode.REMAINDER, target_cents=750_000)
BUFFER = env(9, Kind.BUFFER, Mode.NONE, priority=1_000_000)
PLAN = [HOME, ENERGY, PHONE, RENO, VAC, BUFFER]


def allocations(result_envelopes: list) -> dict[int, int]:
    return {row.envelope_id: row.allocated_cents for row in result_envelopes}


def test_waterfall_matches_the_plan_example() -> None:
    result = simulate_month(JAN, PEOPLE, PLAN, [])

    assert result.savings_cents == 404_500
    assert result.free_cents == 192_500
    assert allocations(result.envelopes) == {
        1: 190_000,
        2: 22_000,
        3: 25_000,
        4: 77_000,  # 40% of the free 1925
        5: 90_500,
        9: 0,
    }
    assert result.unassigned_cents == 0


def test_percent_uses_free_savings_whatever_the_order() -> None:
    reno_first = env(4, Kind.SAVINGS_GOAL, Mode.PERCENT, 4_000, priority=0)
    result = simulate_month(JAN, PEOPLE, [HOME, ENERGY, PHONE, reno_first, VAC, BUFFER], [])

    assert allocations(result.envelopes)[4] == 77_000
    assert allocations(result.envelopes)[3] == 25_000


def test_locked_envelopes_are_paid_before_higher_listed_flexible_ones() -> None:
    flexible_first = env(4, Kind.SAVINGS_GOAL, Mode.FIXED, 500_000, priority=0)
    result = simulate_month(JAN, PEOPLE, [flexible_first, HOME, BUFFER], [])

    rows = allocations(result.envelopes)
    assert rows[1] == 190_000
    assert rows[4] == 404_500 - 190_000


def test_remainder_envelopes_split_evenly_including_odd_cents() -> None:
    a = env(1, Kind.SAVINGS_GOAL, Mode.REMAINDER)
    b = env(2, Kind.SAVINGS_GOAL, Mode.REMAINDER)
    c = env(3, Kind.SAVINGS_GOAL, Mode.REMAINDER)
    result = simulate_month(JAN, [Person(100, 10_000)], [a, b, c], [])

    assert allocations(result.envelopes) == {1: 34, 2: 33, 3: 33}


def test_target_overflow_goes_to_other_remainder_envelopes_then_buffer() -> None:
    nearly_full = env(1, Kind.SAVINGS_GOAL, Mode.REMAINDER, target_cents=1_000, balance_cents=900)
    other = env(2, Kind.SAVINGS_GOAL, Mode.REMAINDER, target_cents=5_000)
    result = simulate_month(JAN, [Person(10_000, 10_000)], [nearly_full, other, BUFFER], [])

    rows = allocations(result.envelopes)
    assert rows == {1: 100, 2: 5_000, 9: 4_900}


def test_short_month_cuts_lowest_priority_and_records_shortfall() -> None:
    big = env(3, Kind.SAVINGS_GOAL, Mode.FIXED, 300_000)
    result = simulate_month(JAN, PEOPLE, [HOME, ENERGY, big, BUFFER], [])

    row = result.get(3)
    assert row is not None
    assert row.allocated_cents == 192_500
    assert row.shortfall_cents == 300_000 - 192_500


def test_targets_cap_fixed_and_percent_envelopes() -> None:
    phone = env(3, Kind.ONE_TIME_PURCHASE, Mode.FIXED, 25_000, target_cents=90_000)
    phone = replace(phone, balance_cents=80_000)
    result = simulate_month(JAN, PEOPLE, [phone, BUFFER], [])

    rows = allocations(result.envelopes)
    assert rows[3] == 10_000
    assert rows[9] == 404_500 - 10_000


def test_start_month_and_purchase_date_limit_one_time_purchases() -> None:
    phone = env(
        3,
        Kind.ONE_TIME_PURCHASE,
        Mode.FIXED,
        25_000,
        target_cents=90_000,
        start_month=date(2027, 2, 1),
        target_month=date(2027, 3, 1),
    )
    results = project(JAN, 4, PEOPLE, [phone, BUFFER], [])

    assert [r.envelopes[0].allocated_cents for r in results] == [0, 25_000, 25_000, 0]


def test_planned_income_joins_waterfall_or_goes_to_its_envelope() -> None:
    bonus = PlannedItem(1, Direction.IN, 240_000, date(2027, 1, 20))
    gift = PlannedItem(2, Direction.IN, 5_000, date(2027, 1, 5), envelope_id=5)
    result = simulate_month(JAN, PEOPLE, PLAN, [bonus, gift])

    assert result.savings_cents == 404_500 + 240_000
    vac = result.get(5)
    assert vac is not None
    assert vac.income_cents == 5_000
    assert allocations(result.envelopes)[4] == (192_500 + 240_000) * 4_000 // 10_000


def test_planned_expenses_reduce_their_envelope_and_can_go_negative() -> None:
    bill = PlannedItem(1, Direction.OUT, 130_000, date(2027, 1, 15), envelope_id=2)
    result = simulate_month(JAN, PEOPLE, PLAN, [bill])

    energy = result.get(2)
    assert energy is not None
    assert energy.spent_cents == 130_000
    assert energy.end_cents == 22_000 - 130_000


def test_recurrence_rules() -> None:
    monthly = PlannedItem(
        1, Direction.OUT, 1, date(2027, 1, 31), 1, Repeat.MONTHLY, date(2027, 3, 1)
    )
    yearly = PlannedItem(2, Direction.OUT, 1, date(2026, 7, 10), 1, Repeat.YEARLY)
    once = PlannedItem(3, Direction.OUT, 1, date(2027, 2, 28), 1)

    months = [add_months(JAN, i) for i in range(8)]
    assert [occurrences_in_month(monthly, m) for m in months] == [1, 1, 1, 0, 0, 0, 0, 0]
    assert [occurrences_in_month(yearly, m) for m in months] == [0, 0, 0, 0, 0, 0, 1, 0]
    assert [occurrences_in_month(once, m) for m in months] == [0, 1, 0, 0, 0, 0, 0, 0]


def test_without_buffer_the_rest_stays_unassigned() -> None:
    result = simulate_month(JAN, PEOPLE, [HOME], [])

    assert result.unassigned_cents == 404_500 - 190_000
    assert result.total_cents == 404_500


def test_project_carries_balances_and_preserves_the_total() -> None:
    bill = PlannedItem(1, Direction.OUT, 130_000, date(2027, 3, 1), envelope_id=2)
    results = project(JAN, 3, PEOPLE, PLAN, [bill])

    energy = [r.get(2) for r in results]
    assert [e.end_cents for e in energy if e] == [22_000, 44_000, 66_000 - 130_000]
    assert results[-1].total_cents == 3 * 404_500 - 130_000


def test_milestone_statuses_and_extra_per_month() -> None:
    results = project(JAN, 3, PEOPLE, PLAN, [])
    # Vacation receives 905 a month: 905, 1810, 2715.

    reached = evaluate_milestone(results, 5, date(2027, 2, 14), 180_000)
    close = evaluate_milestone(results, 5, date(2027, 3, 1), 290_000)
    short = evaluate_milestone(results, 5, date(2027, 3, 31), 400_000)
    outside = evaluate_milestone(results, 5, date(2028, 1, 1), 1)

    assert reached.status is MilestoneStatus.REACHED
    assert close.status is MilestoneStatus.CLOSE
    assert close.extra_per_month_cents == -(-(290_000 - 271_500) // 3)
    assert short.status is MilestoneStatus.SHORT
    assert short.projected_cents == 271_500
    assert outside.status is MilestoneStatus.OUTSIDE


def test_milestone_counts_balance_before_that_months_expenses() -> None:
    trip = PlannedItem(1, Direction.OUT, 90_500, date(2027, 1, 20), envelope_id=5)
    results = project(JAN, 1, PEOPLE, PLAN, [trip])

    assert evaluate_milestone(results, 5, JAN, 90_500).status is MilestoneStatus.REACHED


def test_suggested_monthly_and_month_helpers() -> None:
    assert suggested_monthly_cents(90_000, 0, JAN, date(2027, 3, 31)) == 30_000
    assert suggested_monthly_cents(90_000, 10_000, JAN, date(2027, 3, 1)) == 26_667
    assert suggested_monthly_cents(90_000, 0, JAN, date(2026, 12, 1)) == 90_000
    assert months_between(JAN, date(2027, 12, 1)) == 12
    assert add_months(date(2027, 11, 1), 3) == date(2028, 2, 1)


def test_period_of_maps_dates_to_budget_months() -> None:
    assert period_of(date(2027, 1, 9), 10) == date(2026, 12, 1)
    assert period_of(date(2027, 1, 10), 10) == date(2027, 1, 1)
    assert period_of(date(2027, 1, 1)) == date(2027, 1, 1)


def test_start_day_moves_items_into_the_budget_month() -> None:
    bill = PlannedItem(1, Direction.OUT, 10_000, date(2027, 2, 5), envelope_id=2)
    yearly = PlannedItem(2, Direction.OUT, 5_000, date(2027, 1, 3), 2, Repeat.YEARLY)

    jan = simulate_month(JAN, PEOPLE, PLAN, [bill, yearly], start_day=10)
    feb = simulate_month(date(2027, 2, 1), PEOPLE, PLAN, [bill, yearly], start_day=10)

    assert jan.get(2).spent_cents == 10_000  # type: ignore[union-attr]
    assert feb.get(2).spent_cents == 0  # type: ignore[union-attr]
    december = simulate_month(date(2026, 12, 1), PEOPLE, PLAN, [yearly], start_day=10)
    assert december.get(2).spent_cents == 5_000  # type: ignore[union-attr]


def test_purchase_date_and_milestones_follow_the_start_day() -> None:
    phone = env(
        3,
        Kind.ONE_TIME_PURCHASE,
        Mode.FIXED,
        25_000,
        target_cents=90_000,
        target_month=date(2027, 2, 5),
    )
    results = project(JAN, 2, PEOPLE, [phone, BUFFER], [], start_day=10)

    assert [r.envelopes[0].allocated_cents for r in results] == [25_000, 0]
    rating = evaluate_milestone(results, 3, date(2027, 2, 5), 25_000, start_day=10)
    assert rating.status is MilestoneStatus.REACHED
    assert suggested_monthly_cents(90_000, 0, JAN, date(2027, 2, 5), start_day=10) == 90_000


def test_monthly_payout_envelopes_spend_what_they_receive() -> None:
    loan = env(1, Kind.FIXED_COSTS, Mode.FIXED, 145_000, spend_monthly=True)
    results = project(JAN, 3, PEOPLE, [loan, BUFFER], [])

    assert [r.get(1).end_cents for r in results] == [0, 0, 0]  # type: ignore[union-attr]
    assert results[0].get(1).spent_cents == 145_000  # type: ignore[union-attr]
    assert results[-1].total_cents == 3 * (404_500 - 145_000)
