"""Virtual-account routes: shared planner data any authenticated user may change."""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Response, status
from pydantic import ValidationError
from sqlalchemy import case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import Account, PotAllocation, User, VirtualAccount
from app.schemas import (
    VirtualAccountBalance,
    VirtualAccountCreate,
    VirtualAccountRead,
    VirtualAccountUpdate,
)

router = APIRouter(prefix="/api/virtual-accounts", tags=["virtual-accounts"])
_UPDATABLE_FIELDS = ("backing_account_id", "name", "kind", "is_active")


def _not_found() -> HTTPException:
    return HTTPException(status_code=404, detail="Virtual account not found")


async def _get_or_404(session: AsyncSession, item_id: int) -> VirtualAccount:
    item = await session.get(VirtualAccount, item_id)
    if item is None:
        raise _not_found()
    return item


async def _validate_backing(session: AsyncSession, account_id: int) -> None:
    account = await session.get(Account, account_id)
    if account is None or not account.is_active:
        raise HTTPException(
            status_code=422, detail="backing_account_id must reference an active account"
        )


@router.get("", response_model=list[VirtualAccountRead])
async def list_virtual_accounts(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> list[VirtualAccount]:
    return list((await session.scalars(select(VirtualAccount).order_by(VirtualAccount.id))).all())


@router.get("/{item_id}", response_model=VirtualAccountRead)
async def get_virtual_account(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> VirtualAccount:
    return await _get_or_404(session, item_id)


@router.get("/{item_id}/balance", response_model=VirtualAccountBalance)
async def get_virtual_account_balance(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> VirtualAccountBalance:
    """Return the ledger balance for this pot, independently of its backing account."""
    await _get_or_404(session, item_id)
    amount = case(
        (PotAllocation.kind == "allocate", PotAllocation.amount_cents),
        else_=-PotAllocation.amount_cents,
    )
    total = await session.scalar(
        select(func.coalesce(func.sum(amount), 0)).where(
            PotAllocation.virtual_account_id == item_id
        )
    )
    return VirtualAccountBalance(balance_cents=int(total or 0))


@router.post("", response_model=VirtualAccountRead, status_code=status.HTTP_201_CREATED)
async def create_virtual_account(
    payload: VirtualAccountCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> VirtualAccount:
    await _validate_backing(session, payload.backing_account_id)
    item = VirtualAccount(**payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.patch("/{item_id}", response_model=VirtualAccountRead)
async def update_virtual_account(
    item_id: int,
    payload: VirtualAccountUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> VirtualAccount:
    item = await _get_or_404(session, item_id)
    merged: dict[str, Any] = {field: getattr(item, field) for field in _UPDATABLE_FIELDS}
    merged.update(payload.model_dump(exclude_unset=True))
    try:
        validated = VirtualAccountCreate.model_validate(merged)
    except ValidationError as exc:
        from fastapi.exceptions import RequestValidationError

        raise RequestValidationError(
            [
                {"loc": ("body", *e["loc"]), **{k: v for k, v in e.items() if k != "loc"}}
                for e in exc.errors(include_url=False, include_context=False)
            ]
        ) from exc
    await _validate_backing(session, validated.backing_account_id)
    for field, value in validated.model_dump().items():
        setattr(item, field, value)
    await session.commit()
    await session.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_virtual_account(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> Response:
    item = await _get_or_404(session, item_id)
    await session.delete(item)
    await session.commit()
    return Response(status_code=204)
