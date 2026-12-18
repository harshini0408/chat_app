from fastapi import APIRouter, Depends, status

from schemas.auth import LoginRequest, SignupRequest, SignupResponse, TokenResponse
from schemas.user import UserMe, to_me
from services.auth_service import get_current_user, login_user, signup_user

router = APIRouter(prefix="/api/auth", tags=["Auth"])


@router.post(
    "/signup",
    response_model=SignupResponse,
    status_code=status.HTTP_201_CREATED,
)
async def signup(payload: SignupRequest):
    user_doc = await signup_user(payload)
    return SignupResponse(
        message="Account created successfully",
        user=to_me(user_doc),
    )


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest):
    token, user_doc = await login_user(payload)
    return TokenResponse(
        access_token=token,
        token_type="bearer",
        user=to_me(user_doc),
    )


@router.get("/me", response_model=UserMe)
async def me(current_user: dict = Depends(get_current_user)):
    return to_me(current_user)
