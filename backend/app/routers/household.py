"""Household settings: the day our budget month starts."""

from fastapi import APIRouter
from sqlalchemy import select

from app.models import Household
from app.routers.common import CurrentUser, Session
from app.schemas import HouseholdRead, HouseholdUpdate

router = APIRouter(prefix="/api/household", tags=["household"])


async def _household(session: Session) -> Household:
    household = await session.scalar(select(Household).where(Household.id == 1))
    if household is None:  # created by migration 0003; recreate if someone removed it
        household = Household(id=1, month_start_day=1)
        session.add(household)
        await session.flush()
    return household


@router.get("", response_model=HouseholdRead)
async def get_household(session: Session, _: CurrentUser) -> Household:
    return await _household(session)


@router.patch("", response_model=HouseholdRead)
async def update_household(data: HouseholdUpdate, session: Session, _: CurrentUser) -> Household:
    household = await _household(session)
    household.month_start_day = data.month_start_day
    await session.commit()
    await session.refresh(household)
    return household
