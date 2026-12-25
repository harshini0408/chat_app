from datetime import datetime, timezone


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def new_user_doc(firebase_uid: str, name: str, email: str) -> dict:
    """Application profile. Credentials live in Firebase, never in MongoDB.

    `devices` stores embedded FCM registrations for this user; each entry is:
      {"device_id", "fcm_token", "platform", "is_active", "created_at", "updated_at"}
    """
    now = utcnow()
    return {
        "firebase_uid": firebase_uid,
        "name": name,
        "email": email,
        "devices": [],
        "created_at": now,
        "last_seen": now,
        "is_online": False,
    }
