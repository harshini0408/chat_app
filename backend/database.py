from pymongo import ASCENDING, AsyncMongoClient, DESCENDING

from config import settings

client: AsyncMongoClient = AsyncMongoClient(settings.mongodb_uri, tz_aware=True)
db = client[settings.db_name]

users = db["users"]
conversations = db["conversations"]
messages = db["messages"]


async def init_db() -> None:
    """Create indexes (idempotent) and reset stale online status."""
    await users.create_index([("email", ASCENDING)], unique=True)
    # Partial so legacy (not yet linked) users without firebase_uid don't collide.
    await users.create_index(
        [("firebase_uid", ASCENDING)],
        unique=True,
        name="firebase_uid_unique",
        partialFilterExpression={"firebase_uid": {"$type": "string"}},
    )
    await users.create_index(
        [("devices.device_id", ASCENDING)],
        name="devices_device_id_idx",
    )
    await users.create_index(
        [("devices.fcm_token", ASCENDING)],
        name="devices_fcm_token_idx",
    )
    await conversations.create_index([("participants_key", ASCENDING)], unique=True)
    await conversations.create_index([("participants", ASCENDING), ("updated_at", DESCENDING)])
    await messages.create_index([("conversation_id", ASCENDING), ("timestamp", ASCENDING)])
    await users.update_many({"is_online": True}, {"$set": {"is_online": False}})


async def close_db() -> None:
    await client.close()
