"""Pure projection engine: expand forecast occurrences and project balances.

This module has no database or HTTP dependencies. The router layer feeds plain
dataclasses built from ORM rows, which keeps the arithmetic easy to unit test.
"""

from __future__ import annotations

import calendar
from collections.abc import Sequence
from dataclasses import dataclass, replace
from datetime import date, timedelta
from enum import StrEnum


class ForecastKind(StrEnum):
    """The three kinds of planned cash flow."""

    INCOME = "income"
    EXPENSE = "expense"
    TRANSFER = "transfer"


class ForecastAmountCase(StrEnum):
    """A forecast amount scenario."""

    EXPECTED = "expected"
    PESSIMISTIC = "pessimistic"
    OPTIMISTIC = "optimistic"


class RecurrenceFrequency(StrEnum):
    """Supported recurrence frequencies."""

    WEEKLY = "weekly"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class Granularity(StrEnum):
    """Sampling granularity of the projected balance series."""

    DAILY = "daily"
    WEEKLY = "weekly"


class ExclusionReason(StrEnum):
    """Why a forecast item was left out of the projection."""

    ACCOUNT_BALANCE_UNKNOWN = "account_balance_unknown"
    TRANSFER_SOURCE_BALANCE_UNKNOWN = "transfer_source_balance_unknown"
    TRANSFER_TARGET_BALANCE_UNKNOWN = "transfer_target_balance_unknown"


@dataclass(frozen=True)
class AccountBalance:
    """A known starting balance for one account, as of a snapshot date."""

    account_id: int
    balance_cents: int
    as_of_date: date


@dataclass(frozen=True)
class RecurrenceRuleInput:
    """The canonical recurrence shape, mirroring ``forecast_items.recurrence_rule``."""

    frequency: RecurrenceFrequency
    interval: int = 1
    day_of_month: int | None = None


@dataclass(frozen=True)
class ForecastItemInput:
    """The fields of a forecast item needed for projection."""

    id: int
    account_id: int
    kind: ForecastKind
    amount_cents: int
    start_date: date
    transfer_to_account_id: int | None = None
    end_date: date | None = None
    recurrence_rule: RecurrenceRuleInput | None = None
    is_confirmed: bool = False
    amount_low_cents: int | None = None
    amount_high_cents: int | None = None
    slack_days: int = 0
    occurrence_offset_days: int = 0


@dataclass(frozen=True)
class ProjectionWindow:
    """The requested date range, sampling cadence, and low-balance floor."""

    start_date: date
    end_date: date
    granularity: Granularity = Granularity.DAILY
    floor_cents: int = 0


@dataclass(frozen=True)
class ProjectionPoint:
    """One sampled date and the projected balance on that date."""

    date: date
    balance_cents: int


@dataclass(frozen=True)
class ExcludedItem:
    """A forecast item that could not be projected, with a machine-readable reason."""

    item_id: int
    reason: ExclusionReason


@dataclass(frozen=True)
class AccountProjection:
    """Projected series and summary figures for one account with a known balance."""

    account_id: int
    points: list[ProjectionPoint]
    min_balance_cents: int
    min_balance_date: date
    first_below_floor_date: date | None


@dataclass(frozen=True)
class ProjectionResult:
    """Projection output for all known-balance accounts and their combined total."""

    accounts: list[AccountProjection]
    combined_points: list[ProjectionPoint]
    combined_min_balance_cents: int | None
    combined_min_balance_date: date | None
    combined_first_below_floor_date: date | None
    excluded: list[ExcludedItem]


@dataclass(frozen=True)
class IncomeOccurrence:
    """A forecast income occurrence exposed for downstream pure rules."""

    item_id: int
    date: date
    amount_cents: int


def apply_forecast_amount_case(
    items: Sequence[ForecastItemInput],
    case: ForecastAmountCase,
) -> list[ForecastItemInput]:
    """Return copied forecast items with amounts adjusted for a scenario.

    Missing bounds fall back to the entered amount, and transfers are unchanged.
    Pessimistic and optimistic cases delay and advance unconfirmed income by its
    slack, respectively; confirmed items never vary.
    """
    amount_case = ForecastAmountCase(case)
    transformed: list[ForecastItemInput] = []
    for item in items:
        amount = item.amount_cents
        occurrence_offset_days = item.occurrence_offset_days
        if not item.is_confirmed and amount_case is not ForecastAmountCase.EXPECTED:
            kind = ForecastKind(item.kind)
            if kind is not ForecastKind.TRANSFER:
                use_low = (kind is ForecastKind.INCOME) == (
                    amount_case is ForecastAmountCase.PESSIMISTIC
                )
                bound = item.amount_low_cents if use_low else item.amount_high_cents
                amount = item.amount_cents if bound is None else bound
                if kind is ForecastKind.INCOME and item.slack_days:
                    occurrence_offset_days += (
                        item.slack_days
                        if amount_case is ForecastAmountCase.PESSIMISTIC
                        else -item.slack_days
                    )
        transformed.append(
            replace(
                item,
                amount_cents=amount,
                occurrence_offset_days=occurrence_offset_days,
            )
        )
    return transformed


def expand_income_occurrences(
    items: Sequence[ForecastItemInput], window_start: date, window_end: date
) -> list[IncomeOccurrence]:
    """Return income occurrences in an inclusive window, in input/date order."""
    return [
        IncomeOccurrence(item.id, occurrence_date, item.amount_cents)
        for item in items
        if item.kind is ForecastKind.INCOME
        for occurrence_date in expand_occurrences(item, window_start, window_end)
    ]


def expand_occurrences(
    item: ForecastItemInput,
    window_start: date,
    window_end: date,
) -> list[date]:
    """Expand an item into its occurrence dates inside the inclusive window.

    Occurrences never fall before ``item.start_date`` or after ``item.end_date``
    (when present). Monthly and yearly occurrences clamp to the last day of a
    shorter month without drifting their anchor day. Scenario offsets shift
    each occurrence after recurrence expansion.
    """
    if window_end < window_start:
        return []

    target_start, target_end = window_start, window_end
    source_start = _shift_date(target_start, -item.occurrence_offset_days)
    source_end = _shift_date(target_end, -item.occurrence_offset_days)
    lower = max(source_start, item.start_date)
    upper = source_end if item.end_date is None else min(source_end, item.end_date)
    if upper < lower:
        return []

    rule = item.recurrence_rule
    if rule is None:
        occurrences = [item.start_date] if lower <= item.start_date <= upper else []
        return [
            shifted
            for occurrence in occurrences
            if target_start
            <= (shifted := _shift_date(occurrence, item.occurrence_offset_days))
            <= target_end
        ]

    try:
        frequency = RecurrenceFrequency(rule.frequency)
    except ValueError as exc:
        raise ValueError(f"unknown recurrence frequency: {rule.frequency!r}") from exc
    interval = rule.interval
    if interval < 1:
        raise ValueError("recurrence interval must be at least 1")
    if rule.day_of_month is not None:
        if not 1 <= rule.day_of_month <= 31:
            raise ValueError("day_of_month must be between 1 and 31")
        if frequency is RecurrenceFrequency.WEEKLY:
            raise ValueError("day_of_month is only allowed for monthly or yearly recurrence")

    if frequency is RecurrenceFrequency.WEEKLY:
        occurrences = _weekly_occurrences(item.start_date, interval, lower, upper)
    elif frequency is RecurrenceFrequency.MONTHLY:
        anchor_day = rule.day_of_month if rule.day_of_month is not None else item.start_date.day
        occurrences = _monthly_occurrences(item.start_date, anchor_day, interval, lower, upper)
    else:
        anchor_day = rule.day_of_month if rule.day_of_month is not None else item.start_date.day
        occurrences = _yearly_occurrences(item.start_date, anchor_day, interval, lower, upper)
    return [
        shifted
        for occurrence in occurrences
        if (
            target_start
            <= (shifted := _shift_date(occurrence, item.occurrence_offset_days))
            <= target_end
        )
    ]


def _shift_date(day: date, offset_days: int) -> date:
    try:
        return day + timedelta(days=offset_days)
    except OverflowError:
        return date.max if offset_days > 0 else date.min


def _weekly_occurrences(
    start: date,
    interval: int,
    lower: date,
    upper: date,
) -> list[date]:
    step_days = 7 * interval
    skipped = 0 if start >= lower else (lower - start).days
    steps = (skipped + step_days - 1) // step_days
    offset_days = steps * step_days
    if offset_days > (upper - start).days:
        return []

    candidate = start + timedelta(days=offset_days)
    occurrences: list[date] = []
    while True:
        occurrences.append(candidate)
        remaining_days = (upper - candidate).days
        if remaining_days < step_days:
            break
        candidate += timedelta(days=step_days)
    return occurrences


def _monthly_occurrences(
    start: date,
    anchor_day: int,
    interval: int,
    lower: date,
    upper: date,
) -> list[date]:
    occurrences: list[date] = []
    step = 0
    while True:
        month_index = start.year * 12 + (start.month - 1) + step * interval
        year, zero_based_month = divmod(month_index, 12)
        month = zero_based_month + 1
        if year > 9999 or year > upper.year:
            break
        if year == upper.year and month > upper.month:
            break
        day = min(anchor_day, calendar.monthrange(year, month)[1])
        candidate = date(year, month, day)
        if candidate > upper:
            break
        if candidate >= lower:
            occurrences.append(candidate)
        step += 1
    return occurrences


def _yearly_occurrences(
    start: date,
    anchor_day: int,
    interval: int,
    lower: date,
    upper: date,
) -> list[date]:
    occurrences: list[date] = []
    step = 0
    while True:
        year = start.year + step * interval
        if year > 9999 or year > upper.year:
            break
        day = min(anchor_day, calendar.monthrange(year, start.month)[1])
        candidate = date(year, start.month, day)
        if candidate > upper:
            break
        if candidate >= lower:
            occurrences.append(candidate)
        step += 1
    return occurrences


def project_balances(
    accounts: Sequence[AccountBalance],
    items: Sequence[ForecastItemInput],
    window: ProjectionWindow,
) -> ProjectionResult:
    """Project balances per account and combined over the requested window.

    Accounts without an entry in ``accounts`` have no known balance: items
    touching them are excluded as a whole rather than treated as zero. Each
    account's occurrence cutoff uses that account's own ``as_of_date``, except
    a transfer, whose two legs share the later of their two snapshot dates.
    """
    if window.end_date < window.start_date:
        raise ValueError("projection window end_date must not be before start_date")

    balances_by_account = {account.account_id: account for account in accounts}
    if len(balances_by_account) != len(accounts):
        raise ValueError("duplicate account_id in accounts")

    point_dates = _point_dates(window)
    deltas, excluded = _collect_deltas(balances_by_account, items, window)

    account_projections: list[AccountProjection] = []
    for account_id in sorted(balances_by_account):
        account = balances_by_account[account_id]
        account_deltas = sorted(deltas.get(account_id, {}).items())
        points = _build_points(account.balance_cents, account_deltas, point_dates)
        minimum = _minimum_point(points)
        account_projections.append(
            AccountProjection(
                account_id=account_id,
                points=points,
                min_balance_cents=minimum.balance_cents,
                min_balance_date=minimum.date,
                first_below_floor_date=_first_below_floor_date(points, window.floor_cents),
            )
        )

    combined_points: list[ProjectionPoint] = []
    if account_projections:
        for index, point_date in enumerate(point_dates):
            combined_points.append(
                ProjectionPoint(
                    date=point_date,
                    balance_cents=sum(
                        projection.points[index].balance_cents for projection in account_projections
                    ),
                )
            )

    combined_min, combined_min_date, combined_first_below = _summarize(
        combined_points, window.floor_cents
    )
    return ProjectionResult(
        accounts=account_projections,
        combined_points=combined_points,
        combined_min_balance_cents=combined_min,
        combined_min_balance_date=combined_min_date,
        combined_first_below_floor_date=combined_first_below,
        excluded=excluded,
    )


def _point_dates(window: ProjectionWindow) -> list[date]:
    granularity = Granularity(window.granularity)
    if granularity is Granularity.WEEKLY:
        dates: list[date] = []
        current = window.start_date
        while current <= window.end_date:
            dates.append(current)
            if (window.end_date - current).days < 7:
                break
            current += timedelta(days=7)
        if dates[-1] != window.end_date:
            dates.append(window.end_date)
        return dates

    days = (window.end_date - window.start_date).days
    return [window.start_date + timedelta(days=offset) for offset in range(days + 1)]


def projection_dates(window: ProjectionWindow) -> list[date]:
    """Return the sampling dates for a projection window."""
    return _point_dates(window)


def _collect_deltas(
    balances_by_account: dict[int, AccountBalance],
    items: Sequence[ForecastItemInput],
    window: ProjectionWindow,
) -> tuple[dict[int, dict[date, int]], list[ExcludedItem]]:
    deltas: dict[int, dict[date, int]] = {}
    excluded: list[ExcludedItem] = []

    for item in sorted(items, key=lambda candidate: candidate.id):
        kind = ForecastKind(item.kind)
        source = balances_by_account.get(item.account_id)

        if kind is ForecastKind.TRANSFER:
            if source is None:
                excluded.append(
                    ExcludedItem(item.id, ExclusionReason.TRANSFER_SOURCE_BALANCE_UNKNOWN)
                )
                continue
            target = (
                balances_by_account.get(item.transfer_to_account_id)
                if item.transfer_to_account_id is not None
                else None
            )
            if target is None:
                excluded.append(
                    ExcludedItem(item.id, ExclusionReason.TRANSFER_TARGET_BALANCE_UNKNOWN)
                )
                continue
            # Apply both legs against one cutoff so a transfer can never change
            # the combined total when the two snapshots have different dates.
            transfer_cutoff = max(source.as_of_date, target.as_of_date)
            for occurrence_date in expand_occurrences(item, window.start_date, window.end_date):
                if occurrence_date > transfer_cutoff:
                    _add_delta(deltas, source.account_id, occurrence_date, -item.amount_cents)
                    _add_delta(deltas, target.account_id, occurrence_date, item.amount_cents)
            continue

        if source is None:
            excluded.append(ExcludedItem(item.id, ExclusionReason.ACCOUNT_BALANCE_UNKNOWN))
            continue

        signed_amount = item.amount_cents if kind is ForecastKind.INCOME else -item.amount_cents
        for occurrence_date in expand_occurrences(item, window.start_date, window.end_date):
            if occurrence_date > source.as_of_date:
                _add_delta(deltas, source.account_id, occurrence_date, signed_amount)

    return deltas, excluded


def _add_delta(
    deltas: dict[int, dict[date, int]],
    account_id: int,
    occurrence_date: date,
    amount_cents: int,
) -> None:
    account_deltas = deltas.setdefault(account_id, {})
    account_deltas[occurrence_date] = account_deltas.get(occurrence_date, 0) + amount_cents


def _build_points(
    starting_balance_cents: int,
    deltas: list[tuple[date, int]],
    point_dates: list[date],
) -> list[ProjectionPoint]:
    points: list[ProjectionPoint] = []
    running_balance = starting_balance_cents
    delta_index = 0
    for point_date in point_dates:
        while delta_index < len(deltas) and deltas[delta_index][0] <= point_date:
            running_balance += deltas[delta_index][1]
            delta_index += 1
        points.append(ProjectionPoint(date=point_date, balance_cents=running_balance))
    return points


def _minimum_point(points: list[ProjectionPoint]) -> ProjectionPoint:
    minimum = points[0]
    for point in points[1:]:
        if point.balance_cents < minimum.balance_cents:
            minimum = point
    return minimum


def _first_below_floor_date(
    points: list[ProjectionPoint],
    floor_cents: int,
) -> date | None:
    return next(
        (point.date for point in points if point.balance_cents < floor_cents),
        None,
    )


def _summarize(
    points: list[ProjectionPoint],
    floor_cents: int,
) -> tuple[int | None, date | None, date | None]:
    if not points:
        return None, None, None
    minimum = _minimum_point(points)
    return (
        minimum.balance_cents,
        minimum.date,
        _first_below_floor_date(points, floor_cents),
    )
