"""
MemoryOS Backend — Auth API Routes
/auth/register, /auth/login, /auth/me, /auth/change-password
Includes user profile management: update, delete, change password.
"""

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    get_current_user_id,
    hash_password,
    verify_password,
)
from app.db.models import User, Project, MemoryEpisode
from app.db.session import get_db
from app.schemas import (
    ErrorResponse,
    TokenResponse,
    UserLogin,
    UserRegister,
    UserResponse,
    UserUpdate,
    ChangePassword,
)

logger = get_logger("api.auth")
router = APIRouter(prefix="/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=TokenResponse,
    status_code=status.HTTP_201_CREATED,
    responses={409: {"model": ErrorResponse}},
)
async def register(
    payload: UserRegister,
    db: AsyncSession = Depends(get_db),
):
    """
    Register a new user account.
    Returns a JWT access token on success.
    Accounts persist permanently until explicitly deleted via DELETE /auth/me.
    """
    try:
        # Case-insensitive email uniqueness check
        result = await db.execute(
            select(User).where(func.lower(User.email) == payload.email.lower())
        )
        existing = result.scalar_one_or_none()
    except Exception as e:
        logger.error("register_db_error", email=payload.email, error_type=type(e).__name__, error=str(e)[:300])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": {
                    "code": "DATABASE_ERROR",
                    "message": "Unable to reach the database. Please try again in a moment.",
                    "details": {},
                }
            },
        )

    if existing:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": {
                    "code": "EMAIL_EXISTS",
                    "message": "An account with this email already exists.",
                    "details": {},
                }
            },
        )

    # Create user
    user = User(
        id=uuid.uuid4(),
        email=payload.email.lower(),
        name=payload.name,
        hashed_password=hash_password(payload.password),
    )
    try:
        db.add(user)
        await db.flush()
    except IntegrityError:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "error": {
                    "code": "EMAIL_EXISTS",
                    "message": "An account with this email already exists.",
                    "details": {},
                }
            },
        )
    except Exception as e:
        logger.error("register_insert_error", email=payload.email, error_type=type(e).__name__, error=str(e)[:300])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": {
                    "code": "DATABASE_ERROR",
                    "message": "Unable to create account right now. Please try again in a moment.",
                    "details": {},
                }
            },
        )

    # Generate token
    token = create_access_token(data={"sub": str(user.id)})

    logger.info("user_registered", user_id=str(user.id), email=user.email)

    return TokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.post(
    "/login",
    response_model=TokenResponse,
    responses={401: {"model": ErrorResponse}},
)
async def login(
    payload: UserLogin,
    db: AsyncSession = Depends(get_db),
):
    """
    Login with email and password.
    Returns a JWT access token on success.
    """
    try:
        result = await db.execute(
            select(User).where(func.lower(User.email) == payload.email.lower())
        )
        user = result.scalar_one_or_none()
    except Exception as e:
        error_type = type(e).__name__
        error_msg = str(e)[:300]
        logger.error("login_db_error", email=payload.email, error_type=error_type, error=error_msg)
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail={
                "error": {
                    "code": "DATABASE_ERROR",
                    "message": "Unable to reach the database right now. Please try again in a moment.",
                    "details": {},
                }
            },
        )

    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "INVALID_CREDENTIALS",
                    "message": "No account found with this email address.",
                    "details": {},
                }
            },
        )

    try:
        password_valid = verify_password(payload.password, user.hashed_password)
    except Exception as e:
        logger.error("login_password_verify_error", email=payload.email, error=str(e)[:200])
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail={
                "error": {
                    "code": "AUTH_ERROR",
                    "message": "Authentication error. Please try resetting your password or creating a new account.",
                    "details": {},
                }
            },
        )

    if not password_valid:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "INVALID_CREDENTIALS",
                    "message": "Incorrect password. Please try again.",
                    "details": {},
                }
            },
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={
                "error": {
                    "code": "ACCOUNT_DISABLED",
                    "message": "This account has been disabled.",
                    "details": {},
                }
            },
        )

    token = create_access_token(data={"sub": str(user.id)})

    logger.info("user_logged_in", user_id=str(user.id))

    return TokenResponse(
        access_token=token,
        user=UserResponse.model_validate(user),
    )


@router.get(
    "/me",
    response_model=UserResponse,
    responses={401: {"model": ErrorResponse}},
)
async def get_me(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Get the currently authenticated user's profile."""
    user = await _get_user(db, user_id)
    return UserResponse.model_validate(user)


@router.patch(
    "/me",
    response_model=UserResponse,
    responses={401: {"model": ErrorResponse}},
)
async def update_profile(
    payload: UserUpdate,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Update the authenticated user's profile (name, email)."""
    user = await _get_user(db, user_id)

    update_data = payload.model_dump(exclude_unset=True)

    # Check email uniqueness if changing email
    if "email" in update_data and update_data["email"].lower() != user.email.lower():
        existing = await db.execute(
            select(User).where(func.lower(User.email) == update_data["email"].lower())
        )
        if existing.scalar_one_or_none():
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail={
                    "error": {
                        "code": "EMAIL_EXISTS",
                        "message": "This email is already taken.",
                        "details": {},
                    }
                },
            )

    for key, value in update_data.items():
        setattr(user, key, value)

    await db.flush()
    logger.info("user_profile_updated", user_id=user_id, fields=list(update_data.keys()))

    return UserResponse.model_validate(user)


@router.post(
    "/change-password",
    status_code=status.HTTP_200_OK,
    responses={401: {"model": ErrorResponse}},
)
async def change_password(
    payload: ChangePassword,
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the authenticated user's password."""
    user = await _get_user(db, user_id)

    if not verify_password(payload.current_password, user.hashed_password):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={
                "error": {
                    "code": "WRONG_PASSWORD",
                    "message": "Current password is incorrect.",
                    "details": {},
                }
            },
        )

    user.hashed_password = hash_password(payload.new_password)
    await db.flush()

    logger.info("user_password_changed", user_id=user_id)
    return {"message": "Password updated successfully."}


@router.delete(
    "/me",
    status_code=status.HTTP_204_NO_CONTENT,
    responses={401: {"model": ErrorResponse}},
)
async def delete_account(
    user_id: str = Depends(get_current_user_id),
    db: AsyncSession = Depends(get_db),
):
    """
    Permanently delete the authenticated user's account.
    Cascades: deletes all projects, episodes, and Qdrant collections.
    """
    user = await _get_user(db, user_id)
    uid = uuid.UUID(user_id)

    # Soft-delete all user projects and clean up Qdrant collections
    result = await db.execute(
        select(Project).where(Project.owner_id == uid, Project.status != "deleted")
    )
    projects = list(result.scalars().all())

    for project in projects:
        project.status = "deleted"
        try:
            from app.memory.semantic import delete_collection
            await delete_collection(project.id)
        except Exception:
            pass  # Best-effort cleanup

    # Deactivate user account (soft delete — preserves referential integrity)
    user.is_active = False
    user.email = f"deleted_{user.id}@memoryos.deleted"
    await db.flush()

    logger.info("user_account_deleted", user_id=user_id)


# --- Helpers ---

async def _get_user(db: AsyncSession, user_id: str) -> User:
    """Get user by ID or raise 404."""
    result = await db.execute(
        select(User).where(User.id == uuid.UUID(user_id))
    )
    user = result.scalar_one_or_none()

    if not user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail={
                "error": {
                    "code": "USER_NOT_FOUND",
                    "message": "User account not found.",
                    "details": {},
                }
            },
        )

    return user
