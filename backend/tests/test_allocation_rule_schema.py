"""Allocation rule value semantics and bounds."""

import datetime as dt

import pytest
from pydantic import ValidationError

from app.schemas import AllocationRuleCreate


def _payload(mode: str, value: int) -> dict[str, object]:
    return {
        "scenario_id": 1,
        "virtual_account_id": 1,
        "source_item_id": 1,
        "mode": mode,
        "value": value,
        "start_date": dt.date(2026, 1, 1),
    }


@pytest.mark.parametrize("mode", ["fixed", "percent"])
@pytest.mark.parametrize("value", [0, -1])
def test_allocation_rule_value_must_be_positive(mode: str, value: int) -> None:
    with pytest.raises(ValidationError):
        AllocationRuleCreate.model_validate(_payload(mode, value))


@pytest.mark.parametrize("value", [1, 10000])
def test_percent_basis_points_boundaries_are_valid(value: int) -> None:
    assert AllocationRuleCreate.model_validate(_payload("percent", value)).value == value


def test_percent_basis_points_above_100_percent_is_invalid() -> None:
    with pytest.raises(ValidationError):
        AllocationRuleCreate.model_validate(_payload("percent", 10001))


def test_fixed_cents_have_no_percent_ceiling() -> None:
    assert AllocationRuleCreate.model_validate(_payload("fixed", 10001)).value == 10001
