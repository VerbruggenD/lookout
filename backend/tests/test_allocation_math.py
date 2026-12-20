"""Focused tests for pure planned allocation math."""

from datetime import date

import pytest

from app.allocation_math import (
    AllocationPoint,
    BackingCashPoint,
    BackingPotPoint,
    BackingPotSeries,
    PlannedAllocationRule,
    add_planned_allocations_to_ledger_points,
    planned_allocation_cents,
    project_planned_allocations,
    project_unallocated_remainders,
)


def test_add_planned_allocations_to_ledger_points_from_occurrence_onward() -> None:
    d1, d2, d3, d4 = (date(2026, 1, day) for day in range(1, 5))
    points = {7: [AllocationPoint(d3, 300), AllocationPoint(d1, 100), AllocationPoint(d2, 200)]}
    result = add_planned_allocations_to_ledger_points(
        points, [(7, d2, 25), (7, d4, 50), (7, d2, 5)]
    )
    assert result[7] == [
        AllocationPoint(d1, 100),
        AllocationPoint(d2, 230),
        AllocationPoint(d3, 330),
    ]


def test_fixed_inclusive_rule_date_range() -> None:
    assert (
        planned_allocation_cents(
            income_cents=12_345,
            occurrence_date=date(2026, 1, 2),
            source_kind="income",
            mode="fixed",
            value=500,
            start_date=date(2026, 1, 2),
            end_date=date(2026, 1, 3),
        )
        == 500
    )


def test_percent_uses_basis_points_and_floors_cents() -> None:
    assert (
        planned_allocation_cents(
            income_cents=12_345,
            occurrence_date=date(2026, 1, 2),
            source_kind="income",
            mode="percent",
            value=1_250,
            start_date=date(2026, 1, 2),
        )
        == 1_543
    )


def test_series_preserves_initial_balances_and_combined_cash() -> None:
    d1, d2 = date(2026, 1, 1), date(2026, 1, 2)
    result = project_planned_allocations(
        initial_unallocated_cents=1_000,
        initial_pot_balances={7: 300},
        income_occurrences=[(1, d2, 10_000)],
        rules=[PlannedAllocationRule(1, 7, "fixed", 2_500, d1)],
        dates=[d1, d2],
    )
    assert [p.balance_cents for p in result.pots[0].points] == [300, 2_800]
    assert [p.balance_cents for p in result.unallocated] == [1_000, 8_500]
    assert result.pots[0].points[-1].balance_cents + result.unallocated[-1].balance_cents == 11_300


def test_rule_window_excludes_outside_occurrence() -> None:
    d = date(2026, 1, 4)
    result = project_planned_allocations(
        initial_unallocated_cents=0,
        initial_pot_balances={},
        income_occurrences=[(1, d, 1000)],
        rules=[PlannedAllocationRule(1, 9, "fixed", 100, date(2026, 1, 1), date(2026, 1, 3))],
        dates=[d],
    )
    assert result.pots[0].points[0].balance_cents == 0
    assert result.unallocated[0].balance_cents == 1000


def test_multiple_rules_expose_overallocation_as_negative_unallocated() -> None:
    d = date(2026, 1, 4)
    result = project_planned_allocations(
        initial_unallocated_cents=0,
        initial_pot_balances={},
        income_occurrences=[(1, d, 1_000)],
        rules=[
            PlannedAllocationRule(1, 9, "fixed", 700, d),
            PlannedAllocationRule(1, 10, "fixed", 600, d),
        ],
        dates=[d],
    )
    # Negative remainder flags planned allocations exceeding the source income.
    assert result.unallocated[0].balance_cents == -300


def test_invalid_mode_raises_for_eligible_occurrence() -> None:
    with pytest.raises(ValueError, match="Unsupported allocation mode"):
        planned_allocation_cents(
            income_cents=10_000,
            occurrence_date=date(2026, 1, 2),
            source_kind="income",
            mode="unknown",
            value=500,
            start_date=date(2026, 1, 1),
        )


def test_unallocated_remainder_staggered_pots_negative_and_conserved() -> None:
    d1, d2, d3 = date(2026, 1, 1), date(2026, 1, 2), date(2026, 1, 3)
    result = project_unallocated_remainders(
        backing_cash_points=[
            BackingCashPoint(d1, 4, 1_000),
            BackingCashPoint(d2, 4, 1_500),
            BackingCashPoint(d3, 4, 600),
        ],
        pot_series=[
            BackingPotSeries(10, 4, [BackingPotPoint(d1, 200), BackingPotPoint(d3, 300)]),
            BackingPotSeries(11, 4, [BackingPotPoint(d2, 400)]),
        ],
    )
    assert [point.balance_cents for point in result] == [400, 900, -100]
    pot_totals = [600, 600, 700]
    assert all(
        point.balance_cents + pot_total == cash
        for point, pot_total, cash in zip(result, pot_totals, [1_000, 1_500, 600], strict=True)
    )
