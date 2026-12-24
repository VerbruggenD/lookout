"""Month close: compare the bank total with the plan and spread the difference."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import select

from app import planner
from app.models import CloseBalance, MonthClose
from app.routers.common import CurrentUser, Session, Today
from app.schemas import CloseBalanceIn, CloseCreate, ClosePreview, CloseRead

router = APIRouter(prefix="/api/closes", tags=["month close"])


async def _read(session: Session, close: MonthClose) -> CloseRead:
    rows = (
        await session.scalars(select(CloseBalance).where(CloseBalance.close_id == close.id))
    ).all()
    return CloseRead(
        id=close.id,
        month=close.month,
        actual_total_cents=close.actual_total_cents,
        planned_total_cents=close.planned_total_cents,
        difference_cents=close.actual_total_cents - close.planned_total_cents,
        balances=[
            CloseBalanceIn(real_account_id=r.real_account_id, balance_cents=r.balance_cents)
            for r in rows
        ],
    )


@router.get("", response_model=list[CloseRead])
async def list_closes(session: Session, _: CurrentUser) -> list[CloseRead]:
    closes = (await session.scalars(select(MonthClose).order_by(MonthClose.month.desc()))).all()
    return [await _read(session, close) for close in closes]


@router.get("/preview", response_model=ClosePreview)
async def preview_close(
    session: Session,
    _: CurrentUser,
    today: Today,
    month: Annotated[str, Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")],
) -> ClosePreview:
    year, number = (int(part) for part in month.split("-"))
    return await planner.close_preview(session, dt.date(year, number, 1), today)


@router.post("", response_model=CloseRead, status_code=status.HTTP_201_CREATED)
async def create_close(
    data: CloseCreate, session: Session, user: CurrentUser, today: Today
) -> CloseRead:
    close = await planner.create_close(session, data, user.id, today)
    return await _read(session, close)


@router.delete("/latest", status_code=status.HTTP_204_NO_CONTENT)
async def undo_latest_close(session: Session, _: CurrentUser, today: Today) -> Response:
    await planner.delete_latest_close(session, today)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
