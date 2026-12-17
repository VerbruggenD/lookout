"""User self-service and administrator user-management routes."""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from fastapi_users import exceptions
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import UserManager, current_user, get_user_manager
from app.db import get_session
from app.deps import require_admin
from app.models import User
from app.schemas import UserCreate, UserRead, UserUpdate

router = APIRouter(prefix="/api/users", tags=["users"])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")


def _already_exists() -> HTTPException:
    return HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Email already in use")


@router.get("/me", response_model=UserRead)
async def get_me(user: Annotated[User, Depends(current_user)]) -> User:
    """Return the currently authenticated user's account."""
    return user


@router.patch("/me", response_model=UserRead)
async def update_me(
    update: UserUpdate,
    request: Request,
    user: Annotated[User, Depends(current_user)],
    manager: Annotated[UserManager, Depends(get_user_manager)],
) -> User:
    """Update the current user's own account."""
    update_data = update.model_dump(exclude_unset=True, exclude={"is_superuser", "is_active"})
    safe_update = UserUpdate(**update_data)
    try:
        return await manager.update(safe_update, user, safe=True, request=request)
    except exceptions.UserAlreadyExists as exc:
        raise _already_exists() from exc


@router.get("", response_model=list[UserRead])
async def list_users(
    session: Annotated[AsyncSession, Depends(get_session)],
    _: Annotated[User, Depends(require_admin)],
) -> list[User]:
    """List all user accounts for an administrator."""
    return list((await session.scalars(select(User).order_by(User.id))).all())


@router.post("", response_model=UserRead, status_code=status.HTTP_201_CREATED)
async def create_user(
    user_create: UserCreate,
    request: Request,
    _: Annotated[User, Depends(require_admin)],
    manager: Annotated[UserManager, Depends(get_user_manager)],
) -> User:
    """Allow an administrator to create an account."""
    try:
        return await manager.create(user_create, safe=False, request=request)
    except exceptions.UserAlreadyExists as exc:
        raise _already_exists() from exc


@router.get("/{user_id}", response_model=UserRead)
async def get_user(
    user_id: int,
    _: Annotated[User, Depends(require_admin)],
    manager: Annotated[UserManager, Depends(get_user_manager)],
) -> User:
    """Return an account by identifier for an administrator."""
    try:
        return await manager.get(user_id)
    except exceptions.UserNotExists as exc:
        raise _not_found() from exc


@router.patch("/{user_id}", response_model=UserRead)
async def update_user(
    user_id: int,
    update: UserUpdate,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    manager: Annotated[UserManager, Depends(get_user_manager)],
) -> User:
    """Update an account as an administrator."""
    if user_id == admin.id and (update.is_superuser is False or update.is_active is False):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot remove your own admin access or deactivate yourself",
        )
    try:
        user = await manager.get(user_id)
    except exceptions.UserNotExists as exc:
        raise _not_found() from exc
    try:
        return await manager.update(update, user, safe=False, request=request)
    except exceptions.UserAlreadyExists as exc:
        raise _already_exists() from exc


@router.delete("/{user_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_user(
    user_id: int,
    request: Request,
    admin: Annotated[User, Depends(require_admin)],
    manager: Annotated[UserManager, Depends(get_user_manager)],
) -> Response:
    """Delete an account as an administrator."""
    if user_id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="You cannot delete your own account",
        )
    try:
        user = await manager.get(user_id)
    except exceptions.UserNotExists as exc:
        raise _not_found() from exc
    await manager.delete(user, request=request)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
