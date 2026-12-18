from datetime import datetime
from typing import Optional

from pydantic import BaseModel


class UserPublic(BaseModel):
    id: str
    name: str
    is_online: bool = False
    last_seen: Optional[datetime] = None


class UserMe(UserPublic):
    email: str
    created_at: Optional[datetime] = None


def to_public(doc: dict) -> UserPublic:
    return UserPublic(
        id=str(doc["_id"]), name=doc["name"],
        is_online=doc.get("is_online", False), last_seen=doc.get("last_seen"),
    )


def to_me(doc: dict) -> UserMe:
    return UserMe(
        id=str(doc["_id"]), name=doc["name"], email=doc["email"],
        is_online=doc.get("is_online", False), last_seen=doc.get("last_seen"),
        created_at=doc.get("created_at"),
    )
