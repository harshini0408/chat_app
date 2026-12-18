from datetime import datetime, timezone

from bson import ObjectId


def make_participants_key(a: ObjectId, b: ObjectId) -> str:
    return "_".join(sorted([str(a), str(b)]))


def new_conversation_doc(a: ObjectId, b: ObjectId) -> dict:
    now = datetime.now(timezone.utc)
    ids = sorted([a, b], key=str)
    return {
        "participants": ids,
        "participants_key": make_participants_key(a, b),
        "last_message": None,
        "created_at": now,
        "updated_at": now,
    }
