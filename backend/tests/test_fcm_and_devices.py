import asyncio
import json
import logging
import os
import subprocess
import sys
import time
from pathlib import Path
from types import SimpleNamespace

import httpx
import pytest
from bson import ObjectId
from firebase_admin import exceptions as fb_exceptions
from firebase_admin import messaging
from pymongo import MongoClient
from websockets.asyncio.client import connect as ws_connect

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from config import settings  # noqa: E402
from services import fcm_service  # noqa: E402

TEST_DB = "chat_application_fcm_test"
BASE_HTTP = "http://127.0.0.1:8765"
BASE_WS = "ws://127.0.0.1:8765/ws"


def tok(uid, email, name="", verified=False):
    return f"fake|{uid}|{email}|{name}|{1 if verified else 0}"


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


async def recv(ws, timeout=5.0):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))


def _wait_for_notifications(http: httpx.Client, expected_min: int, timeout: float = 5.0) -> list[dict]:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        items = http.get("/__test/notifications").json()["notifications"]
        if len(items) >= expected_min:
            return items
        time.sleep(0.1)
    return http.get("/__test/notifications").json()["notifications"]


# ---------------------------------------------------------------------------
# Unit tests for fcm_service
# ---------------------------------------------------------------------------

def test_fcm_helpers_mask_and_stringify():
    secret = "fcm_secret_token_abcdefghijklmnopqrstuvwxyz_12345"
    masked = fcm_service.mask_token(secret)
    assert masked == "fcm_...2345"
    assert secret not in masked
    assert fcm_service.mask_token("short") == "***"

    data = fcm_service._stringify_data({"a": 123, "b": True, "c": None, "d": "ok"})
    assert data == {"a": "123", "b": "True", "d": "ok"}
    assert all(isinstance(k, str) and isinstance(v, str) for k, v in data.items())


def test_send_to_token_success_and_error_classification(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    secret_token = "super_secret_registration_token_999999"

    monkeypatch.setattr(fcm_service, "init_firebase", lambda: None)

    # 1. Success
    monkeypatch.setattr(messaging, "send", lambda msg: "projects/demo/messages/1")
    res = asyncio.run(fcm_service.send_to_token(secret_token, "Title", "Body", {"k": 1}))
    assert res.sent == 1 and res.failed == 0 and res.invalid_tokens == []

    # 2. UnregisteredError -> permanent invalid token
    def raise_unregistered(msg):
        raise messaging.UnregisteredError("Token not registered")

    monkeypatch.setattr(messaging, "send", raise_unregistered)
    res = asyncio.run(fcm_service.send_to_token(secret_token, "Title", "Body"))
    assert res.sent == 0 and res.failed == 1 and res.invalid_tokens == [secret_token]

    # 3. InvalidArgumentError mentioning registration token -> permanent invalid token
    def raise_invalid_arg(msg):
        raise fb_exceptions.InvalidArgumentError("The registration token is not valid")

    monkeypatch.setattr(messaging, "send", raise_invalid_arg)
    res = asyncio.run(fcm_service.send_to_token(secret_token, "Title", "Body"))
    assert res.sent == 0 and res.failed == 1 and res.invalid_tokens == [secret_token]

    # 4. Temporary UnavailableError -> NOT marked invalid
    def raise_unavailable(msg):
        raise fb_exceptions.UnavailableError("FCM temporarily unavailable")

    monkeypatch.setattr(messaging, "send", raise_unavailable)
    res = asyncio.run(fcm_service.send_to_token(secret_token, "Title", "Body"))
    assert res.sent == 0 and res.failed == 1 and res.invalid_tokens == []

    # Verify raw token was never logged
    assert secret_token not in caplog.text


def test_send_to_tokens_mixed_multicast(monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    t_ok = "valid_token_aaaaaaaaaaaaaa"
    t_unreg = "unregistered_token_bbbbbbbb"
    t_temp = "temporary_fail_token_cccccc"

    monkeypatch.setattr(fcm_service, "init_firebase", lambda: None)

    def fake_multicast(multicast_msg):
        assert all(isinstance(v, str) for v in multicast_msg.data.values())
        return SimpleNamespace(
            responses=[
                SimpleNamespace(success=True, message_id="m1", exception=None),
                SimpleNamespace(
                    success=False,
                    message_id=None,
                    exception=messaging.UnregisteredError("not registered"),
                ),
                SimpleNamespace(
                    success=False,
                    message_id=None,
                    exception=fb_exceptions.UnavailableError("retry later"),
                ),
            ]
        )

    monkeypatch.setattr(messaging, "send_each_for_multicast", fake_multicast)
    res = asyncio.run(
        fcm_service.send_to_tokens(
            [t_ok, t_unreg, t_temp],
            title="New message from Alice",
            body="You have received a new message",
            data={"type": "new_message", "conversation_id": 42},
        )
    )
    assert res.sent == 1
    assert res.failed == 2
    assert res.invalid_tokens == [t_unreg]
    for raw in (t_ok, t_unreg, t_temp):
        assert raw not in caplog.text


# ---------------------------------------------------------------------------
# End-to-end integration tests (real FastAPI + MongoDB + WebSockets)
# ---------------------------------------------------------------------------

def test_devices_and_fcm_e2e():
    client = MongoClient(settings.mongodb_uri)
    db = client[TEST_DB]
    client.drop_database(TEST_DB)
    env = {**os.environ, "DB_NAME": TEST_DB, "TEST_FAKE_FCM": "1"}
    proc = subprocess.Popen(
        [sys.executable, str(BACKEND_DIR / "tests" / "run_test_server.py")],
        cwd=BACKEND_DIR,
        env=env,
    )
    try:
        with httpx.Client(base_url=BASE_HTTP, trust_env=False, timeout=5) as http:
            deadline = time.monotonic() + 20
            while time.monotonic() < deadline:
                try:
                    if http.get("/api/health").status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.3)
            else:
                raise RuntimeError("server not ready")

            # --- Auth required on device endpoints
            assert http.post("/api/devices/register", json={"device_id": "d1", "fcm_token": "t1"}).status_code == 401
            assert http.post("/api/devices/register", headers=hdr("bad"), json={"device_id": "d1", "fcm_token": "t1"}).status_code == 401
            assert http.request("DELETE", "/api/devices/current", json={"device_id": "d1"}).status_code == 401
            assert http.request("DELETE", "/api/devices/current", headers=hdr("bad"), json={"device_id": "d1"}).status_code == 401

            ta = tok("uid_a", "alice@example.com", "Alice")
            tb = tok("uid_b", "bob@example.com", "Bob")
            tc = tok("uid_c", "carol@example.com", "Carol")
            alice_id = http.post("/api/auth/session", headers=hdr(ta)).json()["user"]["id"]
            bob_id = http.post("/api/auth/session", headers=hdr(tb)).json()["user"]["id"]
            http.post("/api/auth/session", headers=hdr(tc))

            # --- Register multi-device for Bob, embedded inside `users` (no `device_tokens` collection)
            r1 = http.post(
                "/api/devices/register",
                headers=hdr(tb),
                json={"device_id": "bob-phone", "fcm_token": "bob-token-1", "platform": "Android"},
            )
            assert r1.status_code == 200
            r1_body = r1.json()
            assert r1_body["device_id"] == "bob-phone"
            assert r1_body["platform"] == "android"
            assert r1_body["is_active"] is True
            assert "fcm_token" not in r1_body
            created_at_1 = r1_body["created_at"]

            r2 = http.post(
                "/api/devices/register",
                headers=hdr(tb),
                json={"device_id": "bob-tablet", "fcm_token": "bob-token-2", "platform": "android"},
            )
            assert r2.status_code == 200
            assert "device_tokens" not in db.list_collection_names()

            bob_doc = db.users.find_one({"_id": ObjectId(bob_id)})
            assert len(bob_doc["devices"]) == 2
            assert {"devices_device_id_idx", "devices_fcm_token_idx"}.issubset(
                db.users.index_information().keys()
            )

            # --- Re-registration updates token in place without duplicates, preserving created_at
            time.sleep(0.05)
            r1_refresh = http.post(
                "/api/devices/register",
                headers=hdr(tb),
                json={"device_id": "bob-phone", "fcm_token": "bob-token-1-refreshed", "platform": "android"},
            )
            assert r1_refresh.status_code == 200
            assert r1_refresh.json()["created_at"] == created_at_1
            bob_doc = db.users.find_one({"_id": ObjectId(bob_id)})
            assert len(bob_doc["devices"]) == 2
            phone = next(d for d in bob_doc["devices"] if d["device_id"] == "bob-phone")
            assert phone["fcm_token"] == "bob-token-1-refreshed"

            # --- Ownership transfer on account switch
            assert http.post(
                "/api/devices/register",
                headers=hdr(ta),
                json={"device_id": "shared-device", "fcm_token": "shared-token", "platform": "android"},
            ).status_code == 200
            assert len(db.users.find_one({"_id": ObjectId(alice_id)})["devices"]) == 1
            assert http.post(
                "/api/devices/register",
                headers=hdr(tb),
                json={"device_id": "shared-device", "fcm_token": "shared-token", "platform": "android"},
            ).status_code == 200
            assert len(db.users.find_one({"_id": ObjectId(alice_id)})["devices"]) == 0
            assert len(db.users.find_one({"_id": ObjectId(bob_id)})["devices"]) == 3

            # --- Alice cannot deactivate Bob's device (even with spoofed user_id)
            r_spoof = http.request(
                "DELETE",
                "/api/devices/current",
                headers=hdr(ta),
                json={"device_id": "bob-phone", "user_id": bob_id},
            )
            assert r_spoof.status_code == 200 and r_spoof.json()["deactivated"] is False
            bob_doc = db.users.find_one({"_id": ObjectId(bob_id)})
            assert next(d for d in bob_doc["devices"] if d["device_id"] == "bob-phone")["is_active"] is True

            # --- Deactivate via query param & via JSON body
            r_del_q = http.delete("/api/devices/current?device_id=shared-device", headers=hdr(tb))
            assert r_del_q.status_code == 200 and r_del_q.json()["deactivated"] is True
            # Missing device_id -> 400
            assert http.delete("/api/devices/current", headers=hdr(tb)).status_code == 400

            # Register one device for Alice (sender — must never be notified)
            assert http.post(
                "/api/devices/register",
                headers=hdr(ta),
                json={"device_id": "alice-phone", "fcm_token": "alice-token", "platform": "android"},
            ).status_code == 200

            conv_ab = http.post("/api/conversations", headers=hdr(ta), json={"other_user_id": bob_id}).json()["id"]
            conv_bc = http.post("/api/conversations", headers=hdr(tb), json={"other_user_id": http.get("/api/auth/me", headers=hdr(tc)).json()["id"]}).json()["id"]

            # --- Scenario A: Bob offline -> FCM sent to all active devices (not inactive, not sender)
            async def run_scenarios():
                http.delete("/__test/notifications")
                async with ws_connect(BASE_WS, proxy=None) as ws_a:
                    await ws_a.send(json.dumps({"type": "auth", "token": ta}))
                    assert (await recv(ws_a))["type"] == "auth_ok"

                    # Invalid message / non-participant -> ZERO notifications
                    await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "   "}))
                    assert (await recv(ws_a))["type"] == "error"
                    await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_bc, "message": "intrude"}))
                    assert (await recv(ws_a))["type"] == "error"
                    await asyncio.sleep(0.2)
                    assert http.get("/__test/notifications").json()["notifications"] == []

                    # Valid message while Bob is offline
                    await ws_a.send(json.dumps({
                        "type": "send_message",
                        "conversation_id": conv_ab,
                        "message": "Top secret offline text",
                    }))
                    ack1 = await recv(ws_a)
                    assert ack1["type"] == "message_ack"
                    notifs = _wait_for_notifications(http, 1)
                    assert len(notifs) == 1
                    n1 = notifs[0]
                    assert set(n1["tokens"]) == {"bob-token-1-refreshed", "bob-token-2"}
                    assert "alice-token" not in n1["tokens"]
                    assert "shared-token" not in n1["tokens"]
                    assert n1["title"] == "New message from Alice"
                    assert "Top secret" not in n1["body"]
                    assert n1["data"] == {
                        "type": "new_message",
                        "conversation_id": conv_ab,
                        "sender_id": alice_id,
                        "message_id": ack1["message_id"],
                    }
                    assert all(isinstance(v, str) for v in n1["data"].values())

                    # --- Scenario C: Bob online & actively viewing conv_ab -> FCM suppressed
                    http.delete("/__test/notifications")
                    async with ws_connect(BASE_WS, proxy=None) as ws_b:
                        await ws_b.send(json.dumps({"type": "auth", "token": tb}))
                        assert (await recv(ws_b))["type"] == "auth_ok"
                        _ = await recv(ws_a)  # online_status
                        await ws_b.send(json.dumps({"type": "set_active_conversation", "conversation_id": conv_ab}))
                        await asyncio.sleep(0.15)

                        await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "Suppressed"}))
                        assert (await recv(ws_a))["type"] == "message_ack"
                        assert (await recv(ws_b))["message"] == "Suppressed"
                        await asyncio.sleep(0.3)
                        assert http.get("/__test/notifications").json()["notifications"] == []

                        # --- Scenario B: Bob online but viewing DIFFERENT conversation -> WS + FCM sent
                        await ws_b.send(json.dumps({"type": "set_active_conversation", "conversation_id": conv_bc}))
                        await asyncio.sleep(0.15)
                        await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "Other chat"}))
                        assert (await recv(ws_a))["type"] == "message_ack"
                        assert (await recv(ws_b))["message"] == "Other chat"
                        notifs = _wait_for_notifications(http, 1)
                        assert len(notifs) == 1
                        assert set(notifs[0]["tokens"]) == {"bob-token-1-refreshed", "bob-token-2"}

                    _ = await recv(ws_a)  # Bob offline status

                    # --- Unregistered token auto-deactivated on send
                    http.post(
                        "/api/devices/register",
                        headers=hdr(tb),
                        json={"device_id": "bob-stale", "fcm_token": "unregistered-bob-tok", "platform": "android"},
                    )
                    http.delete("/__test/notifications")
                    await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "Cleanup stale"}))
                    assert (await recv(ws_a))["type"] == "message_ack"
                    notifs = _wait_for_notifications(http, 1)
                    assert "unregistered-bob-tok" in notifs[0]["tokens"]
                    deadline = time.monotonic() + 3.0
                    stale_active = True
                    while time.monotonic() < deadline:
                        doc = db.users.find_one({"_id": ObjectId(bob_id)})
                        stale = next(d for d in doc["devices"] if d["device_id"] == "bob-stale")
                        if not stale["is_active"]:
                            stale_active = False
                            break
                        time.sleep(0.1)
                    assert stale_active is False

                    # Next message skips the auto-deactivated token
                    http.delete("/__test/notifications")
                    await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "After cleanup"}))
                    assert (await recv(ws_a))["type"] == "message_ack"
                    notifs = _wait_for_notifications(http, 1)
                    assert "unregistered-bob-tok" not in notifs[0]["tokens"]

                    # --- FCM exception does NOT prevent message persistence or WS ack
                    http.post(
                        "/api/devices/register",
                        headers=hdr(tb),
                        json={"device_id": "bob-fail", "fcm_token": "fail-fcm-tok", "platform": "android"},
                    )
                    await ws_a.send(json.dumps({"type": "send_message", "conversation_id": conv_ab, "message": "Survives FCM crash"}))
                    ack_survive = await recv(ws_a)
                    assert ack_survive["type"] == "message_ack"
                    assert db.messages.find_one({"_id": ObjectId(ack_survive["message_id"])})["message"] == "Survives FCM crash"

            asyncio.run(run_scenarios())
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        client.drop_database(TEST_DB)
        client.close()
