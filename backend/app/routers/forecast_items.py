"""Forecast-item routes: shared planner data any authenticated user may change.

Plan data is disposable, so every authenticated user (member or admin) may list,
create, update and delete forecast items; only account records themselves stay
administrator-only.
"""

from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from fastapi.exceptions import RequestValidationError
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import Account, ForecastItem, User
from app.schemas import (
    ForecastItemCreate,
    ForecastItemKind,
    ForecastItemRead,
    ForecastItemUpdate,
)

router = APIRouter(prefix="/api/forecast-items", tags=["forecast-items"])

# Columns revalidated together after a partial update. Phase 1 omits
# scenario_id, virtual_account_id and category_id; they join this tuple once
# those tables exist.
_UPDATABLE_FIELDS = (
    "account_id",
    "transfer_to_account_id",
    "kind",
    "description",
    "amount_cents",
    "amount_low_cents",
    "amount_high_cents",
    "slack_days",
    "start_date",
    "end_date",
    "recurrence_rule",
    "is_confirmed",
)


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Forecast item not found")


async def _get_item_or_404(session: AsyncSession, item_id: int) -> ForecastItem:
    item = await session.get(ForecastItem, item_id)
    if item is None:
        raise _not_found()
    return item


async def _ensure_accounts_exist(
    session: AsyncSession,
    account_id: int,
    transfer_to_account_id: int | None,
) -> None:
    if await session.get(Account, account_id) is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Account not found")
    if (
        transfer_to_account_id is not None
        and await session.get(Account, transfer_to_account_id) is None
    ):
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Transfer account not found",
        )


def _to_columns(payload: ForecastItemCreate) -> dict[str, Any]:
    """Convert a validated payload into ORM column values."""
    values = payload.model_dump()
    if payload.recurrence_rule is not None:
        values["recurrence_rule"] = payload.recurrence_rule.model_dump(mode="json")
    return values


@router.get("", response_model=list[ForecastItemRead])
async def list_forecast_items(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
    account_id: Annotated[int | None, Query()] = None,
    kind: Annotated[ForecastItemKind | None, Query()] = None,
) -> list[ForecastItem]:
    """List forecast items by start date, optionally filtered by account or kind."""
    statement = select(ForecastItem).order_by(ForecastItem.start_date, ForecastItem.id)
    if account_id is not None:
        statement = statement.where(ForecastItem.account_id == account_id)
    if kind is not None:
        statement = statement.where(ForecastItem.kind == kind.value)
    return list((await session.scalars(statement)).all())


@router.get("/{item_id}", response_model=ForecastItemRead)
async def get_forecast_item(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> ForecastItem:
    """Return one forecast item."""
    return await _get_item_or_404(session, item_id)


@router.post("", response_model=ForecastItemRead, status_code=status.HTTP_201_CREATED)
async def create_forecast_item(
    item_create: ForecastItemCreate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> ForecastItem:
    """Create a forecast item for any authenticated user."""
    await _ensure_accounts_exist(
        session,
        item_create.account_id,
        item_create.transfer_to_account_id,
    )
    item = ForecastItem(**_to_columns(item_create))
    session.add(item)
    await session.commit()
    await session.refresh(item)
    return item


@router.patch("/{item_id}", response_model=ForecastItemRead)
async def update_forecast_item(
    item_id: int,
    item_update: ForecastItemUpdate,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> ForecastItem:
    """Partially update a forecast item, revalidating the merged result."""
    item = await _get_item_or_404(session, item_id)
    changes = item_update.model_dump(exclude_unset=True)
    merged: dict[str, Any] = {field: getattr(item, field) for field in _UPDATABLE_FIELDS}
    merged.update(changes)
    try:
        validated = ForecastItemCreate.model_validate(merged)
    except ValidationError as exc:
        errors = [
            {"loc": ("body", *error["loc"]), **{k: v for k, v in error.items() if k != "loc"}}
            for error in exc.errors(include_url=False, include_context=False)
        ]
        raise RequestValidationError(errors) from exc
    await _ensure_accounts_exist(
        session,
        validated.account_id,
        validated.transfer_to_account_id,
    )
    for field, value in _to_columns(validated).items():
        setattr(item, field, value)
    await session.commit()
    await session.refresh(item)
    return item


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_forecast_item(
    item_id: int,
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> Response:
    """Hard-delete a forecast item; plan data is disposable."""
    item = await _get_item_or_404(session, item_id)
    await session.delete(item)
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)
