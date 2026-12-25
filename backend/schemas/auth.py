from typing import Optional

from pydantic import BaseModel, Field

from schemas.user import UserMe


class SessionRequest(BaseModel):
    # Display-name hint only (used if the verified token carries no name).
    # Identity (uid/email) is ALWAYS taken from the verified Firebase token.
    name: Optional[str] = Field(default=None, max_length=100)


class SessionResponse(BaseModel):
    created: bool
    user: UserMe
