"""Pure planned allocation calculations."""

from datetime import date


def planned_allocation_cents(
    *,
    income_cents: int,
    occurrence_date: date,
    source_kind: str,
    mode: str,
    value: int,
    start_date: date,
    end_date: date | None = None,
) -> int | None:
    """Return the allocation for an eligible income occurrence, else ``None``.

    Percent values are basis points; integer division rounds down to cents.
    """
    if source_kind != "income" or occurrence_date < start_date:
        return None
    if end_date is not None and occurrence_date > end_date:
        return None
    if mode == "fixed":
        return value
    if mode == "percent":
        return income_cents * value // 10_000
    raise ValueError(f"Unsupported allocation mode: {mode}")
