import re

from pydantic import BaseModel, Field, field_validator, model_validator

from schemas.user import UserMe

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class SignupRequest(BaseModel):
    name: str = Field(min_length=1, max_length=60)
    email: str
    password: str = Field(min_length=6, max_length=72)
    confirm_password: str

    @field_validator("name")
    @classmethod
    def strip_name(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("Name is required")
        return v

    @field_validator("email")
    @classmethod
    def valid_email(cls, v: str) -> str:
        v = v.strip().lower()
        if not EMAIL_RE.match(v):
            raise ValueError("Invalid email address")
        return v

    @model_validator(mode="after")
    def validate_passwords(self) -> "SignupRequest":
        if len(self.password.encode("utf-8")) > 72:
            raise ValueError("Password must be at most 72 bytes")
        if self.password != self.confirm_password:
            raise ValueError("Passwords do not match")
        return self


class LoginRequest(BaseModel):
    email: str
    password: str

    @field_validator("email")
    @classmethod
    def norm_email(cls, v: str) -> str:
        return v.strip().lower()


class SignupResponse(BaseModel):
    message: str
    user: UserMe


class TokenResponse(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserMe
