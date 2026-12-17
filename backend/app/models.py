"""SQLAlchemy models for users and their authentication tokens."""

from datetime import datetime

from fastapi_users_db_sqlalchemy import SQLAlchemyBaseUserTable
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyBaseAccessTokenTable
from sqlalchemy import DateTime, ForeignKey, Integer, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db import Base


class User(SQLAlchemyBaseUserTable[int], Base):
    """A planner user; all users share the same financial data."""

    __tablename__ = "users"

    id: Mapped[int] = mapped_column(  # pyright: ignore[reportIncompatibleVariableOverride]
        Integer, primary_key=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    access_tokens: Mapped[list["AccessToken"]] = relationship(
        back_populates="user", cascade="all, delete-orphan"
    )


class AccessToken(SQLAlchemyBaseAccessTokenTable[int], Base):
    """Opaque server-side session token stored in the httpOnly cookie."""

    __tablename__ = "access_tokens"

    user_id: Mapped[int] = mapped_column(  # pyright: ignore[reportIncompatibleVariableOverride]
        ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    expires_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    user: Mapped[User] = relationship(back_populates="access_tokens")
