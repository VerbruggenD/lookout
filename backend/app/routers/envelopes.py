"""Envelopes: create, edit, reorder, archive, and move money between them."""

from typing import Annotated

from fastapi import APIRouter, Query, Response, status
from sqlalchemy import delete, func, select

from app import planner
from app.engine import Kind, month_start
from app.models import Envelope, Milestone, Move, PlannedItem
from app.routers.common import CurrentUser, Session, Today, apply
from app.schemas import (
    EnvelopeCreate,
    EnvelopeOrder,
    EnvelopeRead,
    EnvelopeUpdate,
    TransferCreate,
    check_rule,
)

router = APIRouter(prefix="/api", tags=["envelopes"])


@router.get("/envelopes", response_model=list[EnvelopeRead])
async def list_envelopes(
    session: Session,
    _: CurrentUser,
    archived: Annotated[bool, Query()] = False,
) -> list[EnvelopeRead]:
    rows = await planner.envelopes(session, archived=archived)
    current = await planner.balances(session)
    return [planner.read_envelope(row, current.get(row.id, 0)) for row in rows]


@router.post("/envelopes", response_model=EnvelopeRead, status_code=status.HTTP_201_CREATED)
async def create_envelope(data: EnvelopeCreate, session: Session, _: CurrentUser) -> EnvelopeRead:
    top = await session.scalar(
        select(func.coalesce(func.max(Envelope.priority), 0)).where(Envelope.kind != Kind.BUFFER)
    )
    envelope = Envelope(
        name=data.name,
        kind=data.kind,
        rule_mode=data.rule_mode,
        rule_value=data.rule_value,
        priority=(top or 0) + 1,
        color=data.color or await planner.next_color(session),
        target_cents=data.target_cents,
        target_date=data.target_date,
        start_month=month_start(data.start_month) if data.start_month else None,
        opening_balance_cents=data.opening_balance_cents,
        spend_monthly=data.spend_monthly,
    )
    session.add(envelope)
    await session.commit()
    await session.refresh(envelope)
    return planner.read_envelope(envelope, envelope.opening_balance_cents)


@router.patch("/envelopes/{envelope_id}", response_model=EnvelopeRead)
async def update_envelope(
    envelope_id: int, data: EnvelopeUpdate, session: Session, _: CurrentUser
) -> EnvelopeRead:
    envelope = await planner.get_active_envelope(session, envelope_id)
    fields = data.model_dump(exclude_unset=True)
    if envelope.kind == Kind.BUFFER and set(fields) - {"name", "color", "opening_balance_cents"}:
        raise planner.bad_request("The buffer only takes a name, a colour and an opening balance")
    if fields.get("rule_mode") == "remainder":
        data.rule_value = 0
    apply(envelope, data)
    if envelope.start_month is not None:
        envelope.start_month = month_start(envelope.start_month)
    try:
        check_rule(
            envelope.kind,
            envelope.rule_mode,
            envelope.rule_value,
            envelope.target_cents,
            envelope.target_date,
        )
    except ValueError as error:
        raise planner.bad_request(str(error)) from error
    if envelope.spend_monthly and envelope.kind != Kind.FIXED_COSTS:
        raise planner.bad_request("Only fixed costs can be paid out every month")
    await session.commit()
    await session.refresh(envelope)
    current = await planner.balances(session)
    return planner.read_envelope(envelope, current.get(envelope.id, 0))


@router.put("/envelopes/order", response_model=list[EnvelopeRead])
async def reorder_envelopes(
    data: EnvelopeOrder, session: Session, _: CurrentUser
) -> list[EnvelopeRead]:
    rows = [row for row in await planner.envelopes(session) if row.kind != Kind.BUFFER]
    if sorted(data.ids) != sorted(row.id for row in rows):
        raise planner.bad_request("Send every envelope except the buffer exactly once")
    by_id = {row.id: row for row in rows}
    for position, envelope_id in enumerate(data.ids, start=1):
        by_id[envelope_id].priority = position
    await session.commit()
    return await list_envelopes(session, _)


@router.delete("/envelopes/{envelope_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_envelope(
    envelope_id: int, session: Session, _: CurrentUser, today: Today
) -> Response:
    """Delete an envelope without history; archive one with history.

    An archived envelope's balance moves to the buffer, and its milestones and
    planned items are removed.
    """
    envelope = await planner.get_active_envelope(session, envelope_id)
    if envelope.kind == Kind.BUFFER:
        raise planner.bad_request("The buffer cannot be deleted")
    has_moves = await session.scalar(
        select(func.count()).select_from(Move).where(Move.envelope_id == envelope_id)
    )
    if not has_moves:
        await session.delete(envelope)
        await session.commit()
        return Response(status_code=status.HTTP_204_NO_CONTENT)

    balance = (await planner.balances(session)).get(envelope_id, 0)
    if balance:
        buffer = await planner.buffer_envelope(session)
        note = f"Archived {envelope.name}"
        session.add_all(
            [
                Move(
                    envelope_id=envelope_id,
                    amount_cents=-balance,
                    reason="transfer",
                    date=today,
                    note=note,
                ),
                Move(
                    envelope_id=buffer.id,
                    amount_cents=balance,
                    reason="transfer",
                    date=today,
                    note=note,
                ),
            ]
        )
    await session.execute(delete(Milestone).where(Milestone.envelope_id == envelope_id))
    await session.execute(delete(PlannedItem).where(PlannedItem.envelope_id == envelope_id))
    envelope.is_archived = True
    await session.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/transfers", status_code=status.HTTP_201_CREATED, response_model=list[EnvelopeRead])
async def create_transfer(
    data: TransferCreate, session: Session, _: CurrentUser, today: Today
) -> list[EnvelopeRead]:
    source = await planner.get_active_envelope(session, data.from_envelope_id)
    target = await planner.get_active_envelope(session, data.to_envelope_id)
    note = data.note or f"{source.name} → {target.name}"
    session.add_all(
        [
            Move(
                envelope_id=source.id,
                amount_cents=-data.amount_cents,
                reason="transfer",
                date=today,
                note=note,
            ),
            Move(
                envelope_id=target.id,
                amount_cents=data.amount_cents,
                reason="transfer",
                date=today,
                note=note,
            ),
        ]
    )
    await session.commit()
    current = await planner.balances(session)
    return [planner.read_envelope(e, current.get(e.id, 0)) for e in (source, target)]
