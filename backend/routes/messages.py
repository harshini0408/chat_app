from fastapi import APIRouter, Depends

from schemas.message import MessageOut
from services.auth_service import get_current_user
from services.message_service import get_conversation_messages, mark_conversation_read
from websocket.manager import manager

router = APIRouter(prefix="/api/conversations", tags=["Messages"])


@router.get("/{conversation_id}/messages", response_model=list[MessageOut])
async def list_messages(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
):
    return await get_conversation_messages(conversation_id, current_user["_id"])


@router.post("/{conversation_id}/read")
async def mark_read(
    conversation_id: str,
    current_user: dict = Depends(get_current_user),
):
    modified_count, other_id = await mark_conversation_read(
        conversation_id, current_user["_id"]
    )
    if modified_count > 0:
        await manager.send_to_user(
            str(other_id),
            {
                "type": "messages_read",
                "conversation_id": conversation_id,
                "reader_id": str(current_user["_id"]),
            },
        )
    return {"updated": modified_count}
