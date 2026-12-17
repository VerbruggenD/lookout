"""Real-account routes: anyone may read, only administrators may change."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Response, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.deps import require_admin
from app.models import Account, ForecastItem, User
from app.schemas import AccountCreate, AccountRead, AccountUpdate

router = APIRouter(prefix="/api/accounts", tags=["accounts"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")


def _has_forecast_items() -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="Account still has forecast items and cannot be deleted",
    )


async def _get_account_or_404(session: AsyncSession, account_id: int) -> Account:
    account = await session.get(Account, account_id)
    if account is None:
        raise _not_found()
    return account


@router.get("", response_model=list[AccountRead])
async def list_accounts(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> list[Account]:
    """List all real accounts for any authenticated user."""
    return list((await session.scalars(select(Account).order_by(Account.id))).all())


@router.get("/{account_id}", response_model=AccountRead)
async def get_account(
    account_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> Account:
    """Return one real account for any authenticated user."""
    return await _get_account_or_404(session, account_id)


@router.post("", response_model=AccountRead, status_code=status.HTTP_201_CREATED)
async def create_account(
    account_create: AccountCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_admin)],
) -> Account:
    """Create a real account as an administrator."""
    account = Account(**account_create.model_dump())
    session.add(account)
    await session.commit()
    await session.refresh(account)
    return account


@router.patch("/{account_id}", response_model=AccountRead)
async def update_account(
    account_id: int,
    account_update: AccountUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_admin)],
) -> Account:
    """Update a real account as an administrator."""
    account = await _get_account_or_404(session, account_id)
    for field, value in account_update.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    await session.commit()
    await session.refresh(account)
    return account


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_account(
    account_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_admin)],
) -> Response:
    """Delete a real account as an administrator."""
    account = await _get_account_or_404(session, account_id)
    referencing_item = await session.scalar(
        select(ForecastItem.id)
        .where(
            or_(
                ForecastItem.account_id == account_id,
                ForecastItem.transfer_to_account_id == account_id,
            )
        )
        .limit(1)
    )
    if referencing_item is not None:
        raise _has_forecast_items()
    await session.delete(account)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise _has_forecast_items() from exc
    return Response(status_code=status.HTTP_204_NO_CONTENT)
