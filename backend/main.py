import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone

from bson import ObjectId
from fastapi import FastAPI, HTTPException, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from config import settings
from database import close_db, init_db, users
from routes.auth import router as auth_router
from routes.conversations import router as conversations_router
from routes.devices import router as devices_router
from routes.messages import router as messages_router
from routes.users import router as users_router
from services.auth_service import get_user_by_token
from services.firebase_service import init_firebase
from services.message_service import (
    create_and_persist_message,
    mark_conversation_read,
    verify_conversation_participant,
)
from services.notification_service import (
    drain_pending_notifications,
    schedule_new_message_notification,
)
from websocket.manager import manager


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_firebase()
    await init_db()
    yield
    await drain_pending_notifications()
    await close_db()


app = FastAPI(
    title="One-to-One Real-Time Chat API",
    version="1.0.0",
    lifespan=lifespan,
)


app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost",
        "https://localhost",
        "http://localhost:5173",
        "http://10.84.34.250:5173",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(auth_router)
app.include_router(users_router)
app.include_router(conversations_router)
app.include_router(messages_router)
app.include_router(devices_router)


@app.get("/api/health")
async def health():
    return {"status": "ok"}


async def _authenticate_websocket(websocket: WebSocket) -> dict | None:
    """Handshake: the first frame must be {"type":"auth","token":<Firebase ID token>}.

    The token is never put in the URL (so it can't leak into logs). No chat
    event is processed until this succeeds. Returns the MongoDB user or None.
    """
    try:
        data = await asyncio.wait_for(
            websocket.receive_json(), timeout=settings.ws_auth_timeout_seconds
        )
        if not isinstance(data, dict) or data.get("type") != "auth":
            return None
        token = data.get("token")
        if not isinstance(token, str):
            return None
        return await get_user_by_token(token)
    except (asyncio.TimeoutError, ValueError, WebSocketDisconnect, HTTPException):
        return None
    except RuntimeError:
        return None


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    await websocket.accept()
    user_doc = await _authenticate_websocket(websocket)
    if not user_doc:
        await websocket.close(code=4001)
        return

    user_oid = user_doc["_id"]
    user_id_str = str(user_oid)
    await websocket.send_json({"type": "auth_ok", "user_id": user_id_str})

    became_online = await manager.connect(user_id_str, websocket, accept=False)
    if became_online:
        await users.update_one({"_id": user_oid}, {"$set": {"is_online": True}})
        await manager.broadcast(
            {
                "type": "online_status",
                "user_id": user_id_str,
                "is_online": True,
                "last_seen": None,
            },
            exclude_user_id=user_id_str,
        )

    try:
        while True:
            try:
                data = await websocket.receive_json()
            except ValueError:
                await websocket.send_json(
                    {"type": "error", "detail": "Invalid JSON payload"}
                )
                continue

            if not isinstance(data, dict):
                await websocket.send_json(
                    {"type": "error", "detail": "Payload must be a JSON object"}
                )
                continue

            event_type = data.get("type")

            if event_type == "ping":
                await websocket.send_json({"type": "pong"})
                continue

            if event_type == "set_active_conversation":
                raw_conv_id = data.get("conversation_id")
                if raw_conv_id is None or raw_conv_id == "":
                    manager.set_active_conversation(websocket, None)
                    continue
                if not isinstance(raw_conv_id, str):
                    manager.set_active_conversation(websocket, None)
                    continue
                try:
                    await verify_conversation_participant(raw_conv_id, user_oid)
                    manager.set_active_conversation(websocket, raw_conv_id)
                except HTTPException:
                    manager.set_active_conversation(websocket, None)
                continue

            if event_type == "send_message":
                conv_id = str(data.get("conversation_id", ""))
                text = data.get("message", "")
                if not isinstance(text, str):
                    await websocket.send_json(
                        {"type": "error", "detail": "Message must be a string"}
                    )
                    continue
                try:
                    msg_doc = await create_and_persist_message(
                        conv_id, user_oid, text
                    )
                except ValueError as exc:
                    await websocket.send_json({"type": "error", "detail": str(exc)})
                    continue
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "detail": exc.detail})
                    continue

                base_payload = {
                    "message_id": str(msg_doc["_id"]),
                    "conversation_id": str(msg_doc["conversation_id"]),
                    "sender_id": str(msg_doc["sender_id"]),
                    "sender_name": user_doc["name"],
                    "receiver_id": str(msg_doc["receiver_id"]),
                    "message": msg_doc["message"],
                    "timestamp": msg_doc["timestamp"].isoformat(),
                    "is_read": msg_doc["is_read"],
                }

                await manager.send_to_user(
                    str(msg_doc["receiver_id"]),
                    {"type": "new_message", **base_payload},
                )
                ack_payload = {"type": "message_ack", **base_payload}
                if "client_temp_id" in data:
                    ack_payload["client_temp_id"] = data["client_temp_id"]
                await manager.send_to_user(user_id_str, ack_payload)
                schedule_new_message_notification(msg_doc, user_doc)
                continue

            if event_type == "mark_read":
                conv_id = str(data.get("conversation_id", ""))
                try:
                    modified_count, other_id = await mark_conversation_read(
                        conv_id, user_oid
                    )
                except HTTPException as exc:
                    await websocket.send_json({"type": "error", "detail": exc.detail})
                    continue

                if modified_count > 0:
                    await manager.send_to_user(
                        str(other_id),
                        {
                            "type": "messages_read",
                            "conversation_id": conv_id,
                            "reader_id": user_id_str,
                        },
                    )
                continue

            await websocket.send_json(
                {"type": "error", "detail": f"Unsupported event type: {event_type}"}
            )

    except WebSocketDisconnect:
        pass
    finally:
        went_offline = manager.disconnect(user_id_str, websocket)
        if went_offline:
            now = datetime.now(timezone.utc)
            await users.update_one(
                {"_id": user_oid},
                {"$set": {"is_online": False, "last_seen": now}},
            )
            await manager.broadcast(
                {
                    "type": "online_status",
                    "user_id": user_id_str,
                    "is_online": False,
                    "last_seen": now.isoformat(),
                },
                exclude_user_id=user_id_str,
            )
