"""Pure planned allocation calculations."""

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import date


def planned_allocation_cents(
    *,
    income_cents: int,
    occurrence_date: date,
    source_kind: str,
    mode: str,
    value: int,
    start_date: date,
    end_date: date | None = None,
) -> int | None:
    """Return the allocation for an eligible income occurrence, else ``None``.

    Percent values are basis points; integer division rounds down to cents.
    """
    if source_kind != "income" or occurrence_date < start_date:
        return None
    if end_date is not None and occurrence_date > end_date:
        return None
    if mode == "fixed":
        return value
    if mode == "percent":
        return income_cents * value // 10_000
    raise ValueError(f"Unsupported allocation mode: {mode}")


@dataclass(frozen=True)
class PlannedAllocationRule:
    """Rule mapping forecast item income into one virtual pot."""

    source_item_id: int
    virtual_account_id: int
    mode: str
    value: int
    start_date: date
    end_date: date | None = None


@dataclass(frozen=True)
class AllocationPoint:
    date: date
    balance_cents: int


def add_planned_allocations_to_ledger_points(
    ledger_points: Mapping[int, Sequence[AllocationPoint]],
    events: Sequence[tuple[int, date, int]],
) -> dict[int, list[AllocationPoint]]:
    """Add each (pot id, occurrence date, cents) event to ledger points from that date onward."""
    deltas: dict[int, dict[date, int]] = {}
    for pot_id, occurrence_date, amount_cents in events:
        by_date = deltas.setdefault(pot_id, {})
        by_date[occurrence_date] = by_date.get(occurrence_date, 0) + amount_cents

    result: dict[int, list[AllocationPoint]] = {}
    for pot_id, points in ledger_points.items():
        running_delta = 0
        pot_events = sorted(deltas.get(pot_id, {}).items())
        event_index = 0
        output = []
        for point in sorted(points, key=lambda point: point.date):
            while event_index < len(pot_events) and pot_events[event_index][0] <= point.date:
                running_delta += pot_events[event_index][1]
                event_index += 1
            output.append(AllocationPoint(point.date, point.balance_cents + running_delta))
        result[pot_id] = output
    return result


@dataclass(frozen=True)
class BackingCashPoint:
    date: date
    backing_account_id: int
    balance_cents: int


@dataclass(frozen=True)
class BackingPotPoint:
    date: date
    balance_cents: int


@dataclass(frozen=True)
class BackingPotSeries:
    virtual_account_id: int
    backing_account_id: int
    points: list[BackingPotPoint]


@dataclass(frozen=True)
class UnallocatedPoint:
    date: date
    backing_account_id: int
    balance_cents: int


def project_unallocated_remainders(
    *,
    backing_cash_points: Sequence[BackingCashPoint],
    pot_series: Sequence[BackingPotSeries],
) -> list[UnallocatedPoint]:
    """Return cash less latest pot balances for each backing-account cash point.

    Pot points are carried forward by date. A pot with no point on or before a cash
    date contributes its earliest (initial) point, even when that point is later.
    Series are assumed nonempty; repeated dates use the last point in input order.
    """
    sorted_series = [
        (series.backing_account_id, sorted(series.points, key=lambda point: point.date))
        for series in pot_series
    ]
    result = []
    for cash in backing_cash_points:
        pot_total = 0
        for account_id, points in sorted_series:
            if account_id != cash.backing_account_id or not points:
                continue
            latest = points[0]
            for point in points:
                if point.date > cash.date:
                    break
                latest = point
            pot_total += latest.balance_cents
        result.append(
            UnallocatedPoint(cash.date, cash.backing_account_id, cash.balance_cents - pot_total)
        )
    return result


@dataclass(frozen=True)
class PotAllocationSeries:
    virtual_account_id: int
    points: list[AllocationPoint]


@dataclass(frozen=True)
class AllocationProjection:
    pots: list[PotAllocationSeries]
    unallocated: list[AllocationPoint]


def project_planned_allocations(
    *,
    initial_unallocated_cents: int,
    initial_pot_balances: dict[int, int],
    income_occurrences: Sequence[tuple[int, date, int]],
    rules: Sequence[PlannedAllocationRule],
    dates: Sequence[date],
) -> AllocationProjection:
    """Project earmarked and unallocated balances while preserving combined cash.

    Income occurrences are (source item id, date, cents). Rule windows are inclusive.
    Multiple rules for an occurrence are applied in input order and capped at remaining income.
    """
    balances = dict(initial_pot_balances)
    for rule in rules:
        balances.setdefault(rule.virtual_account_id, 0)
    unallocated = initial_unallocated_cents
    pot_deltas: dict[date, dict[int, int]] = {}
    unallocated_deltas: dict[date, int] = {}
    for item_id, when, income in income_occurrences:
        remaining = income
        for rule in rules:
            if rule.source_item_id != item_id:
                continue
            amount = planned_allocation_cents(
                income_cents=income,
                occurrence_date=when,
                source_kind="income",
                mode=rule.mode,
                value=rule.value,
                start_date=rule.start_date,
                end_date=rule.end_date,
            )
            if amount is not None:
                amount = min(max(amount, 0), remaining)
                remaining -= amount
                daily_deltas = pot_deltas.setdefault(when, {})
                daily_deltas[rule.virtual_account_id] = (
                    daily_deltas.get(rule.virtual_account_id, 0) + amount
                )
        unallocated_deltas[when] = unallocated_deltas.get(when, 0) + remaining
    pot_series = []
    for pot_id, balance in sorted(balances.items()):
        points = []
        for day in dates:
            balance += pot_deltas.get(day, {}).get(pot_id, 0)
            points.append(AllocationPoint(day, balance))
        pot_series.append(PotAllocationSeries(pot_id, points))
    unallocated_points = []
    for day in dates:
        unallocated += unallocated_deltas.get(day, 0)
        unallocated_points.append(AllocationPoint(day, unallocated))
    return AllocationProjection(pot_series, unallocated_points)
