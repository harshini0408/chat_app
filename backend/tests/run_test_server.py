"""Launches the real app with Firebase token verification replaced by a fake.

Test-only: lives in tests/, never imported by the production app.
Fake token format: "fake|<uid>|<email>|<name>|<verified 0/1>"
When TEST_FAKE_FCM=1, FCM delivery is replaced with an in-memory recorder.
"""
import os
import sys
from pathlib import Path

from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import main  # noqa: E402
import services.auth_service as auth_service  # noqa: E402
import services.fcm_service as fcm_service  # noqa: E402
import uvicorn  # noqa: E402


async def fake_verify(token: str) -> dict:
    parts = token.split("|") if isinstance(token, str) else []
    if len(parts) != 5 or parts[0] != "fake":
        raise HTTPException(401, "Invalid or expired token")
    return {
        "uid": parts[1],
        "email": parts[2],
        "name": parts[3] or None,
        "email_verified": parts[4] == "1",
    }


auth_service.verify_firebase_token = fake_verify
main.init_firebase = lambda: None

if os.environ.get("TEST_FAKE_FCM") == "1":
    _recorded_notifications: list[dict] = []

    async def fake_send_to_tokens(
        tokens: list[str],
        title: str,
        body: str,
        data: dict[str, str] | None = None,
    ) -> fcm_service.FCMResult:
        _recorded_notifications.append(
            {
                "tokens": list(tokens),
                "title": title,
                "body": body,
                "data": dict(data or {}),
            }
        )
        result = fcm_service.FCMResult()
        for token in tokens:
            if token.startswith("fail-fcm-"):
                raise RuntimeError("Simulated FCM outage")
            if token.startswith("unregistered-"):
                result.failed += 1
                result.invalid_tokens.append(token)
            else:
                result.sent += 1
        return result

    fcm_service.send_to_tokens = fake_send_to_tokens

    @main.app.get("/__test/notifications")
    async def get_recorded_notifications():
        return {"notifications": _recorded_notifications}

    @main.app.delete("/__test/notifications")
    async def clear_recorded_notifications():
        _recorded_notifications.clear()
        return {"cleared": True}

if __name__ == "__main__":
    uvicorn.run(main.app, host="127.0.0.1", port=8765, log_level="warning")
