"""Household members: net income and save percentage."""

from fastapi import APIRouter, Response, status
from sqlalchemy import func, select

from app.models import Person
from app.planner import not_found
from app.routers.common import CurrentUser, Session, apply
from app.schemas import PersonCreate, PersonRead, PersonUpdate

router = APIRouter(prefix="/api/people", tags=["people"])


@router.get("", response_model=list[PersonRead])
async def list_people(session: Session, _: CurrentUser) -> list[Person]:
    return list(
        (await session.scalars(select(Person).order_by(Person.sort_order, Person.id))).all()
    )


@router.post("", response_model=PersonRead, status_code=status.HTTP_201_CREATED)
async def create_person(data: PersonCreate, session: Session, _: CurrentUser) -> Person:
    order = await session.scalar(select(func.coalesce(func.max(Person.sort_order), 0)))
    person = Person(**data.model_dump(), sort_order=(order or 0) + 1)
    session.add(person)
    await session.commit()
    await session.refresh(person)
    return person


@router.patch("/{person_id}", response_model=PersonRead)
async def update_person(
    person_id: int, data: PersonUpdate, session: Session, _: CurrentUser
) -> Person:
    person = await session.get(Person, person_id)
    if person is None:
        raise not_found("Person")
    apply(person, data)
    await session.commit()
    await session.refresh(person)
    return person


@router.delete("/{person_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_person(person_id: int, session: Session, _: CurrentUser) -> Response:
    person = await session.get(Person, person_id)
    if person is None:
        raise not_found("Person")
    await session.delete(person)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
