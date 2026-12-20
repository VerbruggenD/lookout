"""Focused tests for pure planned allocation math."""

from datetime import date

import pytest

from app.allocation_math import planned_allocation_cents


@pytest.mark.parametrize(
    ("occurrence", "expected"),
    [
        (date(2026, 1, 1), None),
        (date(2026, 1, 2), 500),
        (date(2026, 1, 3), 500),
        (date(2026, 1, 4), None),
    ],
)
def test_fixed_inclusive_rule_date_range(occurrence: date, expected: int | None) -> None:
    assert (
        planned_allocation_cents(
            income_cents=12_345,
            occurrence_date=occurrence,
            source_kind="income",
            mode="fixed",
            value=500,
            start_date=date(2026, 1, 2),
            end_date=date(2026, 1, 3),
        )
        == expected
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


@pytest.mark.parametrize("source_kind", ["expense", "transfer", "other"])
def test_non_income_source_is_ignored(source_kind: str) -> None:
    assert (
        planned_allocation_cents(
            income_cents=10_000,
            occurrence_date=date(2026, 1, 2),
            source_kind=source_kind,
            mode="fixed",
            value=500,
            start_date=date(2026, 1, 1),
        )
        is None
    )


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
