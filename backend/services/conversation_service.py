from bson import ObjectId
from fastapi import HTTPException, status
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from database import conversations, messages, users
from models.conversation import make_participants_key, new_conversation_doc
from schemas.conversation import ConversationOut, LastMessage


def parse_object_id(value: str, label: str = "ID") -> ObjectId:
    if not ObjectId.is_valid(value):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid {label}",
        )
    return ObjectId(value)


def build_conversation_out(
    conv: dict,
    other_user: dict,
    unread_count: int = 0,
) -> ConversationOut:
    raw_last = conv.get("last_message")
    last_message = None
    if raw_last:
        last_message = LastMessage(
            message_id=str(raw_last["message_id"]),
            sender_id=str(raw_last["sender_id"]),
            text=raw_last["text"],
            timestamp=raw_last["timestamp"],
        )

    return ConversationOut(
        id=str(conv["_id"]),
        other_user_id=str(other_user["_id"]),
        other_user_name=other_user["name"],
        other_user_online=other_user.get("is_online", False),
        other_user_last_seen=other_user.get("last_seen"),
        last_message=last_message,
        unread_count=unread_count,
        created_at=conv["created_at"],
        updated_at=conv["updated_at"],
    )


async def _unread_count_for(conv_id: ObjectId, user_id: ObjectId) -> int:
    return await messages.count_documents(
        {
            "conversation_id": conv_id,
            "receiver_id": user_id,
            "is_read": False,
        }
    )


async def get_or_create_conversation(
    current_user_id: ObjectId, other_user_id_str: str
) -> ConversationOut:
    other_oid = parse_object_id(other_user_id_str, "user ID")
    if other_oid == current_user_id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Cannot create a conversation with yourself",
        )

    other_user = await users.find_one({"_id": other_oid})
    if not other_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="User not found",
        )

    key = make_participants_key(current_user_id, other_oid)
    conv = await conversations.find_one({"participants_key": key})
    if not conv:
        doc = new_conversation_doc(current_user_id, other_oid)
        try:
            res = await conversations.insert_one(doc)
            doc["_id"] = res.inserted_id
            conv = doc
        except DuplicateKeyError:
            conv = await conversations.find_one({"participants_key": key})

    unread = await _unread_count_for(conv["_id"], current_user_id)
    return build_conversation_out(conv, other_user, unread_count=unread)


async def list_user_conversations(current_user_id: ObjectId) -> list[ConversationOut]:
    conv_docs = await (
        conversations.find({"participants": current_user_id})
        .sort("updated_at", DESCENDING)
        .to_list(length=None)
    )
    if not conv_docs:
        return []

    other_ids: list[ObjectId] = []
    conv_to_other: dict[ObjectId, ObjectId] = {}
    for conv in conv_docs:
        others = [pid for pid in conv["participants"] if pid != current_user_id]
        if len(others) != 1:
            continue
        other_id = others[0]
        other_ids.append(other_id)
        conv_to_other[conv["_id"]] = other_id

    user_docs = await users.find({"_id": {"$in": other_ids}}).to_list(length=None)
    user_map = {u["_id"]: u for u in user_docs}

    conv_ids = list(conv_to_other.keys())
    pipeline = [
        {
            "$match": {
                "conversation_id": {"$in": conv_ids},
                "receiver_id": current_user_id,
                "is_read": False,
            }
        },
        {"$group": {"_id": "$conversation_id", "count": {"$sum": 1}}},
    ]
    unread_cursor = await messages.aggregate(pipeline)
    unread_docs = await unread_cursor.to_list(length=None)
    unread_map = {d["_id"]: d["count"] for d in unread_docs}

    result: list[ConversationOut] = []
    for conv in conv_docs:
        other_id = conv_to_other.get(conv["_id"])
        if not other_id:
            continue
        other_user = user_map.get(other_id)
        if not other_user:
            continue
        result.append(
            build_conversation_out(
                conv,
                other_user,
                unread_count=unread_map.get(conv["_id"], 0),
            )
        )
    return result


async def get_conversation_for_user(
    conversation_id_str: str, current_user_id: ObjectId
) -> ConversationOut:
    conv_oid = parse_object_id(conversation_id_str, "conversation ID")
    conv = await conversations.find_one({"_id": conv_oid})
    if not conv:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation not found",
        )
    if current_user_id not in conv["participants"]:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Not authorized to access this conversation",
        )

    others = [pid for pid in conv["participants"] if pid != current_user_id]
    if len(others) != 1:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid one-to-one conversation",
        )
    other_user = await users.find_one({"_id": others[0]})
    if not other_user:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Conversation participant not found",
        )
    unread = await _unread_count_for(conv["_id"], current_user_id)
    return build_conversation_out(conv, other_user, unread_count=unread)
