"""Planned items: expenses paid from an envelope and (one-time) incomes."""

from fastapi import APIRouter, Response, status
from sqlalchemy import select

from app.models import PlannedItem
from app.planner import bad_request, get_active_envelope, not_found
from app.routers.common import CurrentUser, Session, apply
from app.schemas import PlannedCreate, PlannedRead, PlannedUpdate

router = APIRouter(prefix="/api/planned", tags=["planned"])


@router.get("", response_model=list[PlannedRead])
async def list_planned(session: Session, _: CurrentUser) -> list[PlannedItem]:
    query = select(PlannedItem).order_by(PlannedItem.date, PlannedItem.id)
    return list((await session.scalars(query)).all())


@router.post("", response_model=PlannedRead, status_code=status.HTTP_201_CREATED)
async def create_planned(data: PlannedCreate, session: Session, _: CurrentUser) -> PlannedItem:
    if data.envelope_id is not None:
        await get_active_envelope(session, data.envelope_id)
    item = PlannedItem(**data.model_dump())
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.patch("/{item_id}", response_model=PlannedRead)
async def update_planned(
    item_id: int, data: PlannedUpdate, session: Session, _: CurrentUser
) -> PlannedItem:
    item = await session.get(PlannedItem, item_id)
    if item is None:
        raise not_found("Planned item")
    fields = data.model_dump(exclude_unset=True)
    if fields.get("envelope_id") is not None:
        await get_active_envelope(session, fields["envelope_id"])
    elif "envelope_id" in fields and item.direction == "out":
        raise bad_request("An expense must be paid from an envelope")
    apply(item, data)
    if item.end_date is not None and item.end_date < item.date:
        raise bad_request("The end date must not be before the date")
    await session.commit()
    await session.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_planned(item_id: int, session: Session, _: CurrentUser) -> Response:
    item = await session.get(PlannedItem, item_id)
    if item is None:
        raise not_found("Planned item")
    await session.delete(item)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
