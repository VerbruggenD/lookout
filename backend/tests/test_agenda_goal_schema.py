"""Agenda goal request schema constraints."""

import datetime as dt

import pytest
from pydantic import ValidationError

from app.schemas import AgendaEntryCreate


def _base(**changes: object) -> dict[str, object]:
    return {"title": "Goal", "date": dt.date(2026, 1, 1), **changes}


def test_plain_entry_defaults_goal_fields() -> None:
    entry = AgendaEntryCreate.model_validate(_base())
    assert entry.goal_type == "none"
    assert entry.priority == 0


def test_zero_amount_is_valid_for_payday_cash_check() -> None:
    entry = AgendaEntryCreate.model_validate(
        _base(
            goal_type="cash_check",
            target_account_id=3,
            goal_amount_cents=0,
        )
    )
    assert entry.goal_amount_cents == 0


@pytest.mark.parametrize("priority", [0, 100])
def test_priority_boundaries_are_valid(priority: int) -> None:
    assert AgendaEntryCreate.model_validate(_base(priority=priority)).priority == priority


@pytest.mark.parametrize("priority", [-1, 101])
def test_priority_outside_range_is_rejected(priority: int) -> None:
    with pytest.raises(ValidationError):
        AgendaEntryCreate.model_validate(_base(priority=priority))


@pytest.mark.parametrize(
    "fields",
    [
        {
            "goal_type": "pot_target",
            "target_kind": "pot",
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {
            "goal_type": "cash_check",
            "target_kind": "pot",
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {
            "goal_type": "floor",
            "target_kind": "pot",
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {"goal_type": "cash_check", "target_account_id": 3, "goal_amount_cents": 500},
        {"goal_type": "floor", "target_account_id": 3, "goal_amount_cents": 500},
    ],
)
def test_goal_shapes_are_valid(fields: dict[str, object]) -> None:
    assert AgendaEntryCreate.model_validate(_base(**fields)).goal_type == fields["goal_type"]


@pytest.mark.parametrize(
    "fields",
    [
        {"goal_type": "pot_target"},
        {"goal_type": "pot_target", "target_virtual_account_id": 2},
        {
            "goal_type": "pot_target",
            "target_kind": "unallocated",
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {
            "goal_type": "pot_target",
            "target_kind": "pot",
            "target_account_id": 3,
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {"goal_type": "cash_check", "target_account_id": 3},
        {
            "goal_type": "cash_check",
            "target_kind": "pot",
            "target_account_id": 3,
            "target_virtual_account_id": 2,
            "goal_amount_cents": 500,
        },
        {"goal_type": "floor", "target_kind": "pot", "goal_amount_cents": 500},
        {
            "goal_type": "floor",
            "target_account_id": 3,
            "goal_amount_cents": 5,
            "target_virtual_account_id": 2,
        },
        {"goal_amount_cents": 5},
        {"goal_type": "unknown"},
        {"goal_amount_cents": 0},
        {"window_start": dt.date(2026, 2, 1), "window_end": dt.date(2026, 1, 1)},
    ],
)
def test_invalid_goal_shapes_are_rejected(fields: dict[str, object]) -> None:
    with pytest.raises(ValidationError):
        AgendaEntryCreate.model_validate(_base(**fields))
