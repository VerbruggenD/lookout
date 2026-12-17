"""Derivation of current balances from real data.

A current balance is never stored: it is always computed from the newest
balance snapshot (and, in a later package, the newest imported transaction).
Keeping the rule here means the API and any future projection code share one
implementation.
"""

from dataclasses import dataclass
from datetime import date

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BalanceSnapshot
from app.schemas import SnapshotSource


@dataclass(frozen=True)
class BalancePoint:
    """A derived balance together with the date and source it came from."""

    balance_cents: int
    as_of_date: date
    source: SnapshotSource


async def latest_snapshot(session: AsyncSession, account_id: int) -> BalanceSnapshot | None:
    """Return an account's newest snapshot, breaking same-date ties by id."""
    statement = (
        select(BalanceSnapshot)
        .where(BalanceSnapshot.account_id == account_id)
        .order_by(BalanceSnapshot.as_of_date.desc(), BalanceSnapshot.id.desc())
        .limit(1)
    )
    return await session.scalar(statement)


async def derive_current_balance(session: AsyncSession, account_id: int) -> BalancePoint | None:
    """Derive the current balance for an account, or ``None`` when unknown.

    Only manual snapshots exist today. When imported transactions land, this is
    the single place to compare the newest snapshot's date with the newest
    transaction's booking date and return whichever is newer.
    """
    snapshot = await latest_snapshot(session, account_id)
    if snapshot is None:
        return None
    return BalancePoint(
        balance_cents=snapshot.balance_cents,
        as_of_date=snapshot.as_of_date,
        source=SnapshotSource(snapshot.source),
    )
