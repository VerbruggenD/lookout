"""Pure unit tests for the projection engine; no database or HTTP involved."""

from datetime import date
from typing import cast

import pytest

from app.projection import (
    AccountBalance,
    ExcludedItem,
    ExclusionReason,
    ForecastAmountCase,
    ForecastItemInput,
    ForecastKind,
    Granularity,
    IncomeOccurrence,
    ProjectionPoint,
    ProjectionWindow,
    RecurrenceFrequency,
    RecurrenceRuleInput,
    apply_forecast_amount_case,
    expand_income_occurrences,
    expand_occurrences,
    project_balances,
)


def _item(
    item_id: int = 1,
    *,
    account_id: int = 1,
    kind: ForecastKind = ForecastKind.EXPENSE,
    amount_cents: int = 100,
    start_date: date = date(2026, 1, 1),
    end_date: date | None = None,
    recurrence_rule: RecurrenceRuleInput | None = None,
    transfer_to_account_id: int | None = None,
    is_confirmed: bool = False,
    amount_low_cents: int | None = None,
    amount_high_cents: int | None = None,
    slack_days: int = 0,
) -> ForecastItemInput:
    return ForecastItemInput(
        id=item_id,
        account_id=account_id,
        kind=kind,
        amount_cents=amount_cents,
        start_date=start_date,
        end_date=end_date,
        recurrence_rule=recurrence_rule,
        transfer_to_account_id=transfer_to_account_id,
        is_confirmed=is_confirmed,
        amount_low_cents=amount_low_cents,
        amount_high_cents=amount_high_cents,
        slack_days=slack_days,
    )


def _points_by_date(points: list[ProjectionPoint]) -> dict[date, int]:
    return {point.date: point.balance_cents for point in points}


def _expand(
    start_date: date,
    *,
    window_start: date = date(2024, 1, 1),
    window_end: date = date(2030, 12, 31),
    end_date: date | None = None,
    frequency: RecurrenceFrequency | None = None,
    interval: int = 1,
    day_of_month: int | None = None,
) -> list[date]:
    rule = (
        None
        if frequency is None
        else RecurrenceRuleInput(
            frequency=frequency,
            interval=interval,
            day_of_month=day_of_month,
        )
    )
    item = _item(start_date=start_date, end_date=end_date, recurrence_rule=rule)
    return expand_occurrences(item, window_start, window_end)


@pytest.mark.parametrize(
    ("case", "expected_amounts"),
    [
        (ForecastAmountCase.EXPECTED, (1000, 1000, 1000)),
        (ForecastAmountCase.PESSIMISTIC, (800, 1200, 1000)),
        (ForecastAmountCase.OPTIMISTIC, (1200, 800, 1000)),
    ],
)
def test_forecast_amount_cases_adjust_income_and_expense_but_not_transfers(
    case: ForecastAmountCase,
    expected_amounts: tuple[int, int, int],
) -> None:
    items = [
        _item(
            1,
            kind=ForecastKind.INCOME,
            amount_cents=1000,
            amount_low_cents=800,
            amount_high_cents=1200,
        ),
        _item(
            2,
            kind=ForecastKind.EXPENSE,
            amount_cents=1000,
            amount_low_cents=800,
            amount_high_cents=1200,
        ),
        _item(
            3,
            kind=ForecastKind.TRANSFER,
            amount_cents=1000,
            amount_low_cents=800,
            amount_high_cents=1200,
            transfer_to_account_id=2,
        ),
    ]

    transformed = apply_forecast_amount_case(items, case)

    assert tuple(item.amount_cents for item in transformed) == expected_amounts


@pytest.mark.parametrize(
    ("case", "expected_amounts"),
    [
        (ForecastAmountCase.EXPECTED, (1000, 1000)),
        (ForecastAmountCase.PESSIMISTIC, (1000, 1000)),
        (ForecastAmountCase.OPTIMISTIC, (1200, 800)),
    ],
)
def test_forecast_amount_cases_fall_back_to_entered_amount_for_missing_bounds(
    case: ForecastAmountCase,
    expected_amounts: tuple[int, int],
) -> None:
    items = [
        _item(1, kind=ForecastKind.INCOME, amount_cents=1000, amount_high_cents=1200),
        _item(2, kind=ForecastKind.EXPENSE, amount_cents=1000, amount_low_cents=800),
    ]

    transformed = apply_forecast_amount_case(items, case)

    assert tuple(item.amount_cents for item in transformed) == expected_amounts


def test_forecast_amount_case_is_immutable_and_preserves_other_fields() -> None:
    item = _item(
        kind=ForecastKind.INCOME,
        amount_cents=1000,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 3, 1),
        recurrence_rule=RecurrenceRuleInput(RecurrenceFrequency.MONTHLY),
        amount_low_cents=800,
        amount_high_cents=1200,
    )

    transformed = apply_forecast_amount_case([item], ForecastAmountCase.PESSIMISTIC)

    assert transformed[0] == _item(
        kind=ForecastKind.INCOME,
        amount_cents=800,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 3, 1),
        recurrence_rule=RecurrenceRuleInput(RecurrenceFrequency.MONTHLY),
        amount_low_cents=800,
        amount_high_cents=1200,
    )
    assert transformed[0] is not item
    assert item.amount_cents == 1000


@pytest.mark.parametrize(
    ("case", "dates"),
    [
        (ForecastAmountCase.EXPECTED, [date(2026, 2, 1), date(2026, 3, 1)]),
        (ForecastAmountCase.PESSIMISTIC, [date(2026, 2, 3), date(2026, 3, 3)]),
        (ForecastAmountCase.OPTIMISTIC, [date(2026, 1, 30), date(2026, 2, 27)]),
    ],
)
def test_income_slack_shifts_all_recurrences_by_case(
    case: ForecastAmountCase, dates: list[date]
) -> None:
    item = _item(
        kind=ForecastKind.INCOME,
        start_date=date(2026, 2, 1),
        end_date=date(2026, 3, 1),
        recurrence_rule=RecurrenceRuleInput(RecurrenceFrequency.MONTHLY, day_of_month=1),
        slack_days=2,
    )

    transformed = apply_forecast_amount_case([item], case)[0]

    assert expand_occurrences(transformed, date(2026, 1, 1), date(2026, 3, 31)) == dates


def test_confirmed_forecast_items_never_vary() -> None:
    item = _item(
        kind=ForecastKind.INCOME,
        start_date=date(2026, 2, 1),
        amount_cents=1000,
        amount_low_cents=800,
        amount_high_cents=1200,
        slack_days=3,
        is_confirmed=True,
    )

    transformed = apply_forecast_amount_case([item], ForecastAmountCase.PESSIMISTIC)[0]

    assert transformed == item


def test_one_off_occurrence_respects_item_start_and_window() -> None:
    item = _item(start_date=date(2026, 1, 15))
    assert expand_occurrences(item, date(2026, 1, 1), date(2026, 1, 31)) == [date(2026, 1, 15)]
    assert expand_occurrences(item, date(2026, 1, 16), date(2026, 1, 31)) == []
    assert expand_occurrences(item, date(2026, 1, 1), date(2026, 1, 14)) == []


def test_income_projection_exposes_amount_dates_and_excludes_other_kinds() -> None:
    one_off = _item(1, kind=ForecastKind.INCOME, amount_cents=1234, start_date=date(2026, 1, 2))
    recurring = _item(
        2,
        kind=ForecastKind.INCOME,
        amount_cents=900,
        start_date=date(2026, 1, 1),
        end_date=date(2026, 1, 8),
        recurrence_rule=RecurrenceRuleInput(RecurrenceFrequency.WEEKLY),
    )
    expense = _item(3, kind=ForecastKind.EXPENSE, start_date=date(2026, 1, 2))
    assert expand_income_occurrences(
        [expense, one_off, recurring], date(2026, 1, 2), date(2026, 1, 8)
    ) == [
        IncomeOccurrence(1, date(2026, 1, 2), 1234),
        IncomeOccurrence(2, date(2026, 1, 8), 900),
    ]


def test_weekly_expansion_interval_and_end_date_cutoff() -> None:
    weekly = RecurrenceFrequency.WEEKLY
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 2, 2),
        frequency=weekly,
    ) == [
        date(2026, 1, 5),
        date(2026, 1, 12),
        date(2026, 1, 19),
        date(2026, 1, 26),
        date(2026, 2, 2),
    ]
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 2, 2),
        frequency=weekly,
        interval=2,
    ) == [date(2026, 1, 5), date(2026, 1, 19), date(2026, 2, 2)]
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 3, 1),
        end_date=date(2026, 1, 20),
        frequency=weekly,
    ) == [date(2026, 1, 5), date(2026, 1, 12), date(2026, 1, 19)]


def test_monthly_expansion_clamps_day_31_without_drifting() -> None:
    monthly = RecurrenceFrequency.MONTHLY
    assert _expand(
        date(2024, 1, 31),
        window_start=date(2024, 1, 1),
        window_end=date(2024, 6, 30),
        frequency=monthly,
    ) == [
        date(2024, 1, 31),
        date(2024, 2, 29),
        date(2024, 3, 31),
        date(2024, 4, 30),
        date(2024, 5, 31),
        date(2024, 6, 30),
    ]
    assert _expand(
        date(2025, 1, 31),
        window_start=date(2025, 1, 1),
        window_end=date(2025, 4, 30),
        frequency=monthly,
    ) == [
        date(2025, 1, 31),
        date(2025, 2, 28),
        date(2025, 3, 31),
        date(2025, 4, 30),
    ]


def test_monthly_expansion_honors_interval_and_end_date() -> None:
    assert _expand(
        date(2024, 1, 31),
        window_start=date(2024, 1, 1),
        window_end=date(2024, 7, 31),
        frequency=RecurrenceFrequency.MONTHLY,
        interval=2,
    ) == [
        date(2024, 1, 31),
        date(2024, 3, 31),
        date(2024, 5, 31),
        date(2024, 7, 31),
    ]
    assert _expand(
        date(2024, 1, 31),
        window_start=date(2024, 1, 1),
        window_end=date(2024, 6, 30),
        end_date=date(2024, 3, 15),
        frequency=RecurrenceFrequency.MONTHLY,
    ) == [date(2024, 1, 31), date(2024, 2, 29)]


def test_monthly_day_of_month_override() -> None:
    assert _expand(
        date(2026, 1, 10),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 4, 30),
        frequency=RecurrenceFrequency.MONTHLY,
        day_of_month=25,
    ) == [
        date(2026, 1, 25),
        date(2026, 2, 25),
        date(2026, 3, 25),
        date(2026, 4, 25),
    ]
    assert _expand(
        date(2026, 1, 15),
        window_start=date(2026, 1, 1),
        window_end=date(2026, 3, 31),
        frequency=RecurrenceFrequency.MONTHLY,
        day_of_month=31,
    ) == [date(2026, 1, 31), date(2026, 2, 28), date(2026, 3, 31)]


def test_monthly_interval_crosses_year_boundary() -> None:
    monthly = RecurrenceFrequency.MONTHLY
    assert _expand(
        date(2025, 11, 30),
        window_start=date(2025, 12, 1),
        window_end=date(2026, 5, 31),
        frequency=monthly,
        interval=2,
    ) == [date(2026, 1, 30), date(2026, 3, 30), date(2026, 5, 30)]
    assert _expand(
        date(2025, 12, 31),
        window_start=date(2025, 12, 1),
        window_end=date(2026, 6, 30),
        frequency=monthly,
        interval=2,
    ) == [
        date(2025, 12, 31),
        date(2026, 2, 28),
        date(2026, 4, 30),
        date(2026, 6, 30),
    ]


def test_weekly_expansion_aligns_when_window_starts_mid_series() -> None:
    weekly = RecurrenceFrequency.WEEKLY
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 14),
        window_end=date(2026, 2, 3),
        frequency=weekly,
    ) == [date(2026, 1, 19), date(2026, 1, 26), date(2026, 2, 2)]
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 10),
        window_end=date(2026, 2, 3),
        frequency=weekly,
        interval=2,
    ) == [date(2026, 1, 19), date(2026, 2, 2)]
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 12),
        window_end=date(2026, 1, 26),
        frequency=weekly,
    ) == [date(2026, 1, 12), date(2026, 1, 19), date(2026, 1, 26)]


def test_weekly_expansion_very_large_interval_or_date_max_does_not_overflow() -> None:
    weekly = RecurrenceFrequency.WEEKLY
    huge = 10**15
    assert (
        _expand(
            date(2026, 1, 5),
            window_start=date(2026, 1, 20),
            window_end=date(2026, 12, 31),
            frequency=weekly,
            interval=huge,
        )
        == []
    )
    assert _expand(
        date(2026, 1, 5),
        window_start=date(2026, 1, 5),
        window_end=date(2026, 12, 31),
        frequency=weekly,
        interval=huge,
    ) == [date(2026, 1, 5)]
    assert (
        _expand(
            date(9999, 12, 25),
            window_start=date(9999, 12, 30),
            window_end=date.max,
            frequency=weekly,
        )
        == []
    )
    assert _expand(
        date(9999, 12, 20),
        window_start=date(9999, 12, 25),
        window_end=date.max,
        frequency=weekly,
    ) == [date(9999, 12, 27)]


def test_invalid_recurrence_parameters_are_rejected() -> None:
    with pytest.raises(ValueError, match="interval must be at least 1"):
        _expand(
            date(2026, 1, 1),
            frequency=RecurrenceFrequency.WEEKLY,
            interval=0,
        )
    with pytest.raises(ValueError, match="interval must be at least 1"):
        _expand(
            date(2026, 1, 1),
            frequency=RecurrenceFrequency.MONTHLY,
            interval=-1,
        )
    with pytest.raises(ValueError, match="day_of_month must be between 1 and 31"):
        _expand(
            date(2026, 1, 1),
            frequency=RecurrenceFrequency.MONTHLY,
            day_of_month=0,
        )
    with pytest.raises(ValueError, match="day_of_month must be between 1 and 31"):
        _expand(
            date(2026, 1, 1),
            frequency=RecurrenceFrequency.MONTHLY,
            day_of_month=32,
        )
    with pytest.raises(ValueError, match="day_of_month is only allowed"):
        _expand(
            date(2026, 1, 1),
            frequency=RecurrenceFrequency.WEEKLY,
            day_of_month=15,
        )
    invalid_frequency = cast(RecurrenceFrequency, "fortnightly")
    with pytest.raises(ValueError, match="unknown recurrence frequency"):
        _expand(
            date(2026, 1, 1),
            frequency=invalid_frequency,
        )


def test_yearly_expansion_clamps_feb_29_and_honors_interval() -> None:
    yearly = RecurrenceFrequency.YEARLY
    assert _expand(
        date(2024, 2, 29),
        window_start=date(2024, 1, 1),
        window_end=date(2028, 12, 31),
        frequency=yearly,
    ) == [
        date(2024, 2, 29),
        date(2025, 2, 28),
        date(2026, 2, 28),
        date(2027, 2, 28),
        date(2028, 2, 29),
    ]
    assert _expand(
        date(2024, 2, 29),
        window_start=date(2024, 1, 1),
        window_end=date(2028, 12, 31),
        frequency=yearly,
        interval=2,
    ) == [date(2024, 2, 29), date(2026, 2, 28), date(2028, 2, 29)]
    assert _expand(
        date(2024, 2, 29),
        window_start=date(2024, 1, 1),
        window_end=date(2028, 12, 31),
        end_date=date(2026, 12, 31),
        frequency=yearly,
    ) == [date(2024, 2, 29), date(2025, 2, 28), date(2026, 2, 28)]


def test_occurrence_on_as_of_date_is_excluded_and_next_day_is_counted() -> None:
    account = AccountBalance(
        account_id=1,
        balance_cents=1000,
        as_of_date=date(2026, 1, 10),
    )
    items = [
        _item(
            1,
            kind=ForecastKind.INCOME,
            amount_cents=500,
            start_date=date(2026, 1, 10),
        ),
        _item(
            2,
            kind=ForecastKind.INCOME,
            amount_cents=200,
            start_date=date(2026, 1, 11),
        ),
    ]
    window = ProjectionWindow(date(2026, 1, 9), date(2026, 1, 12))
    result = project_balances([account], items, window)
    assert _points_by_date(result.accounts[0].points) == {
        date(2026, 1, 9): 1000,
        date(2026, 1, 10): 1000,
        date(2026, 1, 11): 1200,
        date(2026, 1, 12): 1200,
    }


def test_income_expense_signs_and_transfer_moves_money_without_changing_combined() -> None:
    accounts = [
        AccountBalance(1, 100_000, date(2026, 1, 1)),
        AccountBalance(2, 20_000, date(2026, 1, 1)),
    ]
    items = [
        _item(
            1,
            account_id=1,
            kind=ForecastKind.INCOME,
            amount_cents=50_000,
            start_date=date(2026, 1, 5),
        ),
        _item(
            2,
            account_id=1,
            kind=ForecastKind.TRANSFER,
            amount_cents=30_000,
            start_date=date(2026, 1, 7),
            transfer_to_account_id=2,
        ),
        _item(
            3,
            account_id=1,
            kind=ForecastKind.EXPENSE,
            amount_cents=10_000,
            start_date=date(2026, 1, 10),
        ),
    ]
    window = ProjectionWindow(date(2026, 1, 1), date(2026, 1, 12))
    result = project_balances(accounts, items, window)

    account_1 = _points_by_date(result.accounts[0].points)
    account_2 = _points_by_date(result.accounts[1].points)
    combined = _points_by_date(result.combined_points)

    assert account_1[date(2026, 1, 1)] == 100_000
    assert account_1[date(2026, 1, 5)] == 150_000
    assert account_1[date(2026, 1, 7)] == 120_000
    assert account_1[date(2026, 1, 10)] == 110_000
    assert account_2[date(2026, 1, 1)] == 20_000
    assert account_2[date(2026, 1, 7)] == 50_000
    assert combined[date(2026, 1, 1)] == 120_000
    assert combined[date(2026, 1, 5)] == 170_000
    assert combined[date(2026, 1, 7)] == 170_000
    assert combined[date(2026, 1, 10)] == 160_000
    assert result.excluded == []


def test_transfer_with_mixed_snapshot_dates_preserves_combined_total() -> None:
    accounts = [
        AccountBalance(1, 100_000, date(2026, 1, 1)),
        AccountBalance(2, 50_000, date(2026, 1, 10)),
    ]
    items = [
        _item(
            1,
            account_id=1,
            kind=ForecastKind.TRANSFER,
            amount_cents=20_000,
            start_date=date(2026, 1, 5),
            transfer_to_account_id=2,
        ),
        _item(
            2,
            account_id=1,
            kind=ForecastKind.TRANSFER,
            amount_cents=30_000,
            start_date=date(2026, 1, 11),
            transfer_to_account_id=2,
        ),
    ]
    result = project_balances(
        accounts,
        items,
        ProjectionWindow(date(2026, 1, 1), date(2026, 1, 12)),
    )

    account_1 = _points_by_date(result.accounts[0].points)
    account_2 = _points_by_date(result.accounts[1].points)
    assert account_1[date(2026, 1, 10)] == 100_000
    assert account_1[date(2026, 1, 11)] == 70_000
    assert account_1[date(2026, 1, 12)] == 70_000
    assert account_2[date(2026, 1, 1)] == 50_000
    assert account_2[date(2026, 1, 10)] == 50_000
    assert account_2[date(2026, 1, 11)] == 80_000
    assert account_2[date(2026, 1, 12)] == 80_000
    assert [point.balance_cents for point in result.combined_points] == [150_000] * 12
    assert result.combined_min_balance_cents == 150_000
    assert result.combined_min_balance_date == date(2026, 1, 1)


def test_items_with_missing_balance_are_excluded_and_reported() -> None:
    accounts = [AccountBalance(1, 10_000, date(2026, 1, 1))]
    items = [
        _item(
            4,
            account_id=1,
            kind=ForecastKind.INCOME,
            amount_cents=500,
            start_date=date(2026, 1, 2),
        ),
        _item(
            1,
            account_id=2,
            kind=ForecastKind.EXPENSE,
            amount_cents=100,
            start_date=date(2026, 1, 2),
        ),
        _item(
            2,
            account_id=1,
            kind=ForecastKind.TRANSFER,
            amount_cents=300,
            start_date=date(2026, 1, 2),
            transfer_to_account_id=2,
        ),
        _item(
            3,
            account_id=2,
            kind=ForecastKind.TRANSFER,
            amount_cents=700,
            start_date=date(2026, 1, 2),
            transfer_to_account_id=1,
        ),
    ]
    window = ProjectionWindow(date(2026, 1, 1), date(2026, 1, 3))
    result = project_balances(accounts, items, window)

    assert result.excluded == [
        ExcludedItem(1, ExclusionReason.ACCOUNT_BALANCE_UNKNOWN),
        ExcludedItem(2, ExclusionReason.TRANSFER_TARGET_BALANCE_UNKNOWN),
        ExcludedItem(3, ExclusionReason.TRANSFER_SOURCE_BALANCE_UNKNOWN),
    ]
    assert _points_by_date(result.accounts[0].points) == {
        date(2026, 1, 1): 10_000,
        date(2026, 1, 2): 10_500,
        date(2026, 1, 3): 10_500,
    }


def test_minimum_balance_and_floor_warning_states() -> None:
    accounts = [AccountBalance(1, 10_000, date(2026, 1, 1))]
    items = [
        _item(
            1,
            kind=ForecastKind.EXPENSE,
            amount_cents=2_500,
            start_date=date(2026, 1, 3),
        )
    ]

    exact_floor = project_balances(
        accounts,
        items,
        ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5), floor_cents=7_500),
    )
    projection = exact_floor.accounts[0]
    assert projection.min_balance_cents == 7_500
    assert projection.min_balance_date == date(2026, 1, 3)
    assert projection.first_below_floor_date is None

    below_floor = project_balances(
        accounts,
        items,
        ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5), floor_cents=7_501),
    )
    assert below_floor.accounts[0].first_below_floor_date == date(2026, 1, 3)

    never_below = project_balances(
        accounts,
        items,
        ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5), floor_cents=7_499),
    )
    assert never_below.accounts[0].first_below_floor_date is None
    assert never_below.combined_first_below_floor_date is None

    combined_below = project_balances(
        accounts,
        items,
        ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5), floor_cents=9_000),
    )
    assert combined_below.combined_first_below_floor_date == date(2026, 1, 3)
    assert combined_below.combined_min_balance_cents == 7_500
    assert combined_below.combined_min_balance_date == date(2026, 1, 3)


def test_daily_granularity_includes_every_day() -> None:
    account = AccountBalance(1, 1_000, date(2025, 12, 31))
    item = _item(
        1,
        kind=ForecastKind.EXPENSE,
        amount_cents=100,
        start_date=date(2026, 1, 3),
    )
    window = ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5))
    result = project_balances([account], [item], window)
    points = result.accounts[0].points
    assert [point.date for point in points] == [
        date(2026, 1, 1),
        date(2026, 1, 2),
        date(2026, 1, 3),
        date(2026, 1, 4),
        date(2026, 1, 5),
    ]
    assert [point.balance_cents for point in points] == [1000, 1000, 900, 900, 900]


def test_weekly_granularity_samples_every_seven_days_and_keeps_final_end_point() -> None:
    account = AccountBalance(1, 1_000, date(2025, 12, 31))
    item = _item(
        1,
        kind=ForecastKind.EXPENSE,
        amount_cents=100,
        start_date=date(2026, 1, 3),
    )
    unaligned = project_balances(
        [account],
        [item],
        ProjectionWindow(
            date(2026, 1, 1),
            date(2026, 1, 10),
            granularity=Granularity.WEEKLY,
        ),
    )
    assert unaligned.accounts[0].points == [
        ProjectionPoint(date(2026, 1, 1), 1000),
        ProjectionPoint(date(2026, 1, 8), 900),
        ProjectionPoint(date(2026, 1, 10), 900),
    ]
    assert unaligned.combined_points == unaligned.accounts[0].points

    aligned = project_balances(
        [account],
        [item],
        ProjectionWindow(
            date(2026, 1, 1),
            date(2026, 1, 15),
            granularity=Granularity.WEEKLY,
        ),
    )
    assert [point.date for point in aligned.accounts[0].points] == [
        date(2026, 1, 1),
        date(2026, 1, 8),
        date(2026, 1, 15),
    ]
    assert aligned.accounts[0].min_balance_cents == 900
    assert aligned.accounts[0].min_balance_date == date(2026, 1, 8)


def test_empty_accounts_and_empty_forecast_return_clean_series() -> None:
    window = ProjectionWindow(date(2026, 1, 1), date(2026, 1, 5))
    empty = project_balances([], [], window)
    assert empty.accounts == []
    assert empty.combined_points == []
    assert empty.combined_min_balance_cents is None
    assert empty.combined_min_balance_date is None
    assert empty.combined_first_below_floor_date is None
    assert empty.excluded == []

    account = AccountBalance(1, 4_000, date(2025, 12, 31))
    no_items = project_balances([account], [], window)
    assert len(no_items.accounts) == 1
    projection = no_items.accounts[0]
    assert [point.balance_cents for point in projection.points] == [4000] * 5
    assert projection.min_balance_cents == 4000
    assert projection.min_balance_date == date(2026, 1, 1)
    assert projection.first_below_floor_date is None
    assert [point.balance_cents for point in no_items.combined_points] == [4000] * 5
    assert no_items.combined_min_balance_cents == 4000
    assert no_items.combined_min_balance_date == date(2026, 1, 1)
