from datetime import date

import pytest

from app.goal_evaluation import (
    BalancePoint,
    GoalSpec,
    GoalType,
    evaluate_goal,
    evaluate_goal_cases,
)
from app.projection import (
    AccountBalance,
    ForecastItemInput,
    ForecastKind,
    Granularity,
    ProjectionWindow,
)


def series(*values: tuple[date, int]) -> tuple[BalancePoint, ...]:
    return tuple(BalancePoint(day, amount) for day, amount in values)


DUE = date(2027, 6, 15)


@pytest.mark.parametrize(
    ("goal_type", "balances", "margin"),
    [
        ("pot_target", 1500, 500),
        ("cash_check", 900, -100),
    ],
)
def test_due_date_goal_types(goal_type: GoalType, balances: int, margin: int) -> None:
    spec = GoalSpec(goal_type, 1000, DUE)
    result = evaluate_goal(
        spec, series((DUE, balances)), series((DUE, balances)), series((DUE, balances))
    )
    assert result.expected.margin_cents == margin
    assert result.expected.passed is (margin >= 0)


@pytest.mark.parametrize(
    ("balance", "passed"),
    [(0, True), (1, False), (-1, False)],
)
def test_exact_zero_cash_check_requires_zero_pot_balance(balance: int, passed: bool) -> None:
    spec = GoalSpec("cash_check", 0, DUE, exact_match=True)
    result = evaluate_goal(
        spec,
        series((DUE, balance)),
        series((DUE, balance)),
        series((DUE, balance)),
    )
    assert result.expected.passed is passed
    assert result.expected.margin_cents == balance


def test_floor_uses_minimum_inside_inclusive_window() -> None:
    start, end = date(2027, 6, 1), date(2027, 6, 30)
    spec = GoalSpec("floor", 500, None, start, end)
    points = series(
        (date(2027, 5, 31), 10),
        (start, 700),
        (date(2027, 6, 12), 400),
        (end, 800),
        (date(2027, 7, 1), 0),
    )
    result = evaluate_goal(spec, points, points, points)
    assert result.expected.margin_cents == -100
    assert result.rating == "Off track"


@pytest.mark.parametrize(
    ("p", "e", "o", "rating"),
    [(1, 1, 1, "On track"), (0, 1, 1, "Likely"), (0, 0, 1, "At risk"), (0, 0, 0, "Off track")],
)
def test_likelihood_table(p: int, e: int, o: int, rating: str) -> None:
    spec = GoalSpec("pot_target", 100, DUE)

    def points(passed: int) -> tuple[BalancePoint, ...]:
        return series((DUE, 100 if passed else 99))

    result = evaluate_goal(spec, points(p), points(e), points(o))
    assert result.rating == rating


def test_extra_monthly_saving_uses_expected_shortfall_and_calendar_months() -> None:
    due = date.today().replace(day=1)
    due = date(due.year + (due.month == 12), due.month % 12 + 1, 1)
    spec = GoalSpec("pot_target", 1000, due)
    result = evaluate_goal(spec, series((due, 0)), series((due, 401)), series((due, 900)))
    assert result.expected.margin_cents == -599
    assert result.extra_monthly_saving_cents == 599


def test_missing_target_due_date_or_series_fails_with_unknown_margin() -> None:
    cases = [
        (GoalSpec("pot_target", None, DUE), series((DUE, 100))),
        (GoalSpec("cash_check", 100, None), series((DUE, 100))),
        (GoalSpec("pot_target", 100, DUE), series((date(2027, 6, 14), 100))),
        (GoalSpec("floor", 100, None, None, DUE), series((DUE, 100))),
        (GoalSpec("floor", 100, None, date(2027, 6, 16), DUE), series((DUE, 100))),
    ]
    for spec, points in cases:
        result = evaluate_goal(spec, points, points, points)
        assert result.expected.margin_cents is None
        assert not result.expected.passed
        assert result.rating == "Off track"


def test_evaluate_goal_cases_uses_pessimistic_expected_optimistic_order() -> None:
    due = date(2027, 6, 15)
    spec = GoalSpec("pot_target", 1000, due)
    accounts = (AccountBalance(account_id=1, balance_cents=1000, as_of_date=date(2027, 1, 1)),)
    income = ForecastItemInput(
        id=1,
        account_id=1,
        kind=ForecastKind.INCOME,
        amount_cents=1000,
        start_date=due,
        amount_low_cents=800,
        amount_high_cents=1200,
    )
    expense = ForecastItemInput(
        id=2,
        account_id=1,
        kind=ForecastKind.EXPENSE,
        amount_cents=1000,
        start_date=due,
        amount_low_cents=800,
        amount_high_cents=1200,
    )
    items = (income, expense)
    window = ProjectionWindow(
        start_date=date(2027, 6, 15),
        end_date=date(2027, 6, 15),
        granularity=Granularity.DAILY,
    )

    result = evaluate_goal_cases(spec, accounts, items, window)

    assert tuple(name for name, _ in result.cases) == (
        "pessimistic",
        "expected",
        "optimistic",
    )
    assert tuple(case.margin_cents for _, case in result.cases) == (-400, 0, 400)
    assert tuple(case.passed for _, case in result.cases) == (False, True, True)
    assert result.rating == "Likely"


def test_evaluate_goal_cases_missing_bounds_and_no_mutation() -> None:
    due = date(2027, 6, 15)
    spec = GoalSpec("cash_check", 1000, due)
    accounts = (AccountBalance(account_id=1, balance_cents=1000, as_of_date=date(2027, 1, 1)),)
    income = ForecastItemInput(
        id=1,
        account_id=1,
        kind=ForecastKind.INCOME,
        amount_cents=1000,
        start_date=due,
    )
    expense = ForecastItemInput(
        id=2,
        account_id=1,
        kind=ForecastKind.EXPENSE,
        amount_cents=1000,
        start_date=due,
    )
    items = (income, expense)
    before = tuple(items)
    window = ProjectionWindow(due, due)

    result = evaluate_goal_cases(spec, accounts, items, window)

    assert tuple(case.margin_cents for _, case in result.cases) == (0, 0, 0)
    assert tuple(case.passed for _, case in result.cases) == (True, True, True)
    assert items == before
    assert all(item is original for item, original in zip(items, before, strict=True))


def test_evaluate_goal_cases_uses_exact_dates_when_projection_is_weekly() -> None:
    start = date(2027, 6, 1)
    due = date(2027, 6, 10)
    end = date(2027, 6, 20)
    spec = GoalSpec("cash_check", 1000, due)
    account = AccountBalance(account_id=1, balance_cents=1000, as_of_date=start)
    income = ForecastItemInput(
        id=1,
        account_id=1,
        kind=ForecastKind.INCOME,
        amount_cents=100,
        start_date=due,
    )

    result = evaluate_goal_cases(
        spec,
        (account,),
        (income,),
        ProjectionWindow(start, end, Granularity.WEEKLY),
    )

    assert tuple(case.margin_cents for _, case in result.cases) == (100, 100, 100)
    assert tuple(case.passed for _, case in result.cases) == (True, True, True)


def test_evaluate_floor_uses_exact_inclusive_weekly_window_boundaries() -> None:
    start = date(2027, 6, 1)
    window_start = date(2027, 6, 10)
    window_end = date(2027, 6, 18)
    end = date(2027, 6, 20)
    spec = GoalSpec("floor", 900, None, window_start, window_end)
    account = AccountBalance(account_id=1, balance_cents=1000, as_of_date=start)
    expense = ForecastItemInput(
        id=1,
        account_id=1,
        kind=ForecastKind.EXPENSE,
        amount_cents=200,
        start_date=window_start,
    )

    result = evaluate_goal_cases(
        spec,
        (account,),
        (expense,),
        ProjectionWindow(start, end, Granularity.WEEKLY),
    )

    assert tuple(case.margin_cents for _, case in result.cases) == (-100, -100, -100)
