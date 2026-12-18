import re

from fastapi import APIRouter, Depends, HTTPException, Query, status

from database import users
from schemas.user import UserPublic, to_public
from services.auth_service import get_current_user
from services.conversation_service import parse_object_id

router = APIRouter(prefix="/api/users", tags=["Users"])


@router.get("/search", response_model=list[UserPublic])
async def search_users(
    q: str = Query(default="", description="Search by name or email"),
    current_user: dict = Depends(get_current_user),
):
    term = q.strip()
    if not term:
        return []

    pattern = re.escape(term)
    cursor = (
        users.find(
            {
                "_id": {"$ne": current_user["_id"]},
                "$or": [
                    {"name": {"$regex": pattern, "$options": "i"}},
                    {"email": {"$regex": pattern, "$options": "i"}},
                ],
            }
        )
        .sort("name", 1)
        .limit(20)
    )
    docs = await cursor.to_list(length=20)
    return [to_public(doc) for doc in docs]


@router.get("/{user_id}", response_model=UserPublic)
async def get_user_profile(
    user_id: str,
    current_user: dict = Depends(get_current_user),
):
    oid = parse_object_id(user_id, "user ID")
    user_doc = await users.find_one({"_id": oid})
    if not user_doc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )
    return to_public(user_doc)
