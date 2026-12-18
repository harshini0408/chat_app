from datetime import datetime

from pydantic import BaseModel


class MessageOut(BaseModel):
    id: str
    conversation_id: str
    sender_id: str
    sender_name: str | None = None
    receiver_id: str
    message: str
    timestamp: datetime
    is_read: bool


def to_message_out(doc: dict, sender_name: str | None = None) -> MessageOut:
    return MessageOut(
        id=str(doc["_id"]),
        conversation_id=str(doc["conversation_id"]),
        sender_id=str(doc["sender_id"]),
        sender_name=sender_name,
        receiver_id=str(doc["receiver_id"]),
        message=doc["message"],
        timestamp=doc["timestamp"],
        is_read=doc["is_read"],
    )
