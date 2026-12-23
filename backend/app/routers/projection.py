"""Projection: closed months from stored moves, then the plan from the engine."""

from typing import Annotated

from fastapi import APIRouter, Query

from app import planner
from app.routers.common import CurrentUser, Session, Today
from app.schemas import ProjectionRead

router = APIRouter(prefix="/api/projection", tags=["projection"])


@router.get("", response_model=ProjectionRead)
async def get_projection(
    session: Session,
    _: CurrentUser,
    today: Today,
    months: Annotated[int, Query(ge=1, le=60)] = 12,
) -> ProjectionRead:
    return await planner.projection(session, months, today)
