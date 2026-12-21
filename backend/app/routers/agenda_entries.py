"""Agenda-entry routes: shared planner data any authenticated user may change."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import AgendaEntry, User
from app.schemas import AgendaEntryCreate, AgendaEntryRead, AgendaEntryUpdate

router = APIRouter(prefix="/api/agenda-entries", tags=["agenda-entries"])

# Columns revalidated together after a partial update. Goal fields join this
# tuple in Phase 2 when pots and goals are added.
_UPDATABLE_FIELDS = (
    "title",
    "date",
    "notes",
    "goal_type",
    "target_kind",
    "target_virtual_account_id",
    "target_account_id",
    "goal_amount_cents",
    "window_start",
    "window_end",
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Agenda entry not found")


async def _get_entry_or_404(session: AsyncSession, entry_id: int) -> AgendaEntry:
    entry = await session.get(AgendaEntry, entry_id)
    if entry is None:
        raise _not_found()
    return entry


@router.get("", response_model=list[AgendaEntryRead])
async def list_agenda_entries(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
    from_date: Annotated[date | None, Query()] = None,
    to_date: Annotated[date | None, Query()] = None,
) -> list[AgendaEntry]:
    """List agenda entries by date then id, optionally within an inclusive date range."""
    if from_date is not None and to_date is not None and from_date > to_date:
        raise RequestValidationError(
            [
                {
                    "type": "value_error",
                    "loc": ("query", "from_date"),
                    "msg": "Value error, from_date must not be after to_date",
                    "input": from_date.isoformat(),
                }
            ]
        )
    statement = select(AgendaEntry).order_by(AgendaEntry.date, AgendaEntry.id)
    if from_date is not None:
        statement = statement.where(AgendaEntry.date >= from_date)
    if to_date is not None:
        statement = statement.where(AgendaEntry.date <= to_date)
    return list((await session.scalars(statement)).all())


@router.get("/{entry_id}", response_model=AgendaEntryRead)
async def get_agenda_entry(
    entry_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AgendaEntry:
    """Return one agenda entry."""
    return await _get_entry_or_404(session, entry_id)


@router.post("", response_model=AgendaEntryRead, status_code=status.HTTP_201_CREATED)
async def create_agenda_entry(
    entry_create: AgendaEntryCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AgendaEntry:
    """Create an agenda entry for any authenticated user."""
    if "priority" in entry_create.model_fields_set:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="priority is not accepted",
        )
    entry = AgendaEntry(**entry_create.model_dump())
    session.add(entry)
    await session.commit()
    await session.refresh(entry)
    return entry


@router.patch("/{entry_id}", response_model=AgendaEntryRead)
async def update_agenda_entry(
    entry_id: int,
    entry_update: AgendaEntryUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> AgendaEntry:
    """Partially update an agenda entry, revalidating the merged result."""
    entry = await _get_entry_or_404(session, entry_id)
    changes = entry_update.model_dump(exclude_unset=True)
    merged: dict[str, Any] = {field: getattr(entry, field) for field in _UPDATABLE_FIELDS}
    merged.update(changes)
    try:
        validated = AgendaEntryCreate.model_validate(merged)
    except ValidationError as exc:
        errors = [
            {"loc": ("body", *error["loc"]), **{k: v for k, v in error.items() if k != "loc"}}
            for error in exc.errors(include_url=False, include_context=False)
        ]
        raise RequestValidationError(errors) from exc
    for field, value in validated.model_dump().items():
        setattr(entry, field, value)
    await session.commit()
    await session.refresh(entry)
    return entry


@router.delete("/{entry_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_agenda_entry(
    entry_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> Response:
    """Hard-delete an agenda entry; plan data is disposable."""
    entry = await _get_entry_or_404(session, entry_id)
    await session.delete(entry)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
