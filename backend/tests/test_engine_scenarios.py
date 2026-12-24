"""Scenario tests for the envelope engine: edge cases of the waterfall, goals and dates.

Amounts are in cents. ``ONE_K`` saves exactly EUR 1,000 a month, which keeps the
expected numbers easy to check by hand.
"""

import random
from dataclasses import replace
from datetime import date

import pytest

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
    goal_month,
    monthly_savings_cents,
    months_between,
    occurrences_in_month,
    period_of,
    project,
    simulate_month,
    suggested_monthly_cents,
)

JAN = date(2027, 1, 1)
FEB = date(2027, 2, 1)
MAR = date(2027, 3, 1)
ONE_K = [Person(100_000, 10_000)]  # saves EUR 1,000 a month


def env(id: int, kind: Kind, mode: Mode, value: int = 0, **kwargs: object) -> Envelope:
    priority = kwargs.pop("priority", id)
    return Envelope(
        id=id,
        kind=kind,
        mode=mode,
        value=value,
        priority=priority,  # pyright: ignore[reportArgumentType]
        **kwargs,  # pyright: ignore[reportArgumentType]
    )


BUFFER = env(99, Kind.BUFFER, Mode.NONE, priority=1_000_000)


def fixed_cost(id: int, value: int, **kwargs: object) -> Envelope:
    return env(id, Kind.FIXED_COSTS, Mode.FIXED, value, **kwargs)


def goal(id: int, mode: Mode = Mode.FIXED, value: int = 0, **kwargs: object) -> Envelope:
    return env(id, Kind.SAVINGS_GOAL, mode, value, **kwargs)


def purchase(id: int, value: int, target: int, day: date, **kwargs: object) -> Envelope:
    return env(
        id,
        Kind.ONE_TIME_PURCHASE,
        Mode.FIXED,
        value,
        target_cents=target,
        target_month=day,
        **kwargs,
    )


def out(id: int, envelope_id: int, amount: int, day: date, **kwargs: object) -> PlannedItem:
    return PlannedItem(id, Direction.OUT, amount, day, envelope_id, **kwargs)  # pyright: ignore[reportArgumentType]


def income(
    id: int, amount: int, day: date, envelope_id: int | None = None, **kwargs: object
) -> PlannedItem:
    return PlannedItem(id, Direction.IN, amount, day, envelope_id, **kwargs)  # pyright: ignore[reportArgumentType]


def row(result, envelope_id: int):
    found = result.get(envelope_id)
    assert found is not None
    return found


def total(envelopes: list[Envelope]) -> int:
    return sum(e.balance_cents for e in envelopes)


# Savings -------------------------------------------------------------------


def test_nobody_earning_means_nothing_moves() -> None:
    result = simulate_month(JAN, [], [goal(1, value=10_000), BUFFER], [])
    assert result.savings_cents == 0
    assert row(result, 1).allocated_cents == 0
    assert row(result, 1).shortfall_cents == 10_000
    assert row(result, 99).allocated_cents == 0


def test_save_percentages_round_down_per_person() -> None:
    # 1,234.56 at 33.33% = 411.4788 -> 411.47; 999.99 at 50% = 499.995 -> 499.99
    people = [Person(123_456, 3_333), Person(99_999, 5_000)]
    assert monthly_savings_cents(people) == 41_147 + 49_999


def test_saving_everything_and_nothing() -> None:
    assert monthly_savings_cents([Person(250_000, 10_000)]) == 250_000
    assert monthly_savings_cents([Person(250_000, 0)]) == 0


# Locked envelopes ----------------------------------------------------------


def test_locked_envelopes_take_their_amount_first_whatever_their_priority() -> None:
    flexible = goal(1, value=50_000, priority=1)
    locked = fixed_cost(2, 70_000, priority=50)
    result = simulate_month(JAN, ONE_K, [flexible, locked, BUFFER], [])
    assert row(result, 2).allocated_cents == 70_000
    assert result.free_cents == 30_000
    assert row(result, 1).allocated_cents == 30_000
    assert row(result, 1).shortfall_cents == 20_000


def test_locked_envelopes_short_of_money_are_served_in_priority_order() -> None:
    loan = fixed_cost(1, 80_000, priority=1)
    energy = fixed_cost(2, 50_000, priority=2)
    result = simulate_month(JAN, ONE_K, [energy, loan, BUFFER], [])
    assert row(result, 1).allocated_cents == 80_000
    assert row(result, 2).allocated_cents == 20_000
    assert row(result, 2).shortfall_cents == 30_000
    assert result.free_cents == 0
    assert row(result, 99).allocated_cents == 0


def test_locked_envelopes_exactly_using_all_savings_leave_nothing_free() -> None:
    result = simulate_month(
        JAN, ONE_K, [fixed_cost(1, 100_000), goal(2, Mode.REMAINDER), BUFFER], []
    )
    assert result.free_cents == 0
    assert row(result, 2).allocated_cents == 0
    assert row(result, 2).shortfall_cents == 0


def test_loan_paid_every_month_never_builds_up() -> None:
    loan = fixed_cost(1, 60_000, spend_monthly=True)
    results = project(JAN, 6, ONE_K, [loan, BUFFER], [])
    assert all(row(r, 1).spent_cents == 60_000 for r in results)
    assert all(row(r, 1).end_cents == 0 for r in results)
    assert row(results[-1], 99).end_cents == 6 * 40_000


def test_loan_short_of_money_only_pays_what_it_got() -> None:
    loan = fixed_cost(1, 150_000, spend_monthly=True)
    result = simulate_month(JAN, ONE_K, [loan, BUFFER], [])
    assert row(result, 1).allocated_cents == 100_000
    assert row(result, 1).spent_cents == 100_000
    assert row(result, 1).shortfall_cents == 50_000
    assert row(result, 1).end_cents == 0


def test_bills_envelope_saves_until_the_yearly_bill() -> None:
    energy = fixed_cost(1, 10_000)
    bill = out(1, 1, 120_000, date(2027, 6, 15), repeat=Repeat.YEARLY)
    results = project(JAN, 12, ONE_K, [energy, BUFFER], [bill])
    ends = [row(r, 1).end_cents for r in results]
    assert ends[4] == 50_000  # May
    assert ends[5] == -60_000  # June: 60,000 saved, 120,000 paid
    assert ends[11] == 0  # December: back to zero


# Flexible envelopes ---------------------------------------------------------


def test_every_percentage_is_taken_from_the_same_free_total() -> None:
    a = goal(1, Mode.PERCENT, 5_000)
    b = goal(2, Mode.PERCENT, 2_500)
    result = simulate_month(JAN, ONE_K, [fixed_cost(3, 20_000, priority=0), a, b, BUFFER], [])
    assert result.free_cents == 80_000
    assert row(result, 1).allocated_cents == 40_000
    assert row(result, 2).allocated_cents == 20_000
    assert row(result, 99).allocated_cents == 20_000


def test_percentages_over_100_run_out_in_priority_order() -> None:
    a = goal(1, Mode.PERCENT, 6_000)
    b = goal(2, Mode.PERCENT, 6_000)
    result = simulate_month(JAN, ONE_K, [a, b, BUFFER], [])
    assert row(result, 1).allocated_cents == 60_000
    assert row(result, 2).allocated_cents == 40_000
    assert row(result, 2).shortfall_cents == 20_000
    assert row(result, 99).allocated_cents == 0


def test_fixed_and_percent_envelopes_mix_in_priority_order() -> None:
    first = goal(1, Mode.PERCENT, 5_000)  # 500 of the free 1,000
    second = goal(2, Mode.FIXED, 70_000)  # wants 700, only 500 left
    result = simulate_month(JAN, ONE_K, [second, first, BUFFER], [])
    assert row(result, 1).allocated_cents == 50_000
    assert row(result, 2).allocated_cents == 50_000
    assert row(result, 2).shortfall_cents == 20_000


def test_a_percentage_rounds_down() -> None:
    result = simulate_month(
        JAN, [Person(1_001, 10_000)], [goal(1, Mode.PERCENT, 3_333), BUFFER], []
    )
    assert row(result, 1).allocated_cents == 333  # 1,001 x 33.33% = 333.6
    assert row(result, 99).allocated_cents == 668


def test_remainder_is_split_evenly_and_the_odd_cent_goes_first() -> None:
    envelopes = [goal(i, Mode.REMAINDER) for i in (1, 2, 3)]
    result = simulate_month(JAN, [Person(100, 10_000)], [*envelopes, BUFFER], [])
    assert [row(result, i).allocated_cents for i in (1, 2, 3)] == [34, 33, 33]
    assert row(result, 99).allocated_cents == 0


def test_a_full_remainder_envelope_passes_its_share_on() -> None:
    small = goal(1, Mode.REMAINDER, target_cents=10_000)
    big = goal(2, Mode.REMAINDER)
    result = simulate_month(JAN, ONE_K, [small, big, BUFFER], [])
    assert row(result, 1).allocated_cents == 10_000
    assert row(result, 2).allocated_cents == 90_000


def test_when_every_remainder_envelope_is_full_the_rest_goes_to_buffer() -> None:
    a = goal(1, Mode.REMAINDER, target_cents=20_000)
    b = goal(2, Mode.REMAINDER, target_cents=30_000, balance_cents=25_000)
    result = simulate_month(JAN, ONE_K, [a, b, BUFFER], [])
    assert row(result, 1).allocated_cents == 20_000
    assert row(result, 2).allocated_cents == 5_000
    assert row(result, 99).allocated_cents == 75_000


def test_without_remainder_envelopes_buffer_gets_the_rest() -> None:
    result = simulate_month(JAN, ONE_K, [goal(1, value=30_000), BUFFER], [])
    assert row(result, 99).allocated_cents == 70_000
    assert result.unassigned_cents == 0


def test_without_a_buffer_the_rest_stays_unassigned() -> None:
    result = simulate_month(JAN, ONE_K, [goal(1, value=30_000)], [])
    assert result.unassigned_cents == 70_000


def test_a_goal_stops_saving_at_its_target() -> None:
    capped = goal(1, value=50_000, target_cents=120_000, balance_cents=100_000)
    result = simulate_month(JAN, ONE_K, [capped, BUFFER], [])
    assert row(result, 1).allocated_cents == 20_000
    assert row(result, 1).shortfall_cents == 0
    assert row(result, 99).allocated_cents == 80_000


def test_a_goal_that_is_already_full_gets_nothing_and_misses_nothing() -> None:
    full = goal(1, value=50_000, target_cents=100_000, balance_cents=130_000)
    result = simulate_month(JAN, ONE_K, [full, BUFFER], [])
    assert row(result, 1).allocated_cents == 0
    assert row(result, 1).shortfall_cents == 0


# Money already saved, nothing more each month ------------------------------


def test_an_envelope_with_money_but_no_monthly_amount_keeps_its_balance() -> None:
    kept = goal(1, value=0, balance_cents=250_000)
    results = project(JAN, 6, ONE_K, [kept, BUFFER], [])
    assert all(row(r, 1).allocated_cents == 0 for r in results)
    assert all(row(r, 1).shortfall_cents == 0 for r in results)
    assert all(row(r, 1).end_cents == 250_000 for r in results)
    assert row(results[-1], 99).end_cents == 6 * 100_000


def test_a_purchase_already_paid_for_saves_nothing_and_buys_on_its_date() -> None:
    phone = purchase(1, 0, 90_000, date(2027, 3, 20), balance_cents=90_000)
    buy = out(1, 1, 90_000, date(2027, 3, 20))
    results = project(JAN, 4, ONE_K, [phone, BUFFER], [buy])
    assert [row(r, 1).allocated_cents for r in results[:3]] == [0, 0, 0]
    assert row(results[2], 1).spent_cents == 90_000
    assert row(results[2], 1).end_cents == 0


# Goals that end -------------------------------------------------------------


def test_goal_month_follows_the_month_start_day() -> None:
    vacation = goal(1, target_month=date(2027, 2, 5))
    assert goal_month(vacation) == FEB
    assert goal_month(vacation, start_day=10) == JAN
    assert goal_month(goal(2)) is None
    assert goal_month(fixed_cost(3, 100, target_month=FEB)) is None


def test_a_vacation_saves_until_its_month_then_is_spent() -> None:
    vacation = goal(1, value=30_000, target_month=date(2027, 3, 15))
    results = project(JAN, 5, ONE_K, [vacation, BUFFER], [])
    assert [row(r, 1).allocated_cents for r in results] == [30_000, 30_000, 30_000, 0, 0]
    march = row(results[2], 1)
    assert march.before_spend_cents == 90_000
    assert march.spent_cents == 90_000
    assert march.end_cents == 0
    assert row(results[4], 1).end_cents == 0
    # April and May: what the vacation no longer takes goes to the buffer.
    assert row(results[3], 99).allocated_cents == 100_000


def test_a_vacation_with_a_booking_spends_the_booking_and_then_the_rest() -> None:
    vacation = goal(1, value=50_000, target_month=date(2027, 2, 20))
    flights = out(1, 1, 30_000, date(2027, 2, 1))
    results = project(JAN, 2, ONE_K, [vacation, BUFFER], [flights])
    feb = row(results[1], 1)
    assert feb.before_spend_cents == 100_000
    assert feb.spent_cents == 100_000
    assert feb.end_cents == 0


def test_a_vacation_that_is_short_stays_negative_and_spends_nothing_extra() -> None:
    vacation = goal(1, value=10_000, target_month=date(2027, 1, 20))
    hotel = out(1, 1, 40_000, date(2027, 1, 20))
    result = simulate_month(JAN, ONE_K, [vacation, BUFFER], [hotel])
    assert row(result, 1).end_cents == -30_000
    assert row(result, 1).spent_cents == 40_000


def test_a_purchase_leftover_goes_to_the_buffer_in_its_month() -> None:
    phone = purchase(1, 50_000, 100_000, date(2027, 2, 10))
    cheaper = out(1, 1, 80_000, date(2027, 2, 10))
    results = project(JAN, 3, ONE_K, [phone, BUFFER], [cheaper])
    feb = row(results[1], 1)
    assert feb.end_cents == 0
    assert feb.rebalance_cents == -20_000
    assert row(results[1], 99).rebalance_cents == 20_000
    assert row(results[2], 1).allocated_cents == 0


def test_ending_a_goal_never_creates_or_loses_money() -> None:
    envelopes = [
        goal(1, value=30_000, target_month=date(2027, 2, 15)),
        purchase(2, 20_000, 60_000, date(2027, 3, 1)),
        BUFFER,
    ]
    planned = [out(1, 2, 45_000, date(2027, 3, 1))]
    current = envelopes
    for month in (JAN, FEB, MAR, add_months(MAR, 1)):
        result = simulate_month(month, ONE_K, current, planned)
        spent = sum(r.spent_cents for r in result.envelopes)
        ends = {r.envelope_id: r.end_cents for r in result.envelopes}
        assert sum(ends.values()) == total(current) + result.savings_cents - spent
        current = [replace(e, balance_cents=ends[e.id]) for e in current]


def test_a_goal_without_a_date_never_ends() -> None:
    reno = goal(1, value=10_000)
    results = project(JAN, 24, ONE_K, [reno, BUFFER], [])
    assert row(results[-1], 1).end_cents == 24 * 10_000


def test_a_goal_dated_before_the_first_month_is_already_over() -> None:
    old = goal(1, value=10_000, target_month=date(2026, 11, 1), balance_cents=5_000)
    result = simulate_month(JAN, ONE_K, [old, BUFFER], [])
    assert row(result, 1).allocated_cents == 0
    assert row(result, 1).end_cents == 5_000  # only a month close settles it


# Start months ---------------------------------------------------------------


def test_an_envelope_starts_saving_in_the_month_of_its_start_date() -> None:
    later = goal(1, value=20_000, start_date=MAR)
    results = project(JAN, 4, ONE_K, [later, BUFFER], [])
    assert [row(r, 1).allocated_cents for r in results] == [0, 0, 20_000, 20_000]


def test_a_fixed_cost_with_a_start_date_waits_too() -> None:
    rent = fixed_cost(1, 50_000, start_date=FEB, spend_monthly=True)
    results = project(JAN, 2, ONE_K, [rent, BUFFER], [])
    assert row(results[0], 1).allocated_cents == 0
    assert row(results[1], 1).spent_cents == 50_000


# Planned items --------------------------------------------------------------


def test_a_one_time_income_without_envelope_joins_the_waterfall() -> None:
    bonus = income(1, 50_000, date(2027, 1, 25))
    result = simulate_month(JAN, ONE_K, [goal(1, Mode.PERCENT, 5_000), BUFFER], [bonus])
    assert result.savings_cents == 150_000
    assert row(result, 1).allocated_cents == 75_000


def test_an_income_for_an_envelope_skips_the_waterfall() -> None:
    gift = income(1, 50_000, date(2027, 1, 25), envelope_id=1)
    result = simulate_month(JAN, ONE_K, [goal(1, value=0), BUFFER], [gift])
    assert result.savings_cents == 100_000
    assert row(result, 1).income_cents == 50_000
    assert row(result, 1).end_cents == 50_000
    assert row(result, 99).allocated_cents == 100_000


def test_an_income_for_an_unknown_envelope_is_ignored() -> None:
    lost = income(1, 50_000, date(2027, 1, 25), envelope_id=42)
    result = simulate_month(JAN, ONE_K, [BUFFER], [lost])
    assert result.savings_cents == 100_000


def test_an_expense_on_an_unknown_envelope_is_ignored() -> None:
    result = simulate_month(JAN, ONE_K, [BUFFER], [out(1, 42, 10_000, date(2027, 1, 2))])
    assert sum(r.spent_cents for r in result.envelopes) == 0


def test_monthly_items_stop_after_their_end_date() -> None:
    gym = out(1, 1, 3_000, date(2027, 1, 5), repeat=Repeat.MONTHLY, end_date=date(2027, 3, 5))
    assert [occurrences_in_month(gym, add_months(JAN, i)) for i in range(5)] == [1, 1, 1, 0, 0]


def test_yearly_items_come_back_in_the_same_month() -> None:
    tax = out(1, 1, 50_000, date(2027, 5, 31), repeat=Repeat.YEARLY)
    hits = [add_months(JAN, i) for i in range(36) if occurrences_in_month(tax, add_months(JAN, i))]
    assert hits == [date(2027, 5, 1), date(2028, 5, 1), date(2029, 5, 1)]


def test_one_time_items_happen_once() -> None:
    once = out(1, 1, 1_000, date(2027, 2, 28))
    assert [occurrences_in_month(once, add_months(JAN, i)) for i in range(4)] == [0, 1, 0, 0]


def test_an_item_on_the_last_day_of_a_month_repeats_every_month() -> None:
    rent = out(1, 1, 1_000, date(2027, 1, 31), repeat=Repeat.MONTHLY)
    assert all(occurrences_in_month(rent, add_months(JAN, i)) == 1 for i in range(12))


@pytest.mark.parametrize(
    ("day", "month"),
    [
        (date(2027, 1, 9), date(2026, 12, 1)),  # the day before the start day
        (date(2027, 1, 10), date(2027, 1, 1)),  # the start day itself
        (date(2027, 1, 31), date(2027, 1, 1)),
        (date(2027, 2, 7), date(2027, 1, 1)),  # pay day on the 7th of the next month
        (date(2026, 12, 27), date(2026, 12, 1)),  # pay day on the 27th
        (date(2027, 1, 1), date(2026, 12, 1)),  # new year still in December
    ],
)
def test_period_of_with_months_starting_on_the_10th(day: date, month: date) -> None:
    assert period_of(day, 10) == month


def test_both_pay_days_and_the_loan_fall_in_one_budget_month() -> None:
    partner = income(1, 200_000, date(2026, 12, 27))
    me = income(2, 230_000, date(2027, 1, 7))
    loan = out(3, 1, 145_000, date(2027, 1, 2))
    december = date(2026, 12, 1)
    assert [occurrences_in_month(i, december, 10) for i in (partner, me, loan)] == [1, 1, 1]
    assert [occurrences_in_month(i, JAN, 10) for i in (partner, me, loan)] == [0, 0, 0]


def test_a_yearly_item_early_in_january_counts_in_december_with_a_late_start_day() -> None:
    insurance = out(1, 1, 60_000, date(2027, 1, 5), repeat=Repeat.YEARLY)
    assert occurrences_in_month(insurance, date(2026, 12, 1), 10) == 1
    assert occurrences_in_month(insurance, date(2027, 12, 1), 10) == 1
    assert occurrences_in_month(insurance, JAN, 10) == 0


def test_start_day_1_is_the_calendar_month() -> None:
    assert period_of(date(2027, 3, 1)) == MAR
    assert period_of(date(2027, 3, 31)) == MAR


# Dates ----------------------------------------------------------------------


def test_month_arithmetic_crosses_years() -> None:
    assert add_months(date(2026, 11, 1), 3) == date(2027, 2, 1)
    assert add_months(JAN, -1) == date(2026, 12, 1)
    assert months_between(date(2026, 11, 1), date(2027, 2, 1)) == 4  # Nov, Dec, Jan, Feb
    assert months_between(JAN, JAN) == 1


# Milestones and suggestions -------------------------------------------------


def test_milestone_statuses() -> None:
    vacation = goal(1, value=10_000)
    results = project(JAN, 6, ONE_K, [vacation, BUFFER], [])
    reached = evaluate_milestone(results, 1, date(2027, 3, 15), 30_000)
    close = evaluate_milestone(results, 1, date(2027, 3, 15), 33_000)
    short = evaluate_milestone(results, 1, date(2027, 3, 15), 60_000)
    outside = evaluate_milestone(results, 1, date(2028, 3, 15), 10_000)
    assert reached.status is MilestoneStatus.REACHED
    assert close.status is MilestoneStatus.CLOSE  # 300 of 330 = 91%
    assert short.status is MilestoneStatus.SHORT
    assert short.extra_per_month_cents == 10_000  # 300 missing over Jan, Feb, Mar
    assert outside.status is MilestoneStatus.OUTSIDE


def test_a_milestone_in_the_first_month_asks_for_the_whole_gap_at_once() -> None:
    results = project(JAN, 2, ONE_K, [goal(1, value=10_000), BUFFER], [])
    rating = evaluate_milestone(results, 1, date(2027, 1, 20), 50_000)
    assert rating.status is MilestoneStatus.SHORT
    assert rating.extra_per_month_cents > 0


def test_a_milestone_for_an_unknown_envelope_is_outside() -> None:
    results = project(JAN, 2, ONE_K, [BUFFER], [])
    assert evaluate_milestone(results, 5, date(2027, 1, 20), 1).status is MilestoneStatus.OUTSIDE


def test_suggested_monthly_amounts() -> None:
    assert suggested_monthly_cents(90_000, 0, JAN, date(2027, 3, 20)) == 30_000
    assert suggested_monthly_cents(90_000, 30_000, JAN, date(2027, 3, 20)) == 20_000
    assert suggested_monthly_cents(90_000, 90_000, JAN, date(2027, 3, 20)) == 0
    assert suggested_monthly_cents(90_000, 120_000, JAN, date(2027, 3, 20)) == 0
    assert suggested_monthly_cents(10_000, 0, JAN, date(2027, 3, 20)) == 3_334  # rounds up


# Invariant over random plans ------------------------------------------------


@pytest.mark.parametrize("seed", range(25))
def test_money_is_never_created_or_lost(seed: int) -> None:
    """Every month: end total = start total + savings + envelope incomes - spent."""
    rng = random.Random(seed)  # noqa: S311 - reproducible test data
    people = [Person(rng.randrange(0, 400_000), rng.randrange(0, 10_001)) for _ in range(2)]
    envelopes: list[Envelope] = [BUFFER]
    for i in range(1, rng.randrange(2, 8)):
        kind = rng.choice([Kind.FIXED_COSTS, Kind.SAVINGS_GOAL, Kind.ONE_TIME_PURCHASE])
        start = rng.randrange(-50_000, 200_000)
        if kind is Kind.FIXED_COSTS:
            envelopes.append(
                fixed_cost(
                    i,
                    rng.randrange(1, 100_000),
                    balance_cents=start,
                    spend_monthly=rng.random() < 0.5,
                )
            )
        elif kind is Kind.ONE_TIME_PURCHASE:
            day = add_months(JAN, rng.randrange(0, 10))
            envelopes.append(
                purchase(
                    i, rng.randrange(0, 50_000), rng.randrange(1, 300_000), day, balance_cents=start
                )
            )
        else:
            mode = rng.choice([Mode.FIXED, Mode.PERCENT, Mode.REMAINDER])
            value = {
                Mode.FIXED: rng.randrange(0, 80_000),
                Mode.PERCENT: rng.randrange(1, 10_001),
                Mode.REMAINDER: 0,
            }[mode]
            target = rng.choice([None, rng.randrange(1, 500_000)])
            day = rng.choice([None, add_months(JAN, rng.randrange(0, 10))])
            envelopes.append(
                goal(i, mode, value, target_cents=target, target_month=day, balance_cents=start)
            )
    ids = [e.id for e in envelopes]
    planned = [
        PlannedItem(
            n,
            rng.choice([Direction.IN, Direction.OUT]),
            rng.randrange(1, 100_000),
            date(2027, rng.randrange(1, 13), rng.randrange(1, 29)),
            rng.choice([None, *ids]),
            rng.choice(list(Repeat)),
        )
        for n in range(rng.randrange(0, 6))
    ]
    start_day = rng.choice([1, 10, 28])

    current = envelopes
    for k in range(14):
        result = simulate_month(add_months(JAN, k), people, current, planned, start_day)
        incomes = sum(r.income_cents for r in result.envelopes)
        spent = sum(r.spent_cents for r in result.envelopes)
        ends = {r.envelope_id: r.end_cents for r in result.envelopes}
        assert result.savings_cents >= 0
        assert all(r.allocated_cents >= 0 for r in result.envelopes)
        assert all(r.shortfall_cents >= 0 for r in result.envelopes)
        assert sum(ends.values()) + result.unassigned_cents == (
            total(current) + result.savings_cents + incomes - spent
        )
        assert result.unassigned_cents == 0  # there is always a buffer here
        current = [replace(e, balance_cents=ends[e.id]) for e in current]


# Start dates ------------------------------------------------------------------


def test_a_start_date_mid_month_starts_in_that_budget_month() -> None:
    later = goal(1, value=20_000, start_date=date(2027, 3, 20))
    results = project(JAN, 4, ONE_K, [later, BUFFER], [])
    assert [row(r, 1).allocated_cents for r in results] == [0, 0, 20_000, 20_000]


@pytest.mark.parametrize(
    ("start", "first_saving_month"),
    [
        (date(2027, 3, 9), FEB),  # before the 10th: still February's budget month
        (date(2027, 3, 10), MAR),  # on the 10th: March
        (date(2027, 3, 25), MAR),
    ],
)
def test_a_start_date_follows_the_month_start_day(start: date, first_saving_month: date) -> None:
    later = goal(1, value=20_000, start_date=start)
    results = project(JAN, 4, ONE_K, [later, BUFFER], [], start_day=10)
    saving = [r.month for r in results if row(r, 1).allocated_cents]
    assert saving[0] == first_saving_month


def test_before_its_start_an_envelope_misses_nothing_and_keeps_its_money() -> None:
    later = goal(1, value=20_000, start_date=MAR, balance_cents=7_000)
    result = simulate_month(JAN, ONE_K, [later, BUFFER], [])
    assert row(result, 1).allocated_cents == 0
    assert row(result, 1).shortfall_cents == 0
    assert row(result, 1).end_cents == 7_000
    assert row(result, 99).allocated_cents == 100_000


def test_before_its_start_a_percentage_leaves_its_share_to_the_others() -> None:
    later = goal(1, Mode.PERCENT, 5_000, start_date=FEB)
    rest = goal(2, Mode.REMAINDER)
    january, february = project(JAN, 2, ONE_K, [later, rest, BUFFER], [])
    assert row(january, 2).allocated_cents == 100_000
    assert row(february, 1).allocated_cents == 50_000
    assert row(february, 2).allocated_cents == 50_000


def test_a_planned_expense_before_the_start_is_still_paid() -> None:
    later = goal(1, value=20_000, start_date=MAR, balance_cents=30_000)
    early = out(1, 1, 10_000, date(2027, 1, 15))
    result = simulate_month(JAN, ONE_K, [later, BUFFER], [early])
    assert row(result, 1).end_cents == 20_000


def test_a_goal_saves_only_between_its_start_and_goal_dates() -> None:
    trip = goal(1, value=25_000, start_date=FEB, target_month=date(2027, 4, 20))
    results = project(JAN, 6, ONE_K, [trip, BUFFER], [])
    assert [row(r, 1).allocated_cents for r in results] == [0, 25_000, 25_000, 25_000, 0, 0]
    assert row(results[3], 1).spent_cents == 75_000
    assert [row(r, 1).end_cents for r in results] == [0, 25_000, 50_000, 0, 0, 0]


def test_a_future_loan_is_paid_from_its_first_month() -> None:
    loan = fixed_cost(1, 60_000, spend_monthly=True, start_date=date(2027, 6, 1))
    results = project(JAN, 8, ONE_K, [loan, BUFFER], [])
    paid = [row(r, 1).spent_cents for r in results]
    assert paid == [0, 0, 0, 0, 0, 60_000, 60_000, 60_000]
    assert row(results[-1], 99).end_cents == 8 * 100_000 - 3 * 60_000


def test_a_start_date_in_the_past_changes_nothing() -> None:
    old = goal(1, value=20_000, start_date=date(2025, 5, 1))
    assert row(simulate_month(JAN, ONE_K, [old, BUFFER], []), 1).allocated_cents == 20_000


def test_a_purchase_suggestion_counts_from_its_start() -> None:
    # Saving from April for a June purchase: April, May, June.
    assert suggested_monthly_cents(90_000, 0, date(2027, 4, 1), date(2027, 6, 15)) == 30_000
