from datetime import date
from types import SimpleNamespace
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from app.allocation_math import PlannedAllocationRule
from app.projection import ForecastItemInput, ForecastKind
from app.projection_allocation_adapter import prepare_allocation_inputs


class _Scalars:
    def __init__(self, rows):
        self.rows = rows

    def all(self):
        return self.rows


class _Session:
    def __init__(self, pots, rules):
        self.results = iter((pots, rules))

    async def scalars(self, _query):
        return _Scalars(next(self.results))


@pytest.mark.asyncio
async def test_prepares_only_matching_source_and_preserves_window_and_pot() -> None:
    start = date(2026, 1, 1)
    end = date(2026, 1, 31)
    rule = SimpleNamespace(
        source_item_id=10,
        virtual_account_id=7,
        mode="fixed",
        value=500,
        start_date=date(2026, 1, 5),
        end_date=date(2026, 1, 20),
    )
    session = _Session([SimpleNamespace(id=7)], [rule])
    items = [
        ForecastItemInput(10, 1, ForecastKind.INCOME, 1000, date(2026, 1, 4), recurrence_rule=None),
        ForecastItemInput(11, 1, ForecastKind.INCOME, 2000, date(2026, 1, 6), recurrence_rule=None),
    ]

    prepared = await prepare_allocation_inputs(cast(AsyncSession, session), items, start, end)

    assert prepared.virtual_account_ids == (7,)
    assert prepared.income_occurrences[0].item_id == 10
    assert prepared.income_occurrences[0].date == date(2026, 1, 4)
    assert prepared.rules == (
        PlannedAllocationRule(10, 7, "fixed", 500, date(2026, 1, 5), date(2026, 1, 20)),
    )
