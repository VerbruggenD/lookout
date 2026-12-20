"""Routes for the shared pot allocation ledger."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import PotAllocation, User, VirtualAccount
from app.schemas import PotAllocationCreate, PotAllocationRead

router = APIRouter(prefix="/api/pot-allocations", tags=["pot-allocations"])


@router.get("", response_model=list[PotAllocationRead])
async def list_pot_allocations(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> list[PotAllocation]:
    result = await session.scalars(
        select(PotAllocation).order_by(PotAllocation.date, PotAllocation.id)
    )
    return list(result.all())


@router.get("/{item_id}", response_model=PotAllocationRead)
async def get_pot_allocation(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> PotAllocation:
    item = await session.get(PotAllocation, item_id)
    if item is None:
        raise HTTPException(status_code=404, detail="Pot allocation not found")
    return item


@router.post("", response_model=PotAllocationRead, status_code=status.HTTP_201_CREATED)
async def create_pot_allocation(
    payload: PotAllocationCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> PotAllocation:
    if await session.get(VirtualAccount, payload.virtual_account_id) is None:
        raise HTTPException(
            status_code=422,
            detail="virtual_account_id must reference an existing virtual account",
        )
    item = PotAllocation(**payload.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item
