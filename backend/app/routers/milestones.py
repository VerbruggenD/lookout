"""Milestones: a dated balance an envelope should reach."""

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from app.models import Milestone
from app.planner import get_active_envelope, not_found
from app.routers.common import CurrentUser, Session, apply
from app.schemas import MilestoneCreate, MilestoneRead, MilestoneUpdate

router = APIRouter(prefix="/api/milestones", tags=["milestones"])


@router.get("", response_model=list[MilestoneRead])
async def list_milestones(session: Session, _: CurrentUser) -> list[Milestone]:
    query = select(Milestone).order_by(Milestone.date, Milestone.id)
    return list((await session.scalars(query)).all())


@router.post("", response_model=MilestoneRead, status_code=status.HTTP_201_CREATED)
async def create_milestone(data: MilestoneCreate, session: Session, _: CurrentUser) -> Milestone:
    await get_active_envelope(session, data.envelope_id)
    milestone = Milestone(**data.model_dump())
    session.add(milestone)
    await session.commit()
    await session.refresh(milestone)
    return milestone


@router.patch("/{milestone_id}", response_model=MilestoneRead)
async def update_milestone(
    milestone_id: int, data: MilestoneUpdate, session: Session, _: CurrentUser
) -> Milestone:
    milestone = await session.get(Milestone, milestone_id)
    if milestone is None:
        raise not_found("Milestone")
    if data.envelope_id is not None:
        await get_active_envelope(session, data.envelope_id)
    apply(milestone, data)
    await session.commit()
    await session.refresh(milestone)
    return milestone


@router.delete("/{milestone_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_milestone(milestone_id: int, session: Session, _: CurrentUser) -> Response:
    milestone = await session.get(Milestone, milestone_id)
    if milestone is None:
        raise not_found("Milestone")
    await session.delete(milestone)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
