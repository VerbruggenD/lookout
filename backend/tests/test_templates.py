"""Focused tests for starter-template preview semantics."""

from itertools import pairwise

import pytest
from fastapi import HTTPException

from app.routers.templates import _holiday_preview, _home_preview


def test_holiday_milestones_are_even_linear_targets() -> None:
    preview = _holiday_preview(
        {
            "template_type": "holiday_trip",
            "name": "Summer in Spain",
            "backing_account_id": 1,
            "target_cents": 10000,
            "final_deadline": "2027-06-30",
            "cadence": "monthly",
            "interval": 1,
            "number_of_milestones": 4,
        }
    )

    assert [item["goal_amount_cents"] for item in preview["milestones"]] == [
        2500,
        5000,
        7500,
        10000,
    ]
    assert [item["date"] for item in preview["milestones"]] == [
        "2027-03-30",
        "2027-04-30",
        "2027-05-30",
        "2027-06-30",
    ]


def test_holiday_milestones_distribute_non_divisible_cents_exactly() -> None:
    preview = _holiday_preview(
        {
            "template_type": "holiday_trip",
            "name": "Trip",
            "backing_account_id": 1,
            "target_cents": 10001,
            "final_deadline": "2027-06-30",
            "cadence": "monthly",
            "interval": 1,
            "number_of_milestones": 3,
        }
    )

    targets = [item["goal_amount_cents"] for item in preview["milestones"]]
    assert targets == [3333, 6667, 10001]
    increments = [targets[0], *(b - a for a, b in pairwise(targets))]
    assert increments == [3333, 3334, 3334]
    assert sum(increments) == 10001


def test_holiday_requires_deadline_interval_and_milestone_count() -> None:
    base = {
        "template_type": "holiday_trip",
        "name": "Trip",
        "backing_account_id": 1,
        "target_cents": 5000,
    }
    with pytest.raises(HTTPException):
        _holiday_preview(base)
    with pytest.raises(HTTPException):
        _holiday_preview({**base, "final_deadline": "2027-06-30"})
    with pytest.raises(HTTPException):
        _holiday_preview(
            {
                **base,
                "final_deadline": "2027-06-30",
                "cadence": "monthly",
                "interval": 1,
            }
        )


def test_home_preview_creates_dated_expenses_and_payday_check() -> None:
    preview = _home_preview(
        {
            "template_type": "home_cost",
            "name": "House",
            "backing_account_id": 3,
            "fixed_monthly_savings_cents": 120000,
            "payday_date": "2027-01-25",
            "expense_items": [
                {
                    "description": "Notary",
                    "amount_cents": 250000,
                    "date": "2027-04-15",
                }
            ],
        }
    )

    assert preview["fixed_monthly_savings_cents"] == 120000
    assert preview["payday_date"] == "2027-01-25"
    assert preview["forecast_items"][0]["description"] == "Notary"
    assert preview["forecast_items"][0]["start_date"] == "2027-04-15"
    assert preview["forecast_items"][0]["is_confirmed"] is True


def test_template_key_aliases_and_application_id_are_deterministic() -> None:
    preview = _holiday_preview(
        {
            "template": "trip",
            "name": "Family Trip",
            "application_id": "family-trip-2027",
            "backing_account_id": 1,
            "target_cents": 1200,
            "deadline": "2027-08-15",
            "cadence": "monthly",
            "interval": 2,
            "milestones": 3,
        }
    )
    assert preview["application_id"] == "family-trip-2027"
