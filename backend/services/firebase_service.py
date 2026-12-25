"""Central Firebase Admin SDK initialisation and ID-token verification."""

import asyncio
import logging

import firebase_admin
from firebase_admin import auth as fb_auth
from firebase_admin import credentials
from fastapi import HTTPException, status

from config import settings

logger = logging.getLogger(__name__)

_app: firebase_admin.App | None = None


def init_firebase() -> firebase_admin.App:
    """Initialise the Admin SDK once (idempotent)."""
    global _app
    if _app is not None:
        return _app
    path = settings.credentials_path
    if path is None or not path.is_file():
        raise RuntimeError(
            "Firebase service account file not found. Set "
            "GOOGLE_APPLICATION_CREDENTIALS in backend/.env to its path."
        )
    _app = firebase_admin.initialize_app(credentials.Certificate(str(path)))
    return _app


def _verify_sync(id_token: str) -> dict:
    init_firebase()
    return fb_auth.verify_id_token(id_token, check_revoked=False)


async def verify_firebase_token(id_token: str) -> dict:
    """Verify a Firebase ID token; returns the decoded claims.

    Raises HTTPException(401) for any invalid/expired/malformed token.
    The token itself is never logged.
    """
    if not id_token or not isinstance(id_token, str):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        claims = await asyncio.to_thread(_verify_sync, id_token)
    except RuntimeError:
        raise
    except Exception as exc:  # ValueError, InvalidIdTokenError, ExpiredIdTokenError, ...
        logger.info("Firebase token rejected: %s", type(exc).__name__)
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, "Invalid or expired token"
        ) from exc
    if not claims.get("uid"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid or expired token")
    return claims
