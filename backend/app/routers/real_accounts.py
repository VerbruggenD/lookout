"""Bank accounts: names only, used to enter balances at month close."""

from fastapi import APIRouter, HTTPException, Response, status
from sqlalchemy import func, select

from app.models import CloseBalance, RealAccount
from app.planner import not_found
from app.routers.common import CurrentUser, Session, apply
from app.schemas import RealAccountCreate, RealAccountRead, RealAccountUpdate

router = APIRouter(prefix="/api/real-accounts", tags=["real accounts"])


@router.get("", response_model=list[RealAccountRead])
async def list_real_accounts(session: Session, _: CurrentUser) -> list[RealAccount]:
    query = select(RealAccount).order_by(RealAccount.sort_order, RealAccount.id)
    return list((await session.scalars(query)).all())


@router.post("", response_model=RealAccountRead, status_code=status.HTTP_201_CREATED)
async def create_real_account(
    data: RealAccountCreate, session: Session, _: CurrentUser
) -> RealAccount:
    order = await session.scalar(select(func.coalesce(func.max(RealAccount.sort_order), 0)))
    account = RealAccount(name=data.name, sort_order=(order or 0) + 1)
    session.add(account)
    await session.commit()
    await session.refresh(account)
    return account


@router.patch("/{account_id}", response_model=RealAccountRead)
async def update_real_account(
    account_id: int, data: RealAccountUpdate, session: Session, _: CurrentUser
) -> RealAccount:
    account = await session.get(RealAccount, account_id)
    if account is None:
        raise not_found("Bank account")
    apply(account, data)
    await session.commit()
    await session.refresh(account)
    return account


@router.delete("/{account_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_real_account(account_id: int, session: Session, _: CurrentUser) -> Response:
    account = await session.get(RealAccount, account_id)
    if account is None:
        raise not_found("Bank account")
    used = await session.scalar(
        select(func.count())
        .select_from(CloseBalance)
        .where(CloseBalance.real_account_id == account_id)
    )
    if used:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="This account has closed months; hide it instead of deleting it",
        )
    await session.delete(account)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
