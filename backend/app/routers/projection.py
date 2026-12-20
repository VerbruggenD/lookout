"""Projection route: expose the pure projection engine over HTTP.

All planner data is shared, so any authenticated user may read the projection.
The route only loads rows and maps them into the engine's plain dataclasses;
all projection arithmetic stays in ``app.projection``.
"""

from collections.abc import Sequence
from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.allocation_math import (
    AllocationPoint,
    AllocationProjection,
    BackingCashPoint,
    BackingPotPoint,
    BackingPotSeries,
    add_planned_allocations_to_ledger_points,
    planned_allocation_cents,
    project_unallocated_remainders,
)
from app.auth import current_user
from app.balances import derive_current_balance
from app.db import get_session
from app.models import Account, ForecastItem, PotAllocation, User, VirtualAccount
from app.projection import (
    AccountBalance,
    ForecastItemInput,
    ForecastKind,
    Granularity,
    ProjectionPoint,
    ProjectionWindow,
    RecurrenceFrequency,
    RecurrenceRuleInput,
    project_balances,
)
from app.projection_allocation_adapter import prepare_allocation_inputs
from app.schemas import (
    ProjectionAccountRead,
    ProjectionExcludedItemRead,
    ProjectionExclusionReason,
    ProjectionGranularity,
    ProjectionPointRead,
    ProjectionPotRead,
    ProjectionRead,
    RecurrenceRule,
)

router = APIRouter(prefix="/api/projection", tags=["projection"])


def _allocation_projection_reads(
    allocation: AllocationProjection,
) -> tuple[list[ProjectionPotRead], list[ProjectionPointRead]]:
    pots = [
        ProjectionPotRead(
            virtual_account_id=pot.virtual_account_id,
            name="",
            backing_account_id=0,
            backing_account_name="",
            balance_cents=0,
            points=[
                ProjectionPointRead(date=point.date, balance_cents=point.balance_cents)
                for point in pot.points
            ],
        )
        for pot in allocation.pots
    ]
    return pots, [
        ProjectionPointRead(date=point.date, balance_cents=point.balance_cents)
        for point in allocation.unallocated
    ]


# Cap the requested window at ten years (3660 days between start and end, i.e.
# at most 3661 daily points). Larger requests are rejected rather than
# generating a huge series.
MAX_WINDOW_DAYS = 3660


def _to_engine_item(item: ForecastItem) -> ForecastItemInput:
    recurrence_rule: RecurrenceRuleInput | None = None
    if item.recurrence_rule is not None:
        # Rows are validated on write; re-validating here normalizes the JSONB
        # dict into the engine's canonical rule shape.
        rule = RecurrenceRule.model_validate(item.recurrence_rule)
        recurrence_rule = RecurrenceRuleInput(
            frequency=RecurrenceFrequency(rule.frequency.value),
            interval=rule.interval,
            day_of_month=rule.day_of_month,
        )
    return ForecastItemInput(
        id=item.id,
        account_id=item.account_id,
        kind=ForecastKind(item.kind),
        amount_cents=item.amount_cents,
        start_date=item.start_date,
        transfer_to_account_id=item.transfer_to_account_id,
        end_date=item.end_date,
        recurrence_rule=recurrence_rule,
        is_confirmed=item.is_confirmed,
        amount_low_cents=item.amount_low_cents,
        amount_high_cents=item.amount_high_cents,
    )


def _to_point_reads(points: Sequence[ProjectionPoint]) -> list[ProjectionPointRead]:
    return [
        ProjectionPointRead(date=point.date, balance_cents=point.balance_cents) for point in points
    ]


@router.get("", response_model=ProjectionRead)
async def get_projection(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
    start_date: Annotated[date, Query(description="First day of the window (inclusive)")],
    end_date: Annotated[date, Query(description="Last day of the window (inclusive)")],
    granularity: Annotated[ProjectionGranularity, Query()] = ProjectionGranularity.DAILY,
    floor_cents: Annotated[int, Query()] = 0,
) -> ProjectionRead:
    """Project balances for all accounts with a known current balance."""
    if end_date < start_date:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="end_date must not be before start_date",
        )
    if (end_date - start_date).days > MAX_WINDOW_DAYS:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=f"projection window must not exceed {MAX_WINDOW_DAYS} days",
        )

    accounts = list((await session.scalars(select(Account).order_by(Account.id))).all())
    names = {account.id: account.name for account in accounts}
    engine_accounts: list[AccountBalance] = []
    for account in accounts:
        point = await derive_current_balance(session, account.id)
        if point is not None:
            engine_accounts.append(
                AccountBalance(
                    account_id=account.id,
                    balance_cents=point.balance_cents,
                    as_of_date=point.as_of_date,
                )
            )

    items = list((await session.scalars(select(ForecastItem).order_by(ForecastItem.id))).all())
    result = project_balances(
        engine_accounts,
        [_to_engine_item(item) for item in items],
        ProjectionWindow(
            start_date=start_date,
            end_date=end_date,
            granularity=Granularity(granularity.value),
            floor_cents=floor_cents,
        ),
    )

    virtual_accounts = list(
        (await session.scalars(select(VirtualAccount).order_by(VirtualAccount.id))).all()
    )
    allocation_amount = case(
        (PotAllocation.kind == "allocate", PotAllocation.amount_cents),
        else_=-PotAllocation.amount_cents,
    )
    balance_rows = (
        await session.execute(
            select(
                PotAllocation.virtual_account_id, PotAllocation.date, allocation_amount
            ).order_by(PotAllocation.date, PotAllocation.id)
        )
    ).all()
    account_points = {entry.account_id: entry.points for entry in result.accounts}
    pot_points: dict[int, list[ProjectionPointRead]] = {}
    rows_by_pot: dict[int, list[tuple[date, int]]] = {}
    for pot_id, allocation_date, amount in balance_rows:
        rows_by_pot.setdefault(pot_id, []).append((allocation_date, int(amount)))
    pot_balances: dict[int, int] = {}
    for pot in virtual_accounts:
        entries = rows_by_pot.get(pot.id, [])
        total = sum(amount for _, amount in entries)
        pot_balances[pot.id] = total
        points = []
        balance = 0
        index = 0
        for account_point in account_points.get(pot.backing_account_id, []):
            while index < len(entries) and entries[index][0] <= account_point.date:
                balance += entries[index][1]
                index += 1
            points.append(ProjectionPointRead(date=account_point.date, balance_cents=balance))
        pot_points[pot.id] = points

    prepared = await prepare_allocation_inputs(
        session, [_to_engine_item(item) for item in items], start_date, end_date
    )
    occurrences_by_item: dict[int, list] = {}
    for occurrence in prepared.income_occurrences:
        occurrences_by_item.setdefault(occurrence.item_id, []).append(occurrence)
    allocation_events: list[tuple[int, date, int]] = []
    source_items = {item.id: item for item in items}
    for rule in prepared.rules:
        item = source_items.get(rule.source_item_id)
        if item is None:
            continue
        for occurrence in occurrences_by_item.get(rule.source_item_id, []):
            amount = planned_allocation_cents(
                income_cents=occurrence.amount_cents,
                occurrence_date=occurrence.date,
                source_kind=item.kind,
                mode=rule.mode,
                value=rule.value,
                start_date=rule.start_date,
                end_date=rule.end_date,
            )
            if amount is not None:
                allocation_events.append((rule.virtual_account_id, occurrence.date, amount))
    adjusted = add_planned_allocations_to_ledger_points(
        {
            pot_id: [AllocationPoint(point.date, point.balance_cents) for point in points]
            for pot_id, points in pot_points.items()
        },
        allocation_events,
    )
    pot_points = {
        pot_id: [
            ProjectionPointRead(date=point.date, balance_cents=point.balance_cents)
            for point in points
        ]
        for pot_id, points in adjusted.items()
    }
    unallocated_points = project_unallocated_remainders(
        backing_cash_points=[
            BackingCashPoint(point.date, account.account_id, point.balance_cents)
            for account in result.accounts
            for point in account.points
        ],
        pot_series=[
            BackingPotSeries(
                virtual_account_id=pot.id,
                backing_account_id=pot.backing_account_id,
                points=[
                    BackingPotPoint(point.date, point.balance_cents) for point in pot_points[pot.id]
                ],
            )
            for pot in virtual_accounts
        ],
    )

    return ProjectionRead(
        start_date=start_date,
        end_date=end_date,
        granularity=granularity,
        floor_cents=floor_cents,
        accounts=[
            ProjectionAccountRead(
                account_id=entry.account_id,
                name=names[entry.account_id],
                points=_to_point_reads(entry.points),
                min_balance_cents=entry.min_balance_cents,
                min_balance_date=entry.min_balance_date,
                first_below_floor_date=entry.first_below_floor_date,
            )
            for entry in result.accounts
        ],
        combined_points=_to_point_reads(result.combined_points),
        combined_min_balance_cents=result.combined_min_balance_cents,
        combined_min_balance_date=result.combined_min_balance_date,
        combined_first_below_floor_date=result.combined_first_below_floor_date,
        pots=[
            ProjectionPotRead(
                virtual_account_id=pot.id,
                name=pot.name,
                backing_account_id=pot.backing_account_id,
                backing_account_name=names[pot.backing_account_id],
                balance_cents=pot_balances.get(pot.id, 0),
                points=pot_points[pot.id],
            )
            for pot in virtual_accounts
        ],
        unallocated_points=[
            ProjectionPointRead(date=point.date, balance_cents=point.balance_cents)
            for point in unallocated_points
        ],
        excluded=[
            ProjectionExcludedItemRead(
                item_id=entry.item_id,
                reason=ProjectionExclusionReason(entry.reason.value),
            )
            for entry in result.excluded
        ],
    )
