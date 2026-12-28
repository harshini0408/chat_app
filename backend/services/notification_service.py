
"""Background push-notification orchestration for new chat messages."""

import asyncio
import logging
from collections import deque

from services import fcm_service
from services.device_service import deactivate_tokens, get_active_device_tokens
from websocket.manager import manager

logger = logging.getLogger(__name__)

_MAX_RECENT_MESSAGES = 2000
_recent_message_queue: deque[str] = deque(maxlen=_MAX_RECENT_MESSAGES)
_recent_message_set: set[str] = set()
_background_tasks: set[asyncio.Task] = set()


def _mark_message_notified(message_id: str) -> bool:
    """Return True if newly marked, False if already processed recently."""
    if message_id in _recent_message_set:
        return False

    if len(_recent_message_queue) == _MAX_RECENT_MESSAGES:
        evicted = _recent_message_queue.popleft()
        _recent_message_set.discard(evicted)

    _recent_message_queue.append(message_id)
    _recent_message_set.add(message_id)

    return True


async def notify_new_message(msg_doc: dict, sender_doc: dict) -> None:
    """Send an FCM notification to the recipient if they are not viewing this chat."""

    try:
        sender_id = str(msg_doc["sender_id"])
        receiver_oid = msg_doc["receiver_id"]
        receiver_id = str(receiver_oid)
        conversation_id = str(msg_doc["conversation_id"])
        message_id = str(msg_doc["_id"])

        if sender_id == receiver_id:
            return

        if not _mark_message_notified(message_id):
            logger.debug(
                "Skipping duplicate notification for message %s",
                message_id,
            )
            return

        if manager.is_user_viewing_conversation(
            receiver_id, conversation_id
        ):
            logger.debug(
                "Suppressing FCM for message %s; recipient actively viewing conversation %s",
                message_id,
                conversation_id,
            )
            return

        tokens = await get_active_device_tokens(receiver_oid)

        if not tokens:
            return

        sender_name = (
            (sender_doc.get("name") or "").strip() or "Someone"
        )

        # Use the actual message as the notification preview.
        message_text = msg_doc.get("message", "")

        if isinstance(message_text, str):
            message_text = message_text.strip()
        else:
            message_text = ""

        if not message_text:
            message_text = "You have received a new message"

        # Keep notification previews short.
        if len(message_text) > 160:
            message_text = message_text[:157] + "..."

        title = sender_name
        body = message_text

        data = {
            "type": "new_message",
            "conversation_id": conversation_id,
            "sender_id": sender_id,
            "message_id": message_id,
        }

        result = await fcm_service.send_to_tokens(
            tokens,
            title=title,
            body=body,
            data=data,
        )

        if result.invalid_tokens:
            await deactivate_tokens(
                receiver_oid,
                result.invalid_tokens,
            )

    except Exception:
        logger.exception(
            "Unexpected error in notify_new_message"
        )


def schedule_new_message_notification(
    msg_doc: dict,
    sender_doc: dict,
) -> asyncio.Task:
    """Fire-and-forget notification task that never blocks the WebSocket loop."""

    task = asyncio.create_task(
        notify_new_message(msg_doc, sender_doc)
    )

    _background_tasks.add(task)
    task.add_done_callback(_background_tasks.discard)

    return task


async def drain_pending_notifications() -> None:
    """Await in-flight notification tasks during graceful server shutdown."""

    if not _background_tasks:
        return

    await asyncio.gather(
        *list(_background_tasks),
        return_exceptions=True,
    )
