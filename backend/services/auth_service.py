from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.errors import DuplicateKeyError

from database import users
from models.user import new_user_doc
from services.firebase_service import verify_firebase_token

bearer_scheme = HTTPBearer(auto_error=False)


async def get_user_by_token(id_token: str) -> dict:
    """Verify a Firebase ID token and return the matching MongoDB user.

    Used by the REST dependency and the WebSocket handshake.
    """
    claims = await verify_firebase_token(id_token)
    user = await users.find_one({"firebase_uid": claims["uid"]})
    if not user:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User profile not found. Complete sign-in via /api/auth/session.",
        )
    return user


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return await get_user_by_token(credentials.credentials)


async def get_verified_claims(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
) -> dict:
    """Dependency for endpoints that run before a MongoDB profile exists."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Not authenticated",
        )
    return await verify_firebase_token(credentials.credentials)


def _display_name(claims: dict, name_hint: str | None, email: str) -> str:
    for candidate in (claims.get("name"), name_hint):
        if isinstance(candidate, str) and candidate.strip():
            return candidate.strip()[:100]
    return email.split("@")[0]


async def get_or_create_profile(claims: dict, name_hint: str | None) -> tuple[dict, bool]:
    """Idempotently map a verified Firebase identity to a MongoDB user.

    Returns (user_doc, created).

    Legacy accounts (created before Firebase, no firebase_uid) are linked ONLY
    when Firebase reports the email as verified (e.g. Google sign-in). An
    unverified email/password Firebase account must not take over an existing
    profile, so it gets a 409 instead.
    """
    uid = claims["uid"]
    existing = await users.find_one({"firebase_uid": uid})
    if existing:
        return existing, False

    email = (claims.get("email") or "").strip().lower()
    if not email:
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Your Firebase account has no email address.",
        )

    legacy = await users.find_one({"email": email})
    if legacy:
        if legacy.get("firebase_uid"):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "This email is already linked to a different account.",
            )
        if not claims.get("email_verified"):
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "An existing chat account uses this email. Verify the email "
                "(or sign in with Google) to link it.",
            )
        linked = await users.find_one_and_update(
            {"_id": legacy["_id"], "firebase_uid": {"$exists": False}},
            {"$set": {"firebase_uid": uid}, "$unset": {"password_hash": ""}},
            return_document=True,
        )
        if linked:
            if "devices" not in linked:
                await users.update_one(
                    {"_id": linked["_id"], "devices": {"$exists": False}},
                    {"$set": {"devices": []}},
                )
                linked["devices"] = []
            return linked, False
        raise HTTPException(status.HTTP_409_CONFLICT, "Account link conflict. Retry.")

    doc = new_user_doc(uid, _display_name(claims, name_hint, email), email)
    try:
        res = await users.insert_one(doc)
    except DuplicateKeyError:
        # Concurrent request created it first (unique firebase_uid / email).
        existing = await users.find_one({"firebase_uid": uid})
        if existing:
            return existing, False
        raise HTTPException(status.HTTP_409_CONFLICT, "Email is already registered")
    doc["_id"] = res.inserted_id
    return doc, True
