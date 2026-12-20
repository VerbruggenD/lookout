"""Routes for planned allocations from forecast items to virtual accounts."""

from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import AllocationRule, ForecastItem, User, VirtualAccount
from app.schemas import AllocationRuleCreate

router = APIRouter(prefix="/api/allocation-rules", tags=["allocation-rules"])


class AllocationRuleRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: int
    scenario_id: int
    virtual_account_id: int
    source_item_id: int
    mode: str
    value: int
    start_date: date
    end_date: date | None


@router.get("", response_model=list[AllocationRuleRead])
async def list_allocation_rules(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> list[AllocationRule]:
    statement = select(AllocationRule).order_by(AllocationRule.start_date, AllocationRule.id)
    return list((await session.scalars(statement)).all())


@router.get("/{rule_id}", response_model=AllocationRuleRead)
async def get_allocation_rule(
    rule_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AllocationRule:
    rule = await session.get(AllocationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Allocation rule not found")
    return rule


@router.post("", response_model=AllocationRuleRead, status_code=status.HTTP_201_CREATED)
async def create_allocation_rule(
    payload: AllocationRuleCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AllocationRule:
    pot = await session.get(VirtualAccount, payload.virtual_account_id)
    if pot is None or not pot.is_active:
        raise HTTPException(status_code=422, detail="Unknown virtual account")
    source = await session.get(ForecastItem, payload.source_item_id)
    if source is None:
        raise HTTPException(status_code=422, detail="Unknown source forecast item")
    if source.kind != "income":
        raise HTTPException(status_code=422, detail="Source forecast item must be income")
    if pot.backing_account_id != source.account_id:
        raise HTTPException(
            status_code=422,
            detail="Virtual account and source forecast item must use the same backing account",
        )
    rule = AllocationRule(**payload.model_dump())
    session.add(rule)
    await session.commit()
    await session.refresh(rule)
    return rule


@router.put("/{rule_id}", response_model=AllocationRuleRead)
async def update_allocation_rule(
    rule_id: int,
    payload: AllocationRuleCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AllocationRule:
    rule = await session.get(AllocationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Allocation rule not found")
    pot = await session.get(VirtualAccount, payload.virtual_account_id)
    if pot is None or not pot.is_active:
        raise HTTPException(status_code=422, detail="Unknown virtual account")
    source = await session.get(ForecastItem, payload.source_item_id)
    if source is None:
        raise HTTPException(status_code=422, detail="Unknown source forecast item")
    if source.kind != "income":
        raise HTTPException(status_code=422, detail="Source forecast item must be income")
    if pot.backing_account_id != source.account_id:
        raise HTTPException(
            status_code=422,
            detail="Virtual account and source forecast item must use the same backing account",
        )
    for field, value in payload.model_dump().items():
        setattr(rule, field, value)
    await session.commit()
    await session.refresh(rule)
    return rule


@router.delete("/{rule_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_allocation_rule(
    rule_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> None:
    rule = await session.get(AllocationRule, rule_id)
    if rule is None:
        raise HTTPException(status_code=404, detail="Allocation rule not found")
    await session.delete(rule)
    await session.commit()
