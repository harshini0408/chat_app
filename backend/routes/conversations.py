from fastapi import APIRouter, Depends

from schemas.conversation import ConversationCreate, ConversationOut
from services.auth_service import get_current_user
from services.conversation_service import (
    get_conversation_for_user,
    get_or_create_conversation,
    list_user_conversations,
)

router = APIRouter(prefix="/api/conversations", tags=["Conversations"])


@router.post("", response_model=ConversationOut)
async def create_or_get_conversation(
    payload: ConversationCreate,
    current_user: dict = Depends(get_current_user),
):
    return await get_or_create_conversation(current_user["_id"], payload.other_user_id)


@router.get("", response_model=list[ConversationOut])
async def get_conversations(current_user: dict = Depends(get_current_user)):
    return await list_user_conversations(current_user["_id"])


@router.get("/{conversation_id}", response_model=ConversationOut)
async def get_conversation(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
):
    return await get_conversation_for_user(conversation_id, current_user["_id"])
