"""Shared dependencies for planner routes: every route needs a logged-in user."""

import datetime as dt
from typing import Annotated

from fastapi import Depends
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import current_user
from app.db import get_session
from app.models import User

Session = Annotated[AsyncSession, Depends(get_session)]
CurrentUser = Annotated[User, Depends(current_user)]


def today() -> dt.date:
    """The server's local date (a dependency so tests can pin it)."""
    return dt.date.today()


Today = Annotated[dt.date, Depends(today)]


def apply(target: object, update: BaseModel) -> None:
    """Copy the fields the client actually sent onto an ORM object."""
    for key, value in update.model_dump(exclude_unset=True).items():
        setattr(target, key, value)
