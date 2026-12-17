"""Balance snapshots and derived balance summaries.

Snapshots are shared planner data, so any authenticated user (member or admin)
may read and record them; account CRUD stays administrator-only. This router is
mounted before the accounts router so ``/api/accounts/balances`` is not captured
by ``/api/accounts/{account_id}``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.balances import derive_current_balance
from app.db import get_session
from app.models import Account, BalanceSnapshot, User
from app.schemas import (
    AccountBalance,
    AccountType,
    BalanceSnapshotCreate,
    BalanceSnapshotRead,
    BalancesSummary,
    CurrentBalance,
)

router = APIRouter(prefix="/api/accounts", tags=["balances"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")


async def _get_account_or_404(session: AsyncSession, account_id: int) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise _not_found()
    return account


@router.get("/balances", response_model=BalancesSummary)
async def list_balances(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> BalancesSummary:
    """Return every account's derived balance plus the combined total."""
    accounts = list((await session.scalars(select(Account).order_by(Account.id))).all())
    entries: list[AccountBalance] = []
    combined_balance_cents = 0
    for account in accounts:
        point = await derive_current_balance(session, account.id)
        if point is not None:
            combined_balance_cents += point.balance_cents
        entries.append(
            AccountBalance(
                id=account.id,
                name=account.name,
                type=AccountType(account.type),
                is_active=account.is_active,
                balance_cents=point.balance_cents if point else None,
                as_of_date=point.as_of_date if point else None,
                source=point.source if point else None,
            )
        )
    return BalancesSummary(
        accounts=entries,
        combined_balance_cents=combined_balance_cents,
    )


@router.post(
    "/{account_id}/snapshots",
    response_model=BalanceSnapshotRead,
    status_code=status.HTTP_201_CREATED,
)
async def create_snapshot(
    account_id: int,
    snapshot_create: BalanceSnapshotCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> BalanceSnapshot:
    """Record a manual balance snapshot for an account."""
    await _get_account_or_404(session, account_id)
    snapshot = BalanceSnapshot(account_id=account_id, **snapshot_create.model_dump())
    session.add(snapshot)
    await session.commit()
    await session.refresh(snapshot)
    return snapshot


@router.get("/{account_id}/snapshots", response_model=list[BalanceSnapshotRead])
async def list_snapshots(
    account_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> list[BalanceSnapshot]:
    """List an account's snapshots, newest date first, ties broken by id."""
    await _get_account_or_404(session, account_id)
    statement = (
        select(BalanceSnapshot)
        .where(BalanceSnapshot.account_id == account_id)
        .order_by(BalanceSnapshot.as_of_date.desc(), BalanceSnapshot.id.desc())
    )
    return list((await session.scalars(statement)).all())


@router.get("/{account_id}/balance", response_model=CurrentBalance)
async def get_current_balance(
    account_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> CurrentBalance:
    """Return the derived current balance, with null fields when unknown."""
    await _get_account_or_404(session, account_id)
    point = await derive_current_balance(session, account_id)
    if point is None:
        return CurrentBalance(balance_cents=None, as_of_date=None, source=None)
    return CurrentBalance(
        balance_cents=point.balance_cents,
        as_of_date=point.as_of_date,
        source=point.source,
    )
