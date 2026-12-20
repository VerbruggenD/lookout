"""Database boundary for preparing pure planned allocation inputs."""

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.allocation_math import PlannedAllocationRule
from app.models import AllocationRule, VirtualAccount
from app.projection import ForecastItemInput, IncomeOccurrence, expand_income_occurrences


@dataclass(frozen=True)
class PreparedAllocationInputs:
    """Plain inputs ready for the allocation series helper."""

    virtual_account_ids: tuple[int, ...]
    income_occurrences: tuple[IncomeOccurrence, ...]
    rules: tuple[PlannedAllocationRule, ...]


async def prepare_allocation_inputs(
    session: AsyncSession,
    items: Sequence[ForecastItemInput],
    start_date: date,
    end_date: date,
) -> PreparedAllocationInputs:
    """Load persisted pots and rules and expand their source income occurrences."""
    pots = (await session.scalars(select(VirtualAccount).order_by(VirtualAccount.id))).all()
    rows = (await session.scalars(select(AllocationRule).order_by(AllocationRule.id))).all()
    rules = tuple(
        PlannedAllocationRule(
            source_item_id=row.source_item_id,
            virtual_account_id=row.virtual_account_id,
            mode=row.mode,
            value=row.value,
            start_date=row.start_date,
            end_date=row.end_date,
        )
        for row in rows
    )
    relevant_sources = {rule.source_item_id for rule in rules}
    occurrences = tuple(
        occurrence
        for occurrence in expand_income_occurrences(items, start_date, end_date)
        if occurrence.item_id in relevant_sources
    )
    return PreparedAllocationInputs(
        virtual_account_ids=tuple(pot.id for pot in pots),
        income_occurrences=occurrences,
        rules=rules,
    )
