"""Pure evaluation of a goal against pessimistic, expected, and optimistic balances."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Literal

from app.projection import (
    AccountBalance,
    ForecastAmountCase,
    ForecastItemInput,
    Granularity,
    ProjectionPoint,
    ProjectionWindow,
    apply_forecast_amount_case,
    project_balances,
)

CaseName = Literal["pessimistic", "expected", "optimistic"]
Rating = Literal["On track", "Likely", "At risk", "Off track"]
GoalType = Literal["pot_target", "cash_check", "floor"]


@dataclass(frozen=True)
class BalancePoint:
    date: date
    balance_cents: int


@dataclass(frozen=True)
class GoalSpec:
    goal_type: GoalType
    target_cents: int | None
    due_date: date | None
    window_start: date | None = None
    window_end: date | None = None
    exact_match: bool = False


@dataclass(frozen=True)
class CaseResult:
    margin_cents: int | None
    passed: bool


@dataclass(frozen=True)
class GoalEvaluation:
    pessimistic: CaseResult
    expected: CaseResult
    optimistic: CaseResult
    rating: Rating
    extra_monthly_saving_cents: int

    @property
    def cases(self) -> tuple[tuple[CaseName, CaseResult], ...]:
        """Return case results in pessimistic, expected, optimistic order."""
        return (
            ("pessimistic", self.pessimistic),
            ("expected", self.expected),
            ("optimistic", self.optimistic),
        )


def _at(points: tuple[BalancePoint, ...], day: date) -> int | None:
    values = [point.balance_cents for point in points if point.date == day]
    return values[-1] if values else None


def _evaluate_case(spec: GoalSpec, points: tuple[BalancePoint, ...]) -> CaseResult:
    if spec.target_cents is None:
        return CaseResult(None, False)
    if spec.goal_type in ("pot_target", "cash_check"):
        if spec.due_date is None:
            return CaseResult(None, False)
        value = _at(points, spec.due_date)
    else:
        if (
            spec.window_start is None
            or spec.window_end is None
            or spec.window_start > spec.window_end
        ):
            return CaseResult(None, False)
        values = [p.balance_cents for p in points if spec.window_start <= p.date <= spec.window_end]
        value = min(values) if values else None
    if value is None:
        return CaseResult(None, False)
    margin = value - spec.target_cents
    if spec.exact_match:
        return CaseResult(margin, value == spec.target_cents)
    return CaseResult(margin, margin >= 0)


def evaluate_goal(
    spec: GoalSpec,
    pessimistic: tuple[BalancePoint, ...],
    expected: tuple[BalancePoint, ...],
    optimistic: tuple[BalancePoint, ...],
) -> GoalEvaluation:
    """Evaluate exact-date goals at due_date and floor goals at the window minimum.

    Missing target/date/series data fails the case and reports a null margin. Saving is
    the expected-case shortfall divided over the calendar months remaining to the due date,
    rounded up; absent or past due dates report zero.
    """
    p = _evaluate_case(spec, pessimistic)
    e = _evaluate_case(spec, expected)
    o = _evaluate_case(spec, optimistic)
    count = sum((p.passed, e.passed, o.passed))
    rating: Rating = (
        "On track"
        if count == 3
        else "Likely"
        if e.passed
        else "At risk"
        if o.passed
        else "Off track"
    )
    shortfall = max(0, -(e.margin_cents or 0))
    end = spec.due_date or spec.window_end
    months = 0
    if end is not None:
        today = date.today()
        months = max(0, (end.year - today.year) * 12 + end.month - today.month)
    monthly = (shortfall + months - 1) // months if months else 0
    return GoalEvaluation(p, e, o, rating, monthly)


def _balance_points(points: Sequence[ProjectionPoint]) -> tuple[BalancePoint, ...]:
    return tuple(BalancePoint(point.date, point.balance_cents) for point in points)


def evaluate_goal_cases(
    spec: GoalSpec,
    accounts: Sequence[AccountBalance],
    items: Sequence[ForecastItemInput],
    window: ProjectionWindow,
) -> GoalEvaluation:
    """Apply forecast bounds and evaluate one goal across all three projection cases.

    The original immutable inputs are never changed. Results use the projected
    combined balance series and are ordered pessimistic, expected, optimistic.
    """
    projected: dict[ForecastAmountCase, tuple[BalancePoint, ...]] = {}
    exact_window = ProjectionWindow(
        start_date=window.start_date,
        end_date=window.end_date,
        granularity=Granularity.DAILY,
        floor_cents=window.floor_cents,
    )
    for amount_case in (
        ForecastAmountCase.PESSIMISTIC,
        ForecastAmountCase.EXPECTED,
        ForecastAmountCase.OPTIMISTIC,
    ):
        transformed = apply_forecast_amount_case(items, amount_case)
        result = project_balances(accounts, transformed, exact_window)
        projected[amount_case] = _balance_points(result.combined_points)

    return evaluate_goal(
        spec,
        projected[ForecastAmountCase.PESSIMISTIC],
        projected[ForecastAmountCase.EXPECTED],
        projected[ForecastAmountCase.OPTIMISTIC],
    )


# Descriptive aliases keep the pure helper discoverable without changing its contract.
evaluate_goal_across_cases = evaluate_goal_cases
evaluate_goal_for_projection_cases = evaluate_goal_cases
