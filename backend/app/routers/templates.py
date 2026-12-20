"""Starter plan templates."""

from datetime import date
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, ConfigDict
from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import (
    Account,
    AgendaEntry,
    AllocationRule,
    ForecastItem,
    PotAllocation,
    TemplateApplication,
    User,
    VirtualAccount,
)

router = APIRouter(prefix="/api/templates", tags=["templates"])


class TemplatePreview(BaseModel):
    model_config = ConfigDict(extra="allow")
    template_key: str
    application_id: str
    backing_account_id: int
    virtual_account_id: int | None
    pot_name: str
    milestones: list[dict[str, Any]] = []
    forecast_items: list[dict[str, Any]] = []
    fixed_monthly_savings_cents: int | None = None
    payday_date: date | None = None


class TemplateApplyRead(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    application_id: str
    template_key: str
    virtual_account_id: int | None
    replaced: bool
    created_virtual_account: bool
    agenda_entry_ids: list[int]
    forecast_item_ids: list[int]
    allocation_rule_ids: list[int]


def _text(payload: dict[str, Any], *names: str) -> str | None:
    for name in names:
        value = payload.get(name)
        if value is not None:
            text = str(value).strip()
            if text:
                return text
    return None


def _int(payload: dict[str, Any], *names: str) -> int | None:
    for name in names:
        value = payload.get(name)
        if value is not None:
            return int(value)
    return None


def _date(payload: dict[str, Any], *names: str) -> date | None:
    for name in names:
        value = payload.get(name)
        if value is not None:
            return date.fromisoformat(str(value))
    return None


def _template_key(payload: dict[str, Any]) -> str:
    key = _text(payload, "template_type", "template", "kind")
    if key is None:
        raise HTTPException(status_code=422, detail="template_type is required")
    aliases = {
        "holiday": "holiday_trip",
        "trip": "holiday_trip",
        "holiday_trip": "holiday_trip",
        "house": "home_cost",
        "home": "home_cost",
        "home_cost": "home_cost",
    }
    key = aliases.get(key.lower())
    if key is None:
        raise HTTPException(status_code=422, detail="Unknown template_type")
    return key


def _application_id(payload: dict[str, Any], template_key: str, name: str) -> str:
    value = _text(payload, "application_id")
    if value:
        return value
    slug = "".join(char.lower() if char.isalnum() else "-" for char in name).strip("-")
    return f"{template_key}:{slug or 'starter'}"


async def _validate_account(session: AsyncSession, account_id: int) -> Account:
    account = await session.get(Account, account_id)
    if account is None or not account.is_active:
        raise HTTPException(
            status_code=422, detail="backing_account_id must reference an active account"
        )
    return account


def _monthly_milestone_dates(final_deadline: date, count: int, interval_months: int) -> list[date]:
    def shift_months(day: date, months: int) -> date:
        month_index = day.year * 12 + day.month - 1 - months
        year, month_zero = divmod(month_index, 12)
        month = month_zero + 1
        day_number = min(day.day, (28 if month == 2 else 30) if month in (4, 6, 9, 11) else 31)
        return date(year, month, day_number)

    return [
        shift_months(final_deadline, (count - 1 - index) * interval_months)
        for index in range(count)
    ]


def _milestone_dates(payload: dict[str, Any], final_deadline: date, count: int) -> list[date]:
    cadence = (_text(payload, "cadence", "interval") or "").lower()
    interval = _int(payload, "interval", "interval_value")
    interval_months = _int(payload, "interval_months")
    interval_days = _int(payload, "interval_days")

    if interval_months is not None:
        if interval_months <= 0:
            raise HTTPException(status_code=422, detail="interval_months must be positive")
        return _monthly_milestone_dates(final_deadline, count, interval_months)
    if interval_days is not None:
        if interval_days <= 0:
            raise HTTPException(status_code=422, detail="interval_days must be positive")
        from datetime import timedelta

        return [
            final_deadline - timedelta(days=(count - 1 - index) * interval_days)
            for index in range(count)
        ]
    if cadence == "monthly" or cadence.isdigit():
        months = interval or 1
        if months <= 0:
            raise HTTPException(status_code=422, detail="interval must be positive")
        return _monthly_milestone_dates(final_deadline, count, months)
    if cadence == "weekly":
        weeks = interval or 1
        if weeks <= 0:
            raise HTTPException(status_code=422, detail="interval must be positive")
        from datetime import timedelta

        return [
            final_deadline - timedelta(weeks=(count - 1 - index) * weeks) for index in range(count)
        ]
    if cadence == "daily":
        days = interval or 1
        if days <= 0:
            raise HTTPException(status_code=422, detail="interval must be positive")
        from datetime import timedelta

        return [
            final_deadline - timedelta(days=(count - 1 - index) * days) for index in range(count)
        ]
    raise HTTPException(status_code=422, detail="cadence and a positive interval are required")


def _holiday_preview(payload: dict[str, Any]) -> dict[str, Any]:
    name = _text(payload, "name", "pot_name", "plan_name")
    if name is None:
        raise HTTPException(status_code=422, detail="name is required")
    backing_account_id = _int(payload, "backing_account_id", "account_id")
    target_cents = _int(payload, "target_cents", "total_target_cents", "target_price_cents")
    final_deadline = _date(payload, "final_deadline", "deadline", "due_date")
    milestone_count = _int(payload, "number_of_milestones", "milestone_count", "milestones")
    if backing_account_id is None:
        raise HTTPException(status_code=422, detail="backing_account_id is required")
    if target_cents is None or target_cents <= 0:
        raise HTTPException(status_code=422, detail="target_cents must be positive")
    if final_deadline is None:
        raise HTTPException(status_code=422, detail="final_deadline is required")
    if milestone_count is None or milestone_count <= 0:
        raise HTTPException(status_code=422, detail="number_of_milestones must be positive")
    dates = _milestone_dates(payload, final_deadline, milestone_count)
    milestones = []
    for index, milestone_date in enumerate(dates):
        amount = target_cents * (index + 1) // milestone_count
        if index == milestone_count - 1:
            amount = target_cents
        milestones.append(
            {
                "title": f"{name} saving milestone {index + 1}",
                "date": milestone_date.isoformat(),
                "goal_type": "pot_target",
                "goal_amount_cents": amount,
            }
        )
    template_key = "holiday_trip"
    application_id = _application_id(payload, template_key, name)
    pot_id = _int(payload, "pot_id", "virtual_account_id")
    return {
        "template_key": template_key,
        "application_id": application_id,
        "backing_account_id": backing_account_id,
        "virtual_account_id": pot_id,
        "pot_name": name,
        "milestones": milestones,
        "forecast_items": [],
        "fixed_monthly_savings_cents": None,
        "payday_date": None,
    }


def _home_preview(payload: dict[str, Any]) -> dict[str, Any]:
    name = _text(payload, "name", "pot_name", "plan_name") or "House"
    backing_account_id = _int(payload, "backing_account_id", "account_id")
    fixed_savings = _int(payload, "fixed_monthly_savings_cents", "monthly_savings_cents")
    payday = _date(payload, "payday_date", "payday")
    if backing_account_id is None:
        raise HTTPException(status_code=422, detail="backing_account_id is required")
    if fixed_savings is None or fixed_savings <= 0:
        raise HTTPException(status_code=422, detail="fixed_monthly_savings_cents must be positive")
    if payday is None:
        raise HTTPException(status_code=422, detail="payday_date is required")

    expenses = payload.get("expense_items") or payload.get("expenses") or []
    if not isinstance(expenses, list):
        raise HTTPException(status_code=422, detail="expense_items must be a list")
    forecast_items: list[dict[str, Any]] = []
    for index, expense in enumerate(expenses):
        if not isinstance(expense, dict):
            raise HTTPException(status_code=422, detail="Each expense item must be an object")
        description = _text(expense, "description", "name")
        amount = _int(expense, "amount_cents", "target_cents")
        expense_date = _date(expense, "date", "start_date")
        if description is None or amount is None or amount <= 0 or expense_date is None:
            raise HTTPException(
                status_code=422,
                detail=(
                    f"expense_items[{index}] requires description, positive amount_cents, and date"
                ),
            )
        forecast_items.append(
            {
                "account_id": backing_account_id,
                "kind": "expense",
                "description": description,
                "amount_cents": amount,
                "start_date": expense_date.isoformat(),
                "end_date": None,
                "recurrence_rule": None,
                "is_confirmed": True,
            }
        )
    pot_id = _int(payload, "pot_id", "virtual_account_id")
    template_key = "home_cost"
    application_id = _application_id(payload, template_key, name)
    return {
        "template_key": template_key,
        "application_id": application_id,
        "backing_account_id": backing_account_id,
        "virtual_account_id": pot_id,
        "pot_name": name,
        "milestones": [],
        "forecast_items": forecast_items,
        "fixed_monthly_savings_cents": fixed_savings,
        "payday_date": payday.isoformat(),
    }


def _preview(payload: dict[str, Any]) -> dict[str, Any]:
    key = _template_key(payload)
    return _holiday_preview(payload) if key == "holiday_trip" else _home_preview(payload)


async def _existing_application(
    session: AsyncSession, application_id: str
) -> TemplateApplication | None:
    return await session.scalar(
        select(TemplateApplication).where(TemplateApplication.application_id == application_id)
    )


async def _replace_owned_records(session: AsyncSession, application: TemplateApplication) -> None:
    application_id = application.application_id
    await session.execute(
        delete(PotAllocation).where(PotAllocation.template_application_id == application_id)
    )
    await session.execute(
        delete(AllocationRule).where(AllocationRule.template_application_id == application_id)
    )
    await session.execute(
        delete(ForecastItem).where(ForecastItem.template_application_id == application_id)
    )
    await session.execute(
        delete(AgendaEntry).where(AgendaEntry.template_application_id == application_id)
    )
    await session.delete(application)
    await session.flush()
    if application.virtual_account_id is not None:
        pot = await session.get(VirtualAccount, application.virtual_account_id)
        if pot is not None and pot.template_application_id == application_id:
            await session.delete(pot)


@router.post("/preview", response_model=TemplatePreview)
async def preview_template(payload: dict[str, Any]) -> TemplatePreview:
    return TemplatePreview(**_preview(payload))


@router.post("/apply", response_model=TemplateApplyRead)
async def apply_template(
    payload: dict[str, Any],
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(current_user)],
) -> TemplateApplyRead:
    preview = _preview(payload)
    await _validate_account(session, preview["backing_account_id"])

    application_id = preview["application_id"]
    existing = await _existing_application(session, application_id)
    replaced = False
    if existing is not None:
        replace_confirmed = bool(payload.get("replace_confirmed", False))
        if not replace_confirmed:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "code": "replacement_confirmation_required",
                    "application_id": application_id,
                    "message": (
                        "Existing template-generated records will be replaced. "
                        "Set replace_confirmed=true to confirm."
                    ),
                },
            )
        await _replace_owned_records(session, existing)
        replaced = True
        await session.flush()

    pot_id = preview["virtual_account_id"]
    pot: VirtualAccount | None = None
    created_virtual_account = False
    if pot_id is not None:
        pot = await session.get(VirtualAccount, pot_id)
        if pot is None or not pot.is_active:
            raise HTTPException(
                status_code=422, detail="virtual_account_id must reference an active pot"
            )
    if pot is None:
        pot = VirtualAccount(
            backing_account_id=preview["backing_account_id"],
            name=preview["pot_name"],
            kind="savings",
            is_active=True,
            template_key=preview["template_key"],
            template_application_id=application_id,
        )
        session.add(pot)
        await session.flush()
        created_virtual_account = True

    agenda_ids: list[int] = []
    for milestone in preview["milestones"]:
        entry = AgendaEntry(
            title=milestone["title"],
            date=date.fromisoformat(milestone["date"]),
            notes="Generated by the holiday/trip starter template.",
            goal_type="pot_target",
            target_kind="pot",
            target_virtual_account_id=pot.id,
            target_account_id=None,
            goal_amount_cents=milestone["goal_amount_cents"],
            window_start=None,
            window_end=None,
            priority=0,
            template_key=preview["template_key"],
            template_application_id=application_id,
        )
        session.add(entry)
        await session.flush()
        agenda_ids.append(entry.id)

    forecast_ids: list[int] = []
    for item_payload in preview["forecast_items"]:
        item = ForecastItem(
            **item_payload,
            template_key=preview["template_key"],
            template_application_id=application_id,
        )
        session.add(item)
        await session.flush()
        forecast_ids.append(item.id)

    payday = preview["payday_date"]
    if payday is not None:
        payday_date = date.fromisoformat(payday)
        payday_entry = AgendaEntry(
            title="Payday total balance check",
            date=payday_date,
            notes=(
                "Check that total projected account balance is zero after planned payday spending."
            ),
            goal_type="cash_check",
            target_kind="unallocated",
            target_virtual_account_id=None,
            target_account_id=preview["backing_account_id"],
            goal_amount_cents=0,
            window_start=None,
            window_end=None,
            priority=0,
            template_key=preview["template_key"],
            template_application_id=application_id,
        )
        session.add(payday_entry)
        await session.flush()
        agenda_ids.append(payday_entry.id)

    allocation_ids: list[int] = []
    source_item_id = _int(payload, "source_forecast_item_id")
    if preview["template_key"] == "home_cost" and source_item_id is not None:
        source = await session.get(ForecastItem, source_item_id)
        if source is None:
            raise HTTPException(status_code=422, detail="Unknown source_forecast_item_id")
        rule = AllocationRule(
            scenario_id=_int(payload, "scenario_id") or 1,
            virtual_account_id=pot.id,
            source_item_id=source.id,
            mode="fixed",
            value=preview["fixed_monthly_savings_cents"],
            start_date=_date(payload, "savings_start_date")
            or (
                date.fromisoformat(preview["payday_date"])
                if preview["payday_date"] is not None
                else date.today()
            ),
            end_date=None,
            template_key=preview["template_key"],
            template_application_id=application_id,
        )
        session.add(rule)
        await session.flush()
        allocation_ids.append(rule.id)

    application = TemplateApplication(
        application_id=application_id,
        template_key=preview["template_key"],
        backing_account_id=preview["backing_account_id"],
        virtual_account_id=pot.id,
    )
    session.add(application)
    await session.commit()

    return TemplateApplyRead(
        application_id=application_id,
        template_key=preview["template_key"],
        virtual_account_id=pot.id,
        replaced=replaced,
        created_virtual_account=created_virtual_account,
        agenda_entry_ids=agenda_ids,
        forecast_item_ids=forecast_ids,
        allocation_rule_ids=allocation_ids,
    )
