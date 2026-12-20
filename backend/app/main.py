from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import cast

from fastapi import APIRouter, FastAPI
from slowapi import _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from starlette.types import ExceptionHandler

from app.auth import auth_backend, ensure_bootstrap_admin, fastapi_users
from app.config import get_settings
from app.rate_limit import limit_login_router, limiter
from app.routers import (
    accounts,
    agenda_entries,
    allocation_rules,
    balances,
    forecast_items,
    pot_allocations,
    projection,
    templates,
    users,
    virtual_accounts,
)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    get_settings()  # fail fast when a required secret is missing or still a placeholder
    await ensure_bootstrap_admin()
    yield


api = APIRouter(prefix="/api")


@api.get("/health")
async def health() -> dict[str, str]:
    return {"status": "ok"}


api.include_router(
    limit_login_router(fastapi_users.get_auth_router(auth_backend)),
    prefix="/auth/cookie",
    tags=["auth"],
)

app = FastAPI(
    title="Lookout",
    lifespan=lifespan,
    docs_url="/api/docs",
    openapi_url="/api/openapi.json",
    redoc_url=None,
)
app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, cast(ExceptionHandler, _rate_limit_exceeded_handler))
app.include_router(api)
app.include_router(users.router)
# Mount balances before accounts so /api/accounts/balances is not captured by
# /api/accounts/{account_id}.
app.include_router(balances.router)
app.include_router(accounts.router)
app.include_router(allocation_rules.router)
app.include_router(forecast_items.router)
app.include_router(agenda_entries.router)
app.include_router(virtual_accounts.router)
app.include_router(pot_allocations.router)
app.include_router(projection.router)
app.include_router(templates.router)
