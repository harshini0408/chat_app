from fastapi import APIRouter, Depends

from schemas.auth import SessionRequest, SessionResponse
from schemas.user import UserMe, to_me
from services.auth_service import (
    get_current_user,
    get_or_create_profile,
    get_verified_claims,
)

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post("/session", response_model=SessionResponse)
async def create_session(
    payload: SessionRequest | None = None,
    claims: dict = Depends(get_verified_claims),
):
    """Called by React after Firebase sign-in/sign-up.

    Idempotent: creates the MongoDB profile on first call, returns it afterwards.
    """
    user_doc, created = await get_or_create_profile(
        claims, payload.name if payload else None
    )
    return SessionResponse(created=created, user=to_me(user_doc))


@router.get("/me", response_model=UserMe)
async def me(current_user: dict = Depends(get_current_user)):
    return to_me(current_user)
