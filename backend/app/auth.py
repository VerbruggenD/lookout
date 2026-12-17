"""FastAPI Users wiring: password hashing, opaque cookie sessions, current user."""

from collections.abc import AsyncIterator
from typing import Annotated, Any, cast

from fastapi import Depends
from fastapi_users import BaseUserManager, FastAPIUsers, IntegerIDMixin
from fastapi_users.authentication import AuthenticationBackend, CookieTransport
from fastapi_users.authentication.strategy.db import DatabaseStrategy
from fastapi_users.password import PasswordHelper
from fastapi_users_db_sqlalchemy import SQLAlchemyUserDatabase
from fastapi_users_db_sqlalchemy.access_token import SQLAlchemyAccessTokenDatabase
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import get_settings
from app.db import AsyncSessionLocal, get_session
from app.models import AccessToken, User

_settings = get_settings()


class UserManager(IntegerIDMixin, BaseUserManager[User, int]):
    reset_password_token_secret = _settings.secret_key.get_secret_value()
    verification_token_secret = _settings.secret_key.get_secret_value()


async def get_user_db(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncIterator[SQLAlchemyUserDatabase[User, int]]:
    yield SQLAlchemyUserDatabase(session, User)


async def get_user_manager(
    user_db: Annotated[SQLAlchemyUserDatabase[User, int], Depends(get_user_db)],
) -> AsyncIterator[UserManager]:
    yield UserManager(user_db)


async def get_access_token_db(
    session: Annotated[AsyncSession, Depends(get_session)],
) -> AsyncIterator[SQLAlchemyAccessTokenDatabase[Any]]:
    token_db = SQLAlchemyAccessTokenDatabase(session, AccessToken)
    yield cast(SQLAlchemyAccessTokenDatabase[Any], token_db)


async def get_database_strategy(
    access_token_db: Annotated[SQLAlchemyAccessTokenDatabase[Any], Depends(get_access_token_db)],
) -> DatabaseStrategy[User, int, Any]:
    return DatabaseStrategy(
        access_token_db,
        lifetime_seconds=_settings.session_lifetime_seconds,
    )


cookie_transport = CookieTransport(
    cookie_name=_settings.cookie_name,
    cookie_max_age=_settings.session_lifetime_seconds,
    cookie_secure=_settings.cookie_secure,
)

auth_backend = AuthenticationBackend(
    name="cookie",
    transport=cookie_transport,
    get_strategy=get_database_strategy,
)

fastapi_users = FastAPIUsers[User, int](get_user_manager, [auth_backend])
current_user = fastapi_users.current_user(active=True)
current_user_optional = fastapi_users.current_user(optional=True, active=True)


async def ensure_bootstrap_admin() -> None:
    """Create the first admin from environment variables when no users exist yet."""
    settings = get_settings()
    if settings.bootstrap_admin_email is None or settings.bootstrap_admin_password is None:
        return

    async with AsyncSessionLocal() as session:
        user_count = await session.scalar(select(func.count()).select_from(User))
        if user_count:
            return

        hashed_password = PasswordHelper().hash(
            settings.bootstrap_admin_password.get_secret_value()
        )
        session.add(
            User(
                email=settings.bootstrap_admin_email,
                hashed_password=hashed_password,
                is_active=True,
                is_superuser=True,
                is_verified=True,
            )
        )
        await session.commit()
