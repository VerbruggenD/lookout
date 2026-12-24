"""Pure monthly envelope engine: the savings waterfall, planned items and milestones.

No database, no HTTP and no clock: callers pass plain dataclasses and the first
month. All amounts are integer cents; percentages are basis points (10000 = 100%).

Each month:

1. Savings = sum of (net income x save %) + planned incomes without an envelope.
2. Planned incomes with an envelope go straight into that envelope.
3. Locked envelopes (fixed costs) take their fixed amount, in priority order.
4. Free savings = what is left. Flexible fixed and percent envelopes take their
   amount in priority order; every percent is a share of that same free total.
5. Remainder envelopes split what is left evenly.
6. The buffer envelope takes the rest.
7. Envelopes that pay out every month (a loan) spend what they received;
   planned expenses are paid from their envelope.

Months are budget months: with a start day of 10, "December" runs from
10 December to 9 January, so both pay days and the loan fall in one month.

Envelopes with a target never receive more than they need to reach it.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field, replace
from datetime import date
from enum import StrEnum

BP_SCALE = 10_000
CLOSE_RATIO_BP = 9_000  # a milestone at 90% or more of its target is "close"


class Kind(StrEnum):
    FIXED_COSTS = "fixed_costs"
    SAVINGS_GOAL = "savings_goal"
    ONE_TIME_PURCHASE = "one_time_purchase"
    BUFFER = "buffer"


class Mode(StrEnum):
    FIXED = "fixed"
    PERCENT = "percent"
    REMAINDER = "remainder"
    NONE = "none"


class Direction(StrEnum):
    IN = "in"
    OUT = "out"


class Repeat(StrEnum):
    NONE = "none"
    MONTHLY = "monthly"
    YEARLY = "yearly"


class MilestoneStatus(StrEnum):
    REACHED = "reached"
    CLOSE = "close"
    SHORT = "short"
    OUTSIDE = "outside"  # not inside the projected months


@dataclass(frozen=True)
class Person:
    net_income_cents: int
    save_bp: int


@dataclass(frozen=True)
class Envelope:
    id: int
    kind: Kind
    mode: Mode
    value: int
    priority: int
    balance_cents: int = 0
    target_cents: int | None = None
    target_month: date | None = None
    start_date: date | None = None  # saves from the budget month of this day
    spend_monthly: bool = False  # fixed costs paid out every month (a loan), not saved

    @property
    def locked(self) -> bool:
        return self.kind is Kind.FIXED_COSTS


@dataclass(frozen=True)
class PlannedItem:
    id: int
    direction: Direction
    amount_cents: int
    date: date
    envelope_id: int | None = None
    repeat: Repeat = Repeat.NONE
    end_date: date | None = None


@dataclass
class EnvelopeMonth:
    envelope_id: int
    start_cents: int
    income_cents: int = 0
    allocated_cents: int = 0
    spent_cents: int = 0
    shortfall_cents: int = 0
    rebalance_cents: int = 0  # a finished purchase's leftover moving to the buffer (signed)

    @property
    def before_spend_cents(self) -> int:
        return self.start_cents + self.income_cents + self.allocated_cents

    @property
    def end_cents(self) -> int:
        return self.before_spend_cents - self.spent_cents + self.rebalance_cents


@dataclass
class MonthResult:
    month: date
    savings_cents: int
    free_cents: int
    unassigned_cents: int
    envelopes: list[EnvelopeMonth] = field(default_factory=list)

    def get(self, envelope_id: int) -> EnvelopeMonth | None:
        return next((e for e in self.envelopes if e.envelope_id == envelope_id), None)

    @property
    def total_cents(self) -> int:
        return sum(e.end_cents for e in self.envelopes) + self.unassigned_cents


@dataclass(frozen=True)
class MilestoneResult:
    projected_cents: int | None
    status: MilestoneStatus
    extra_per_month_cents: int


def month_start(day: date) -> date:
    return day.replace(day=1)


def period_of(day: date, start_day: int = 1) -> date:
    """The budget month a date belongs to, as the first day of that month.

    With ``start_day`` 10, "December" runs from 10 December to 9 January, so
    5 January belongs to December and 10 January to January.
    """
    if day.day >= start_day:
        return month_start(day)
    return add_months(month_start(day), -1)


def add_months(month: date, count: int) -> date:
    index = month.year * 12 + month.month - 1 + count
    return date(index // 12, index % 12 + 1, 1)


def months_between(first: date, last: date) -> int:
    """Number of months from ``first`` to ``last``, counting both (0 if last < first)."""
    return max(0, (last.year - first.year) * 12 + last.month - first.month + 1)


def occurrences_in_month(item: PlannedItem, month: date, start_day: int = 1) -> int:
    """How often the item happens in budget month ``month`` (0 or 1)."""
    first = period_of(item.date, start_day)
    if month < first:
        return 0
    if item.end_date is not None and month > period_of(item.end_date, start_day):
        return 0
    if item.repeat is Repeat.NONE:
        return 1 if month == first else 0
    if item.repeat is Repeat.YEARLY:
        return 1 if month.month == first.month else 0
    return 1


def monthly_savings_cents(people: Iterable[Person]) -> int:
    return sum(p.net_income_cents * p.save_bp // BP_SCALE for p in people)


def goal_month(envelope: Envelope, start_day: int = 1) -> date | None:
    """The budget month a goal or purchase ends in; ``None`` when it never ends."""
    if envelope.kind not in (Kind.SAVINGS_GOAL, Kind.ONE_TIME_PURCHASE):
        return None
    if envelope.target_month is None:
        return None
    return period_of(envelope.target_month, start_day)


def _active(envelope: Envelope, month: date, start_day: int) -> bool:
    if envelope.start_date is not None and month < period_of(envelope.start_date, start_day):
        return False
    ends = goal_month(envelope, start_day)
    return ends is None or month <= ends


def _room(envelope: Envelope, row: EnvelopeMonth) -> int | None:
    if envelope.target_cents is None or envelope.kind not in (
        Kind.SAVINGS_GOAL,
        Kind.ONE_TIME_PURCHASE,
    ):
        return None
    return max(0, envelope.target_cents - row.before_spend_cents)


def _capped(want: int, room: int | None) -> int:
    return want if room is None else min(want, room)


def simulate_month(
    month: date,
    people: Sequence[Person],
    envelopes: Sequence[Envelope],
    planned: Sequence[PlannedItem],
    start_day: int = 1,
) -> MonthResult:
    """Run the waterfall for one budget month, starting from each envelope's balance."""
    month = month_start(month)

    def active(envelope: Envelope) -> bool:
        return _active(envelope, month, start_day)

    def occurs(item: PlannedItem) -> int:
        return occurrences_in_month(item, month, start_day)

    ordered = sorted(envelopes, key=lambda e: (e.priority, e.id))
    rows = {e.id: EnvelopeMonth(e.id, e.balance_cents) for e in ordered}

    left = monthly_savings_cents(people)
    for item in planned:
        count = occurs(item)
        if not count or item.direction is not Direction.IN:
            continue
        if item.envelope_id is None:
            left += item.amount_cents * count
        elif item.envelope_id in rows:
            rows[item.envelope_id].income_cents += item.amount_cents * count
    savings = left

    def give(envelope: Envelope, want: int) -> None:
        nonlocal left
        row = rows[envelope.id]
        want = _capped(want, _room(envelope, row))
        given = min(want, left)
        row.allocated_cents += given
        row.shortfall_cents += want - given
        left -= given

    for envelope in ordered:
        if envelope.locked and envelope.mode is Mode.FIXED and active(envelope):
            give(envelope, envelope.value)

    free = left
    for envelope in ordered:
        if envelope.locked or not active(envelope):
            continue
        if envelope.mode is Mode.FIXED:
            give(envelope, envelope.value)
        elif envelope.mode is Mode.PERCENT:
            give(envelope, free * envelope.value // BP_SCALE)

    sharing = [e for e in ordered if not e.locked and e.mode is Mode.REMAINDER and active(e)]
    while sharing and left > 0:
        base, extra = divmod(left, len(sharing))
        for index, envelope in enumerate(sharing):
            row = rows[envelope.id]
            share = _capped(base + (1 if index < extra else 0), _room(envelope, row))
            row.allocated_cents += share
            left -= share
        sharing = [e for e in sharing if _room(e, rows[e.id]) != 0]

    buffer = next((e for e in ordered if e.kind is Kind.BUFFER), None)
    if buffer is not None and left > 0:
        rows[buffer.id].allocated_cents += left
        left = 0

    for envelope in ordered:
        if envelope.spend_monthly:
            rows[envelope.id].spent_cents += rows[envelope.id].allocated_cents
    for item in planned:
        count = occurs(item)
        if count and item.direction is Direction.OUT and item.envelope_id in rows:
            rows[item.envelope_id].spent_cents += item.amount_cents * count

    # A goal ends in its month: a savings goal (a vacation) spends what it holds;
    # whatever a purchase has left after buying moves to the buffer.
    for envelope in ordered:
        if goal_month(envelope, start_day) != month:
            continue
        row = rows[envelope.id]
        rest = row.end_cents
        if rest <= 0:
            continue
        if envelope.kind is Kind.SAVINGS_GOAL or buffer is None:
            row.spent_cents += rest
        else:
            row.rebalance_cents -= rest
            rows[buffer.id].rebalance_cents += rest

    return MonthResult(month, savings, free, left, [rows[e.id] for e in ordered])


def project(
    first_month: date,
    months: int,
    people: Sequence[Person],
    envelopes: Sequence[Envelope],
    planned: Sequence[PlannedItem],
    start_day: int = 1,
) -> list[MonthResult]:
    """Simulate ``months`` consecutive budget months, carrying every balance forward."""
    current = list(envelopes)
    results: list[MonthResult] = []
    month = month_start(first_month)
    for _ in range(months):
        result = simulate_month(month, people, current, planned, start_day)
        results.append(result)
        ends = {row.envelope_id: row.end_cents for row in result.envelopes}
        current = [replace(e, balance_cents=ends[e.id]) for e in current]
        month = add_months(month, 1)
    return results


def evaluate_milestone(
    results: Sequence[MonthResult],
    envelope_id: int,
    day: date,
    amount_cents: int,
    start_day: int = 1,
) -> MilestoneResult:
    """Rate a milestone on the envelope's balance in its month, before that month's expenses."""
    month = period_of(day, start_day)
    result = next((r for r in results if r.month == month), None)
    row = result.get(envelope_id) if result is not None else None
    if result is None or row is None:
        return MilestoneResult(None, MilestoneStatus.OUTSIDE, 0)
    projected = row.before_spend_cents
    if projected >= amount_cents:
        return MilestoneResult(projected, MilestoneStatus.REACHED, 0)
    gap = amount_cents - projected
    months_left = months_between(results[0].month, month)
    extra = -(-gap // months_left)  # ceiling division
    status = (
        MilestoneStatus.CLOSE
        if projected * BP_SCALE >= amount_cents * CLOSE_RATIO_BP
        else MilestoneStatus.SHORT
    )
    return MilestoneResult(projected, status, extra)


def suggested_monthly_cents(
    target_cents: int, balance_cents: int, first: date, due: date, start_day: int = 1
) -> int:
    """Monthly amount that reaches ``target_cents`` by the budget month of ``due``."""
    months = months_between(month_start(first), period_of(due, start_day))
    gap = max(0, target_cents - balance_cents)
    if months == 0:
        return gap
    return -(-gap // months)
