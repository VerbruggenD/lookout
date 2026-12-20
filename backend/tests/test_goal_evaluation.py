from datetime import date

import pytest

from app.goal_evaluation import BalancePoint, GoalSpec, GoalType, evaluate_goal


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
