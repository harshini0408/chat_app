from bson import ObjectId
from fastapi import HTTPException, status
from pymongo import ASCENDING

from database import conversations, messages, users
from models.message import new_message_doc
from schemas.message import MessageOut, to_message_out
from services.conversation_service import parse_object_id


async def verify_conversation_participant(
    conversation_id_str: str, user_id: ObjectId
) -> tuple[dict, ObjectId]:
    conv_oid = parse_object_id(conversation_id_str, "conversation ID")
    conv = await conversations.find_one({"_id": conv_oid})
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )

    participants = conv.get("participants", [])
    if len(participants) != 2 or user_id not in participants:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this conversation",
        )

    other_id = participants[1] if participants[0] == user_id else participants[0]
    return conv, other_id


async def get_conversation_messages(
    conversation_id_str: str, current_user_id: ObjectId
) -> list[MessageOut]:
    conv, _ = await verify_conversation_participant(
        conversation_id_str, current_user_id
    )
    participant_docs = await users.find(
        {"_id": {"$in": conv["participants"]}}, {"name": 1}
    ).to_list(length=None)
    name_map = {u["_id"]: u["name"] for u in participant_docs}

    msg_docs = await (
        messages.find({"conversation_id": conv["_id"]})
        .sort("timestamp", ASCENDING)
        .to_list(length=None)
    )
    return [
        to_message_out(doc, sender_name=name_map.get(doc["sender_id"]))
        for doc in msg_docs
    ]


async def create_and_persist_message(
    conversation_id_str: str, sender_id: ObjectId, text: str
) -> dict:
    clean_text = (text or "").strip()
    if not clean_text:
        raise ValueError("Message cannot be empty")
    if len(clean_text) > 4000:
        raise ValueError("Message exceeds 4000 characters")

    conv, receiver_id = await verify_conversation_participant(
        conversation_id_str, sender_id
    )
    participants = conv["participants"]
    if sender_id not in participants or receiver_id not in participants:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Sender or receiver does not belong to this conversation",
        )

    msg_doc = new_message_doc(conv["_id"], sender_id, receiver_id, clean_text)
    res = await messages.insert_one(msg_doc)
    msg_doc["_id"] = res.inserted_id

    await conversations.update_one(
        {"_id": conv["_id"]},
        {
            "$set": {
                "last_message": {
                    "message_id": msg_doc["_id"],
                    "sender_id": sender_id,
                    "text": clean_text,
                    "timestamp": msg_doc["timestamp"],
                },
                "updated_at": msg_doc["timestamp"],
            }
        },
    )
    return msg_doc


async def mark_conversation_read(
    conversation_id_str: str, reader_id: ObjectId
) -> tuple[int, ObjectId]:
    conv, other_id = await verify_conversation_participant(
        conversation_id_str, reader_id
    )
    res = await messages.update_many(
        {
            "conversation_id": conv["_id"],
            "receiver_id": reader_id,
            "is_read": False,
        },
        {"$set": {"is_read": True}},
    )
    return res.modified_count, other_id
