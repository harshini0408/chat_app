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
    await conversations.create_index([("participants_key", ASCENDING)], unique=True)
    await conversations.create_index([("participants", ASCENDING), ("updated_at", DESCENDING)])
    await messages.create_index([("conversation_id", ASCENDING), ("timestamp", ASCENDING)])
    await users.update_many({"is_online": True}, {"$set": {"is_online": False}})


async def close_db() -> None:
    await client.close()
