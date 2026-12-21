"""Projection route: expose the pure projection engine over HTTP.

All planner data is shared, so any authenticated user may read the projection.
The route only loads rows and maps them into the engine's plain dataclasses;
all projection arithmetic stays in ``app.projection``.
"""

from collections.abc import Sequence
from datetime import date, timedelta
from typing import Annotated, cast

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import case, desc, select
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
from app.goal_evaluation import BalancePoint, GoalSpec, GoalType, evaluate_goal
from app.models import Account, AgendaEntry, ForecastItem, PotAllocation, User, VirtualAccount
from app.projection import (
    AccountBalance,
    ForecastAmountCase,
    ForecastItemInput,
    ForecastKind,
    Granularity,
    ProjectionPoint,
    ProjectionWindow,
    RecurrenceFrequency,
    RecurrenceRuleInput,
    apply_forecast_amount_case,
    project_balances,
    projection_dates,
)
from app.projection_allocation_adapter import prepare_allocation_inputs
from app.schemas import (
    ProjectionAccountRead,
    ProjectionExcludedItemRead,
    ProjectionExclusionReason,
    ProjectionGoalCaseRead,
    ProjectionGoalRead,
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
        slack_days=item.slack_days,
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
    default_pot_dates = projection_dates(
        ProjectionWindow(
            start_date=start_date,
            end_date=end_date,
            granularity=Granularity(granularity.value),
            floor_cents=floor_cents,
        )
    )
    prepared = await prepare_allocation_inputs(
        session, [_to_engine_item(item) for item in items], start_date, end_date
    )
    for pot in virtual_accounts:
        entries = rows_by_pot.get(pot.id, [])
        pot_dates = default_pot_dates
        if pot.backing_account_id not in account_points and not prepared.rules:
            pot_dates = [
                start_date + timedelta(days=offset)
                for offset in (0, 7, 14)
                if start_date + timedelta(days=offset) <= end_date
            ]
        pot_entries_through_end = [
            (entry_date, amount)
            for entry_date, amount in entries
            if entry_date <= (pot_dates[-1] if pot_dates else end_date)
        ]
        pot_balances[pot.id] = sum(amount for _, amount in pot_entries_through_end)
        points = []
        balance = 0
        index = 0
        for point_date in pot_dates:
            while index < len(entries) and entries[index][0] <= point_date:
                balance += entries[index][1]
                index += 1
            points.append(ProjectionPointRead(date=point_date, balance_cents=balance))
        pot_points[pot.id] = points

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

    agenda_goals = list(
        (
            await session.scalars(
                select(AgendaEntry)
                .where(AgendaEntry.goal_type != "none")
                .order_by(desc(AgendaEntry.priority), AgendaEntry.date, AgendaEntry.id)
            )
        ).all()
    )
    goal_reads: list[ProjectionGoalRead] = []
    engine_items = [_to_engine_item(item) for item in items]
    for entry in agenda_goals:
        if entry.goal_type not in ("pot_target", "cash_check", "floor"):
            continue
        goal_type = cast(GoalType, entry.goal_type)
        case_points: dict[ForecastAmountCase, tuple[BalancePoint, ...]] = {}
        for amount_case in (
            ForecastAmountCase.PESSIMISTIC,
            ForecastAmountCase.EXPECTED,
            ForecastAmountCase.OPTIMISTIC,
        ):
            transformed = apply_forecast_amount_case(engine_items, amount_case)
            case_result = project_balances(
                engine_accounts,
                transformed,
                ProjectionWindow(
                    start_date=start_date,
                    end_date=end_date,
                    granularity=Granularity.DAILY,
                    floor_cents=floor_cents,
                ),
            )

            case_prepared = await prepare_allocation_inputs(
                session, transformed, start_date, end_date
            )
            case_occurrences: dict[int, list] = {}
            for occurrence in case_prepared.income_occurrences:
                case_occurrences.setdefault(occurrence.item_id, []).append(occurrence)
            case_allocation_events: list[tuple[int, date, int]] = []
            for rule in case_prepared.rules:
                source_item = source_items.get(rule.source_item_id)
                if source_item is None:
                    continue
                for occurrence in case_occurrences.get(rule.source_item_id, []):
                    amount = planned_allocation_cents(
                        income_cents=occurrence.amount_cents,
                        occurrence_date=occurrence.date,
                        source_kind=source_item.kind,
                        mode=rule.mode,
                        value=rule.value,
                        start_date=rule.start_date,
                        end_date=rule.end_date,
                    )
                    if amount is not None:
                        case_allocation_events.append(
                            (rule.virtual_account_id, occurrence.date, amount)
                        )

            case_ledger_pot_points: dict[int, list[AllocationPoint]] = {}
            case_dates = projection_dates(
                ProjectionWindow(
                    start_date=start_date,
                    end_date=end_date,
                    granularity=Granularity.DAILY,
                    floor_cents=floor_cents,
                )
            )
            for pot in virtual_accounts:
                pot_entries = rows_by_pot.get(pot.id, [])
                pot_balance = 0
                pot_index = 0
                ledger_points: list[AllocationPoint] = []
                for point_date in case_dates:
                    while pot_index < len(pot_entries) and pot_entries[pot_index][0] <= point_date:
                        pot_balance += pot_entries[pot_index][1]
                        pot_index += 1
                    ledger_points.append(AllocationPoint(point_date, pot_balance))
                case_ledger_pot_points[pot.id] = ledger_points

            case_pot_points = add_planned_allocations_to_ledger_points(
                {
                    pot_id: [AllocationPoint(point.date, point.balance_cents) for point in points]
                    for pot_id, points in case_ledger_pot_points.items()
                },
                case_allocation_events,
            )

            if entry.target_virtual_account_id is not None:
                source_points = case_pot_points.get(entry.target_virtual_account_id, [])
            elif entry.target_account_id is not None:
                case_unallocated = project_unallocated_remainders(
                    backing_cash_points=[
                        BackingCashPoint(point.date, account.account_id, point.balance_cents)
                        for account in case_result.accounts
                        for point in account.points
                    ],
                    pot_series=[
                        BackingPotSeries(
                            virtual_account_id=pot.id,
                            backing_account_id=pot.backing_account_id,
                            points=[
                                BackingPotPoint(
                                    point.date,
                                    point.balance_cents,
                                )
                                for point in case_pot_points[pot.id]
                            ],
                        )
                        for pot in virtual_accounts
                    ],
                )
                source_points = [
                    point
                    for point in case_unallocated
                    if point.backing_account_id == entry.target_account_id
                ]
            else:
                source_points = case_result.combined_points

            case_points[amount_case] = tuple(
                BalancePoint(point.date, point.balance_cents) for point in source_points
            )

        goal_spec = GoalSpec(
            goal_type=goal_type,
            target_cents=entry.goal_amount_cents,
            due_date=entry.date,
            window_start=entry.window_start,
            window_end=entry.window_end,
            exact_match=(
                entry.goal_type == "cash_check"
                and entry.target_kind == "pot"
                and entry.goal_amount_cents == 0
            ),
        )
        evaluation = evaluate_goal(
            goal_spec,
            case_points[ForecastAmountCase.PESSIMISTIC],
            case_points[ForecastAmountCase.EXPECTED],
            case_points[ForecastAmountCase.OPTIMISTIC],
        )
        goal_reads.append(
            ProjectionGoalRead(
                agenda_entry_id=entry.id,
                goal_type=goal_type,
                pessimistic=ProjectionGoalCaseRead(
                    margin_cents=evaluation.pessimistic.margin_cents,
                    passed=evaluation.pessimistic.passed,
                ),
                expected=ProjectionGoalCaseRead(
                    margin_cents=evaluation.expected.margin_cents,
                    passed=evaluation.expected.passed,
                ),
                optimistic=ProjectionGoalCaseRead(
                    margin_cents=evaluation.optimistic.margin_cents,
                    passed=evaluation.optimistic.passed,
                ),
                rating=evaluation.rating,
                extra_monthly_saving_cents=evaluation.extra_monthly_saving_cents,
            )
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
        goals=goal_reads,
        excluded=[
            ProjectionExcludedItemRead(
                item_id=entry.item_id,
                reason=ProjectionExclusionReason(entry.reason.value),
            )
            for entry in result.excluded
        ],
    )
