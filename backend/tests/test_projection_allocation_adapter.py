from datetime import date

from app.allocation_math import AllocationPoint, AllocationProjection, PotAllocationSeries
from app.routers.projection import _allocation_projection_reads


def test_allocation_projection_serializes_dates_and_balances() -> None:
    day_one = date(2026, 1, 2)
    day_two = date(2026, 1, 9)
    allocation = AllocationProjection(
        pots=[
            PotAllocationSeries(
                virtual_account_id=7,
                points=[
                    AllocationPoint(day_one, 1200),
                    AllocationPoint(day_two, 1800),
                ],
            )
        ],
        unallocated=[AllocationPoint(day_one, 800), AllocationPoint(day_two, 1100)],
    )

    pots, unallocated = _allocation_projection_reads(allocation)

    assert pots[0].virtual_account_id == 7
    assert [(point.date, point.balance_cents) for point in pots[0].points] == [
        (day_one, 1200),
        (day_two, 1800),
    ]
    assert [(point.date, point.balance_cents) for point in unallocated] == [
        (day_one, 800),
        (day_two, 1100),
    ]
