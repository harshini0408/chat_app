from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_user_doc(name: str, email: str, password_hash: str) -> dict:
    now = utcnow()
    return {
        "name": name,
        "email": email,
        "password_hash": password_hash,
        "created_at": now,
        "last_seen": now,
        "is_online": False,
    }
