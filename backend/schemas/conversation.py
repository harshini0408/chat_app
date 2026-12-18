from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class ConversationCreate(BaseModel):
    other_user_id: str


class LastMessage(BaseModel):
    message_id: str
    sender_id: str
    text: str
    timestamp: datetime


class ConversationOut(BaseModel):
    id: str
    other_user_id: str
    other_user_name: str
    other_user_online: bool = False
    other_user_last_seen: Optional[datetime] = None
    last_message: Optional[LastMessage] = None
    unread_count: int = 0
    created_at: datetime
    updated_at: datetime
