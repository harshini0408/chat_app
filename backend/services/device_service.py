"""Embedded device registration storage inside the MongoDB `users` collection."""

from bson import ObjectId

from database import users
from models.user import utcnow


async def register_device(
    user_oid: ObjectId,
    device_id: str,
    fcm_token: str,
    platform: str,
) -> dict:
    """Upsert a device entry for `user_oid` and safely transfer ownership.

    Guarantees:
    - No other user keeps the same `device_id` or `fcm_token` (account switch).
    - No duplicate `device_id` or `fcm_token` exists inside `user_oid.devices`.
    - `created_at` is preserved when refreshing an existing device on the same user.
    """
    raw_now = utcnow()
    # Match MongoDB's millisecond datetime precision so responses stay consistent.
    now = raw_now.replace(microsecond=(raw_now.microsecond // 1000) * 1000)

    # Transfer ownership if this installation or token was linked to another account.
    await users.update_many(
        {"_id": {"$ne": user_oid}},
        {
            "$pull": {
                "devices": {
                    "$or": [
                        {"device_id": device_id},
                        {"fcm_token": fcm_token},
                    ]
                }
            }
        },
    )

    user_doc = await users.find_one({"_id": user_oid}, {"devices": 1})
    created_at = now
    for existing in (user_doc or {}).get("devices") or []:
        if existing.get("device_id") == device_id and existing.get("created_at"):
            created_at = existing["created_at"]
            break

    device_entry = {
        "device_id": device_id,
        "fcm_token": fcm_token,
        "platform": platform,
        "is_active": True,
        "created_at": created_at,
        "updated_at": now,
    }

    await users.update_one(
        {"_id": user_oid},
        {
            "$pull": {
                "devices": {
                    "$or": [
                        {"device_id": device_id},
                        {"fcm_token": fcm_token},
                    ]
                }
            }
        },
    )
    await users.update_one(
        {"_id": user_oid},
        {"$push": {"devices": device_entry}},
    )
    return device_entry


async def deactivate_device(user_oid: ObjectId, device_id: str) -> bool:
    """Mark a single device inactive, strictly scoped to `user_oid`."""
    res = await users.update_one(
        {"_id": user_oid, "devices.device_id": device_id},
        {
            "$set": {
                "devices.$.is_active": False,
                "devices.$.updated_at": utcnow(),
            }
        },
    )
    return res.matched_count > 0


async def deactivate_tokens(user_oid: ObjectId, tokens: list[str]) -> int:
    """Deactivate all device entries on `user_oid` matching any token in `tokens`."""
    if not tokens:
        return 0
    res = await users.update_one(
        {"_id": user_oid, "devices.fcm_token": {"$in": tokens}},
        {
            "$set": {
                "devices.$[d].is_active": False,
                "devices.$[d].updated_at": utcnow(),
            }
        },
        array_filters=[{"d.fcm_token": {"$in": tokens}}],
    )
    return res.modified_count


async def get_active_device_tokens(user_oid: ObjectId) -> list[str]:
    """Return deduplicated, non-empty active FCM tokens for `user_oid`."""
    user_doc = await users.find_one({"_id": user_oid}, {"devices": 1})
    if not user_doc:
        return []
    seen: set[str] = set()
    tokens: list[str] = []
    for dev in user_doc.get("devices") or []:
        if not dev.get("is_active"):
            continue
        token = dev.get("fcm_token")
        if isinstance(token, str):
            token = token.strip()
            if token and token not in seen:
                seen.add(token)
                tokens.append(token)
    return tokens
