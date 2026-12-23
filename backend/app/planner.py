"""Database boundary for the envelope engine: balances, projection and month close."""

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass

from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app import engine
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
)
from app.schemas import (
    CloseCreate,
    ClosePreview,
    ClosePreviewEnvelope,
    ClosePreviewItem,
    EnvelopeRead,
    ProjectionEnvelopeMonth,
    ProjectionExpense,
    ProjectionMilestone,
    ProjectionMonth,
    ProjectionRead,
)

AUTO_BUFFER_LIMIT_CENTS = 5_000  # differences up to EUR 50 go to the buffer automatically
PALETTE = (
    "#3b5bdb",
    "#e8930c",
    "#7048e8",
    "#0ca5c9",
    "#ff2e7e",
    "#12a87a",
    "#c2255c",
    "#5c940d",
    "#f76707",
    "#1971c2",
)


def bad_request(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=detail)


def not_found(what: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=f"{what} not found")


async def envelopes(session: AsyncSession, *, archived: bool = False) -> list[Envelope]:
    query = select(Envelope).order_by(Envelope.priority, Envelope.id)
    if not archived:
        query = query.where(Envelope.is_archived.is_(False))
    return list((await session.scalars(query)).all())


async def balances(session: AsyncSession, until: dt.date | None = None) -> dict[int, int]:
    """Envelope balances: opening balance plus every move (optionally up to a date)."""
    query = select(Move.envelope_id, func.coalesce(func.sum(Move.amount_cents), 0)).group_by(
        Move.envelope_id
    )
    if until is not None:
        query = query.where(Move.date <= until)
    sums = {row[0]: int(row[1]) for row in (await session.execute(query)).all()}
    rows = (await session.execute(select(Envelope.id, Envelope.opening_balance_cents))).all()
    return {envelope_id: opening + sums.get(envelope_id, 0) for envelope_id, opening in rows}


async def buffer_envelope(session: AsyncSession) -> Envelope:
    buffer = await session.scalar(select(Envelope).where(Envelope.kind == engine.Kind.BUFFER))
    if buffer is None:  # pragma: no cover - created by the migration
        raise RuntimeError("the buffer envelope is missing")
    return buffer


async def get_active_envelope(session: AsyncSession, envelope_id: int) -> Envelope:
    envelope = await session.get(Envelope, envelope_id)
    if envelope is None or envelope.is_archived:
        raise not_found("Envelope")
    return envelope


def read_envelope(envelope: Envelope, balance: int) -> EnvelopeRead:
    read = EnvelopeRead.model_validate(envelope)
    read.balance_cents = balance
    read.locked = envelope.kind == engine.Kind.FIXED_COSTS
    return read


async def next_color(session: AsyncSession) -> str:
    used = set((await session.scalars(select(Envelope.color))).all())
    return next((c for c in PALETTE if c not in used), PALETTE[len(used) % len(PALETTE)])


async def last_close(session: AsyncSession) -> MonthClose | None:
    return await session.scalar(select(MonthClose).order_by(MonthClose.month.desc()).limit(1))


async def month_start_day(session: AsyncSession) -> int:
    day = await session.scalar(select(Household.month_start_day).where(Household.id == 1))
    return day or 1


def first_open_month(latest: MonthClose | None, today: dt.date, start_day: int) -> dt.date:
    if latest is None:
        return engine.period_of(today, start_day)
    return engine.add_months(latest.month, 1)


def month_end(month: dt.date, start_day: int = 1) -> dt.date:
    """Last day of a budget month (9 January for December when months start on the 10th)."""
    return engine.add_months(month, 1).replace(day=start_day) - dt.timedelta(days=1)


@dataclass
class EngineInputs:
    people: list[engine.Person]
    envelopes: list[engine.Envelope]
    planned: list[engine.PlannedItem]
    rows: list[Envelope]
    planned_rows: list[PlannedItem]
    balances: dict[int, int]
    start_day: int


async def engine_inputs(session: AsyncSession) -> EngineInputs:
    rows = await envelopes(session)
    current = await balances(session)
    people = (await session.scalars(select(Person).order_by(Person.sort_order, Person.id))).all()
    planned_rows = list((await session.scalars(select(PlannedItem).order_by(PlannedItem.id))).all())
    active_ids = {row.id for row in rows}
    return EngineInputs(
        people=[engine.Person(p.net_income_cents, p.save_bp) for p in people],
        envelopes=[
            engine.Envelope(
                id=row.id,
                kind=engine.Kind(row.kind),
                mode=engine.Mode(row.rule_mode),
                value=row.rule_value,
                priority=row.priority,
                balance_cents=current.get(row.id, 0),
                target_cents=row.target_cents,
                target_month=row.target_date,
                start_month=row.start_month,
                spend_monthly=row.spend_monthly,
            )
            for row in rows
        ],
        planned=[
            engine.PlannedItem(
                id=item.id,
                direction=engine.Direction(item.direction),
                amount_cents=item.amount_cents,
                date=item.date,
                envelope_id=item.envelope_id,
                repeat=engine.Repeat(item.repeat),
                end_date=item.end_date,
            )
            for item in planned_rows
            if item.envelope_id is None or item.envelope_id in active_ids
        ],
        rows=rows,
        planned_rows=planned_rows,
        balances=current,
        start_day=await month_start_day(session),
    )


# Projection -----------------------------------------------------------------


async def _history(
    session: AsyncSession, rows: list[Envelope], months: int, start_day: int
) -> list[ProjectionMonth]:
    closes = list(
        (
            await session.scalars(
                select(MonthClose).order_by(MonthClose.month.desc()).limit(months)
            )
        ).all()
    )
    closes.reverse()
    if not closes:
        return []
    moves = (await session.scalars(select(Move).order_by(Move.date, Move.id))).all()
    opening = {row.id: row.opening_balance_cents for row in rows}
    result: list[ProjectionMonth] = []
    for close in closes:
        end = month_end(close.month, start_day)
        running = dict(opening)
        by_reason: dict[tuple[int, str], int] = defaultdict(int)
        for move in moves:
            if move.envelope_id not in running or move.date > end:
                continue
            running[move.envelope_id] += move.amount_cents
            if move.close_id == close.id:
                by_reason[(move.envelope_id, move.reason)] += move.amount_cents
        items = [
            ProjectionEnvelopeMonth(
                envelope_id=row.id,
                balance_cents=running[row.id],
                allocated_cents=by_reason[(row.id, "saved")],
                income_cents=by_reason[(row.id, "income")],
                spent_cents=-by_reason[(row.id, "spent")],
                rebalance_cents=by_reason[(row.id, "rebalance")],
            )
            for row in rows
        ]
        result.append(
            ProjectionMonth(
                month=close.month,
                actual=True,
                savings_cents=sum(i.allocated_cents for i in items),
                free_cents=0,
                total_cents=close.actual_total_cents,
                items=items,
            )
        )
    return result


async def projection(session: AsyncSession, months: int, today: dt.date) -> ProjectionRead:
    inputs = await engine_inputs(session)
    latest = await last_close(session)
    start_day = inputs.start_day
    first = first_open_month(latest, today, start_day)
    milestones = list(
        (await session.scalars(select(Milestone).order_by(Milestone.date, Milestone.id))).all()
    )
    active_ids = {row.id for row in inputs.rows}
    milestones = [m for m in milestones if m.envelope_id in active_ids]
    furthest = max((engine.period_of(m.date, start_day) for m in milestones), default=first)
    count = min(60, max(months, engine.months_between(first, furthest)))
    results = engine.project(
        first, count, inputs.people, inputs.envelopes, inputs.planned, start_day
    )

    planned_months = [
        ProjectionMonth(
            month=r.month,
            actual=False,
            savings_cents=r.savings_cents,
            free_cents=r.free_cents,
            total_cents=r.total_cents,
            items=[
                ProjectionEnvelopeMonth(
                    envelope_id=row.envelope_id,
                    balance_cents=row.end_cents,
                    allocated_cents=row.allocated_cents,
                    income_cents=row.income_cents,
                    spent_cents=row.spent_cents,
                    shortfall_cents=row.shortfall_cents,
                )
                for row in r.envelopes
            ],
        )
        for r in results
    ]

    milestone_reads: list[ProjectionMilestone] = []
    for milestone in milestones:
        if engine.period_of(milestone.date, start_day) < first:
            milestone_reads.append(
                ProjectionMilestone(
                    id=milestone.id,
                    envelope_id=milestone.envelope_id,
                    title=milestone.title,
                    date=milestone.date,
                    amount_cents=milestone.amount_cents,
                    projected_cents=None,
                    status="past",
                    extra_per_month_cents=0,
                )
            )
            continue
        rating = engine.evaluate_milestone(
            results, milestone.envelope_id, milestone.date, milestone.amount_cents, start_day
        )
        milestone_reads.append(
            ProjectionMilestone(
                id=milestone.id,
                envelope_id=milestone.envelope_id,
                title=milestone.title,
                date=milestone.date,
                amount_cents=milestone.amount_cents,
                projected_cents=rating.projected_cents,
                status=rating.status,
                extra_per_month_cents=rating.extra_per_month_cents,
            )
        )

    expenses = [
        ProjectionExpense(
            planned_item_id=item.id,
            envelope_id=item.envelope_id,
            title=next(p.title for p in inputs.planned_rows if p.id == item.id),
            month=r.month,
            amount_cents=item.amount_cents,
        )
        for r in results
        for item in inputs.planned
        if item.direction is engine.Direction.OUT
        and item.envelope_id is not None
        and engine.occurrences_in_month(item, r.month, start_day)
    ]

    return ProjectionRead(
        month_start_day=start_day,
        current_month=engine.period_of(today, start_day),
        first_month=first,
        last_closed_month=latest.month if latest else None,
        monthly_savings_cents=engine.monthly_savings_cents(inputs.people),
        envelopes=[read_envelope(row, inputs.balances.get(row.id, 0)) for row in inputs.rows],
        months=[*await _history(session, inputs.rows, 12, start_day), *planned_months],
        milestones=milestone_reads,
        expenses=expenses,
    )


# Month close ----------------------------------------------------------------


async def _open_month_result(
    session: AsyncSession, month: dt.date, today: dt.date
) -> tuple[engine.MonthResult, EngineInputs]:
    if month.day != 1:
        raise bad_request("Use the first day of the month")
    latest = await last_close(session)
    if latest is not None and month != engine.add_months(latest.month, 1):
        raise bad_request(
            f"Close {engine.add_months(latest.month, 1):%B %Y} first; months are closed in order"
        )
    inputs = await engine_inputs(session)
    if month >= engine.period_of(today, inputs.start_day):
        ends = month_end(month, inputs.start_day)
        raise bad_request(
            f"{month:%B %Y} can be closed once it has ended, after {ends.day} {ends:%B}"
        )
    result = engine.simulate_month(
        month, inputs.people, inputs.envelopes, inputs.planned, inputs.start_day
    )
    return result, inputs


async def close_preview(session: AsyncSession, month: dt.date, today: dt.date) -> ClosePreview:
    result, inputs = await _open_month_result(session, month, today)
    titles = {p.id: p.title for p in inputs.planned_rows}
    payouts: list[ClosePreviewItem] = []
    for row in inputs.rows:
        month_row = result.get(row.id)
        if row.spend_monthly and month_row is not None and month_row.allocated_cents:
            payouts.append(
                ClosePreviewItem(
                    planned_item_id=None,
                    envelope_id=row.id,
                    title=row.name,
                    amount_cents=month_row.allocated_cents,
                )
            )
    planned = [
        ClosePreviewItem(
            planned_item_id=item.id,
            envelope_id=item.envelope_id,
            title=titles[item.id],
            amount_cents=item.amount_cents,
        )
        for item in inputs.planned
        if item.direction is engine.Direction.OUT
        and item.envelope_id is not None
        and engine.occurrences_in_month(item, month, inputs.start_day)
    ]
    return ClosePreview(
        month=month,
        savings_cents=result.savings_cents,
        envelopes=[
            ClosePreviewEnvelope(
                envelope_id=row.envelope_id,
                start_cents=row.start_cents,
                income_cents=row.income_cents,
                allocated_cents=row.allocated_cents,
            )
            for row in result.envelopes
        ],
        planned_expenses=[*payouts, *planned],
        auto_buffer_limit_cents=AUTO_BUFFER_LIMIT_CENTS,
    )


async def create_close(
    session: AsyncSession, data: CloseCreate, user_id: int, today: dt.date
) -> MonthClose:
    result, inputs = await _open_month_result(session, data.month, today)
    by_id = {row.id: row for row in inputs.rows}

    account_ids = [b.real_account_id for b in data.balances]
    if len(set(account_ids)) != len(account_ids):
        raise bad_request("Each bank account can only be entered once")
    known = set(
        (await session.scalars(select(RealAccount.id).where(RealAccount.id.in_(account_ids)))).all()
    )
    if known != set(account_ids):
        raise bad_request("Unknown bank account")
    planned_ids = {item.id for item in inputs.planned_rows}
    for spent in data.spent:
        if spent.envelope_id not in by_id:
            raise bad_request("An expense is paid from an unknown envelope")
        if spent.planned_item_id is not None and spent.planned_item_id not in planned_ids:
            raise bad_request("Unknown planned expense")

    actual = sum(b.balance_cents for b in data.balances)
    planned_total = (
        sum(row.before_spend_cents for row in result.envelopes)
        + result.unassigned_cents
        - sum(s.amount_cents for s in data.spent)
    )
    difference = actual - planned_total

    adjustments = [(a.envelope_id, a.amount_cents) for a in data.adjustments if a.amount_cents]
    buffer = await buffer_envelope(session)
    if not adjustments and difference:
        if abs(difference) > AUTO_BUFFER_LIMIT_CENTS:
            raise bad_request(
                "The difference is more than EUR 50: spread it over the flexible envelopes"
            )
        adjustments = [(buffer.id, difference)]
    if sum(amount for _, amount in adjustments) != difference:
        raise bad_request("The adjustments must add up to the difference")
    for envelope_id, _ in adjustments:
        envelope = by_id.get(envelope_id)
        if envelope is None:
            raise bad_request("An adjustment uses an unknown envelope")
        if envelope.kind == engine.Kind.FIXED_COSTS:
            raise bad_request(f"{envelope.name} is locked and cannot be rebalanced")

    close = MonthClose(
        month=data.month,
        actual_total_cents=actual,
        planned_total_cents=planned_total,
        created_by_id=user_id,
    )
    session.add(close)
    await session.flush()
    for b in data.balances:
        session.add(
            CloseBalance(
                close_id=close.id, real_account_id=b.real_account_id, balance_cents=b.balance_cents
            )
        )

    def move(envelope_id: int, amount: int, reason: str, **extra: object) -> None:
        if amount:
            session.add(
                Move(
                    close_id=close.id,
                    envelope_id=envelope_id,
                    amount_cents=amount,
                    reason=reason,
                    date=data.month,
                    **extra,
                )
            )

    for row in result.envelopes:
        move(row.envelope_id, row.allocated_cents, "saved")
        move(row.envelope_id, row.income_cents, "income")
    if result.unassigned_cents:
        move(buffer.id, result.unassigned_cents, "saved")
    for spent in data.spent:
        move(
            spent.envelope_id,
            -spent.amount_cents,
            "spent",
            planned_item_id=spent.planned_item_id,
            note=spent.note,
        )
    for envelope_id, amount in adjustments:
        move(envelope_id, amount, "rebalance")
    await session.commit()
    await session.refresh(close)
    return close


async def delete_latest_close(session: AsyncSession) -> None:
    latest = await last_close(session)
    if latest is None:
        raise not_found("Month close")
    await session.execute(delete(Move).where(Move.close_id == latest.id))
    await session.delete(latest)
    await session.commit()
