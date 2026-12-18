from datetime import datetime, timezone

from bson import ObjectId


def new_message_doc(conversation_id: ObjectId, sender_id: ObjectId, receiver_id: ObjectId, text: str) -> dict:
    return {
        "conversation_id": conversation_id,
        "sender_id": sender_id,
        "receiver_id": receiver_id,
        "message": text,
        "timestamp": datetime.now(timezone.utc),
        "is_read": False,
    }
