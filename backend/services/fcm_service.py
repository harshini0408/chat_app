"""Firebase Cloud Messaging (FCM) delivery service.

Reuses the single Firebase Admin app initialized by `services.firebase_service`.
Uses `messaging.send` and `messaging.send_each_for_multicast` (firebase-admin >= 6/7).
Never logs raw FCM tokens or credentials.
"""

import asyncio
import logging
from dataclasses import dataclass, field

from firebase_admin import exceptions as fb_exceptions
from firebase_admin import messaging

from services.firebase_service import init_firebase

logger = logging.getLogger(__name__)

_MULTICAST_BATCH_SIZE = 500


@dataclass
class FCMResult:
    sent: int = 0
    failed: int = 0
    invalid_tokens: list[str] = field(default_factory=list)


def mask_token(token: str) -> str:
    if not isinstance(token, str) or len(token) <= 10:
        return "***"
    return f"{token[:4]}...{token[-4:]}"


def _stringify_data(data: dict | None) -> dict[str, str]:
    if not data:
        return {}
    return {str(k): str(v) for k, v in data.items() if v is not None}


def _is_permanent_token_error(exc: Exception | None) -> bool:
    if exc is None:
        return False
    if isinstance(exc, (messaging.UnregisteredError, messaging.SenderIdMismatchError)):
        return True
    if isinstance(exc, fb_exceptions.InvalidArgumentError):
        msg = str(exc).lower()
        if "token" in msg or "registration" in msg:
            return True
    return False


def _send_single_sync(
    token: str, title: str, body: str, data: dict[str, str]
) -> str:
    init_firebase()
    message = messaging.Message(
        token=token,
        notification=messaging.Notification(title=title, body=body),
        data=data,
        android=messaging.AndroidConfig(priority="high"),
    )
    return messaging.send(message)


def _send_batch_sync(
    tokens: list[str], title: str, body: str, data: dict[str, str]
) -> messaging.BatchResponse:
    init_firebase()
    multicast_message = messaging.MulticastMessage(
        tokens=tokens,
        notification=messaging.Notification(title=title, body=body),
        data=data,
        android=messaging.AndroidConfig(priority="high"),
    )
    return messaging.send_each_for_multicast(multicast_message)


async def send_to_token(
    token: str,
    title: str,
    body: str,
    data: dict[str, str] | None = None,
) -> FCMResult:
    result = FCMResult()
    if not token:
        return result
    payload_data = _stringify_data(data)
    try:
        message_id = await asyncio.to_thread(
            _send_single_sync, token, title, body, payload_data
        )
        result.sent = 1
        logger.info(
            "FCM sent to %s (message_id=%s)", mask_token(token), message_id
        )
    except Exception as exc:
        result.failed = 1
        if _is_permanent_token_error(exc):
            result.invalid_tokens.append(token)
            logger.info(
                "FCM token invalid (%s) for %s; marking inactive",
                type(exc).__name__,
                mask_token(token),
            )
        else:
            logger.warning(
                "FCM temporary/delivery failure (%s) for %s",
                type(exc).__name__,
                mask_token(token),
            )
    return result


async def send_to_tokens(
    tokens: list[str],
    title: str,
    body: str,
    data: dict[str, str] | None = None,
) -> FCMResult:
    clean_tokens = [t for t in tokens if isinstance(t, str) and t]
    if not clean_tokens:
        return FCMResult()
    if len(clean_tokens) == 1:
        return await send_to_token(clean_tokens[0], title, body, data)

    payload_data = _stringify_data(data)
    total = FCMResult()

    for start in range(0, len(clean_tokens), _MULTICAST_BATCH_SIZE):
        batch = clean_tokens[start : start + _MULTICAST_BATCH_SIZE]
        try:
            batch_response = await asyncio.to_thread(
                _send_batch_sync, batch, title, body, payload_data
            )
        except Exception as exc:
            total.failed += len(batch)
            logger.warning(
                "FCM batch failure (%s) for %d token(s)",
                type(exc).__name__,
                len(batch),
            )
            continue

        for token, send_resp in zip(batch, batch_response.responses):
            if send_resp.success:
                total.sent += 1
            else:
                total.failed += 1
                exc = send_resp.exception
                if _is_permanent_token_error(exc):
                    total.invalid_tokens.append(token)
                    logger.info(
                        "FCM multicast token invalid (%s) for %s; marking inactive",
                        type(exc).__name__,
                        mask_token(token),
                    )
                else:
                    logger.warning(
                        "FCM multicast failure (%s) for %s",
                        type(exc).__name__ if exc else "UnknownError",
                        mask_token(token),
                    )

    logger.info(
        "FCM multicast complete: sent=%d failed=%d invalid=%d",
        total.sent,
        total.failed,
        len(total.invalid_tokens),
    )
    return total
