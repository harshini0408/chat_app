import asyncio
import json
import subprocess
import sys
import time
from pathlib import Path

import httpx
from bson import ObjectId
from pymongo import MongoClient
from websockets.asyncio.client import connect as ws_connect

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

from config import settings

BASE_HTTP = "http://127.0.0.1:8765"
BASE_WS = "ws://127.0.0.1:8765"

TEST_EMAILS = [
    "alice.demo@example.com",
    "bob.demo@example.com",
    "charlie.demo@example.com",
]


def _cleanup_test_records() -> None:
    """Remove only records created by this E2E test in chat_application."""
    sync_client = MongoClient(settings.mongodb_uri)
    try:
        db = sync_client[settings.db_name]
        user_docs = list(db["users"].find({"email": {"$in": TEST_EMAILS}}, {"_id": 1}))
        user_ids = [u["_id"] for u in user_docs]
        if user_ids:
            conv_docs = list(
                db["conversations"].find(
                    {"participants": {"$in": user_ids}}, {"_id": 1}
                )
            )
            conv_ids = [c["_id"] for c in conv_docs]
            if conv_ids:
                db["messages"].delete_many({"conversation_id": {"$in": conv_ids}})
                db["conversations"].delete_many({"_id": {"$in": conv_ids}})
            db["users"].delete_many({"_id": {"$in": user_ids}})
    finally:
        sync_client.close()


def _assert_no_password_hash(obj) -> None:
    if isinstance(obj, dict):
        assert "password_hash" not in obj
        assert "password" not in obj
        for v in obj.values():
            _assert_no_password_hash(v)
    elif isinstance(obj, list):
        for item in obj:
            _assert_no_password_hash(item)


def _wait_for_server(timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    with httpx.Client(trust_env=False, timeout=1.0) as probe:
        while time.monotonic() < deadline:
            try:
                r = probe.get(f"{BASE_HTTP}/api/health")
                if r.status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.25)
    raise RuntimeError("Uvicorn test server did not become ready in time")


async def _recv_json(ws, timeout: float = 5.0) -> dict:
    raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
    return json.loads(raw)


async def _run_websocket_flow(
    token_a: str,
    token_b: str,
    alice_id: str,
    bob_id: str,
    conv_id: str,
) -> None:
    sync_client = MongoClient(settings.mongodb_uri)
    db = sync_client[settings.db_name]
    try:
        async with ws_connect(f"{BASE_WS}/ws/{token_a}") as ws_a:
            async with ws_connect(f"{BASE_WS}/ws/{token_b}") as ws_b:
                # Alice receives Bob's online_status event
                status_evt = await _recv_json(ws_a)
                assert status_evt["type"] == "online_status"
                assert status_evt["user_id"] == bob_id
                assert status_evt["is_online"] is True

                # Confirm both users are marked online in MongoDB
                assert db["users"].find_one({"_id": ObjectId(alice_id)})["is_online"] is True
                assert db["users"].find_one({"_id": ObjectId(bob_id)})["is_online"] is True

                # Alice sends Message 1
                await ws_a.send(
                    json.dumps(
                        {
                            "type": "send_message",
                            "conversation_id": conv_id,
                            "message": "Hello Bob!",
                        }
                    )
                )
                ack_1 = await _recv_json(ws_a)
                recv_1 = await _recv_json(ws_b)
                assert ack_1["type"] == "message_ack"
                assert recv_1["type"] == "new_message"
                assert ack_1["message_id"] == recv_1["message_id"]
                assert recv_1["sender_id"] == alice_id
                assert recv_1["receiver_id"] == bob_id
                assert recv_1["message"] == "Hello Bob!"

                # Bob replies with Message 2
                await ws_b.send(
                    json.dumps(
                        {
                            "type": "send_message",
                            "conversation_id": conv_id,
                            "message": "Hi Alice! Doing great.",
                        }
                    )
                )
                ack_2 = await _recv_json(ws_b)
                recv_2 = await _recv_json(ws_a)
                assert ack_2["type"] == "message_ack"
                assert recv_2["type"] == "new_message"
                assert recv_2["sender_id"] == bob_id
                assert recv_2["receiver_id"] == alice_id
                assert recv_2["message"] == "Hi Alice! Doing great."

                # Bob marks conversation read -> Alice gets messages_read
                await ws_b.send(
                    json.dumps({"type": "mark_read", "conversation_id": conv_id})
                )
                read_evt = await _recv_json(ws_a)
                assert read_evt["type"] == "messages_read"
                assert read_evt["conversation_id"] == conv_id
                assert read_evt["reader_id"] == bob_id

            # Bob disconnected -> Alice receives offline event & MongoDB updated
            offline_evt = await _recv_json(ws_a)
            assert offline_evt["type"] == "online_status"
            assert offline_evt["user_id"] == bob_id
            assert offline_evt["is_online"] is False

            bob_doc = db["users"].find_one({"_id": ObjectId(bob_id)})
            assert bob_doc["is_online"] is False
            assert bob_doc["last_seen"] is not None

            # Alice sends Message 3 while Bob is offline -> persisted in MongoDB
            await ws_a.send(
                json.dumps(
                    {
                        "type": "send_message",
                        "conversation_id": conv_id,
                        "message": "Catch you later!",
                    }
                )
            )
            ack_3 = await _recv_json(ws_a)
            assert ack_3["type"] == "message_ack"
            assert ack_3["message"] == "Catch you later!"
    finally:
        sync_client.close()


def test_full_one_to_one_chat_e2e():
    _cleanup_test_records()

    proc = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "main:app",
            "--host",
            "127.0.0.1",
            "--port",
            "8765",
        ],
        cwd=str(BACKEND_DIR),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    try:
        _wait_for_server()

        with httpx.Client(base_url=BASE_HTTP, timeout=10.0, trust_env=False) as client:
            # Health check
            r_health = client.get("/api/health")
            assert r_health.status_code == 200
            assert r_health.json() == {"status": "ok"}

            # STEP 1-2: User A (Alice) signup + validation checks
            r_mismatch = client.post(
                "/api/auth/signup",
                json={
                    "name": "Alice",
                    "email": "alice.demo@example.com",
                    "password": "password123",
                    "confirm_password": "password999",
                },
            )
            assert r_mismatch.status_code == 422

            r_signup_a = client.post(
                "/api/auth/signup",
                json={
                    "name": "Alice",
                    "email": "alice.demo@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
            )
            assert r_signup_a.status_code == 201
            alice_signup_data = r_signup_a.json()
            _assert_no_password_hash(alice_signup_data)
            alice_id = alice_signup_data["user"]["id"]

            # Duplicate email rejected
            r_dup = client.post(
                "/api/auth/signup",
                json={
                    "name": "Alice Duplicate",
                    "email": "alice.demo@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
            )
            assert r_dup.status_code == 409

            # STEP 3: Alice login + invalid password check + /api/auth/me
            r_bad_login = client.post(
                "/api/auth/login",
                json={"email": "alice.demo@example.com", "password": "wrongpassword"},
            )
            assert r_bad_login.status_code == 401

            r_login_a = client.post(
                "/api/auth/login",
                json={"email": "alice.demo@example.com", "password": "password123"},
            )
            assert r_login_a.status_code == 200
            login_a = r_login_a.json()
            _assert_no_password_hash(login_a)
            token_a = login_a["access_token"]
            headers_a = {"Authorization": f"Bearer {token_a}"}

            r_me_a = client.get("/api/auth/me", headers=headers_a)
            assert r_me_a.status_code == 200
            assert r_me_a.json()["email"] == "alice.demo@example.com"
            _assert_no_password_hash(r_me_a.json())

            # STEP 4: User B (Bob) & User C (Charlie) signup and login
            r_signup_b = client.post(
                "/api/auth/signup",
                json={
                    "name": "Bob",
                    "email": "bob.demo@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
            )
            assert r_signup_b.status_code == 201
            bob_id = r_signup_b.json()["user"]["id"]

            r_login_b = client.post(
                "/api/auth/login",
                json={"email": "bob.demo@example.com", "password": "password123"},
            )
            assert r_login_b.status_code == 200
            token_b = r_login_b.json()["access_token"]
            headers_b = {"Authorization": f"Bearer {token_b}"}

            r_signup_c = client.post(
                "/api/auth/signup",
                json={
                    "name": "Charlie",
                    "email": "charlie.demo@example.com",
                    "password": "password123",
                    "confirm_password": "password123",
                },
            )
            assert r_signup_c.status_code == 201
            r_login_c = client.post(
                "/api/auth/login",
                json={"email": "charlie.demo@example.com", "password": "password123"},
            )
            assert r_login_c.status_code == 200
            headers_c = {"Authorization": f"Bearer {r_login_c.json()['access_token']}"}

            # STEP 5-6: Alice searches for Bob; self is excluded
            r_search = client.get("/api/users/search?q=bob", headers=headers_a)
            assert r_search.status_code == 200
            search_results = r_search.json()
            _assert_no_password_hash(search_results)
            assert any(u["id"] == bob_id for u in search_results)

            r_search_self = client.get("/api/users/search?q=alice", headers=headers_a)
            assert r_search_self.status_code == 200
            assert all(u["id"] != alice_id for u in r_search_self.json())

            # STEP 7-8: Create conversation & verify deduplication
            r_conv_1 = client.post(
                "/api/conversations",
                json={"other_user_id": bob_id},
                headers=headers_a,
            )
            assert r_conv_1.status_code == 200
            conv_id = r_conv_1.json()["id"]

            r_conv_2 = client.post(
                "/api/conversations",
                json={"other_user_id": alice_id},
                headers=headers_b,
            )
            assert r_conv_2.status_code == 200
            assert r_conv_2.json()["id"] == conv_id

            # Unauthorized 3rd user cannot read conversation or messages
            assert (
                client.get(
                    f"/api/conversations/{conv_id}", headers=headers_c
                ).status_code
                == 403
            )
            assert (
                client.get(
                    f"/api/conversations/{conv_id}/messages", headers=headers_c
                ).status_code
                == 403
            )

            # STEP 9-13: WebSocket real-time messaging + online status + read receipts
            asyncio.run(
                _run_websocket_flow(token_a, token_b, alice_id, bob_id, conv_id)
            )

            # STEP 14-16: Fresh login retrieves conversation & all 3 messages in order
            r_login_a2 = client.post(
                "/api/auth/login",
                json={"email": "alice.demo@example.com", "password": "password123"},
            )
            assert r_login_a2.status_code == 200
            fresh_headers_a = {
                "Authorization": f"Bearer {r_login_a2.json()['access_token']}"
            }

            r_convs_a = client.get("/api/conversations", headers=fresh_headers_a)
            assert r_convs_a.status_code == 200
            convs_a = r_convs_a.json()
            assert len(convs_a) == 1
            assert convs_a[0]["id"] == conv_id
            assert convs_a[0]["last_message"]["text"] == "Catch you later!"

            r_msgs_b = client.get(
                f"/api/conversations/{conv_id}/messages", headers=headers_b
            )
            assert r_msgs_b.status_code == 200
            msgs = r_msgs_b.json()
            assert [m["message"] for m in msgs] == [
                "Hello Bob!",
                "Hi Alice! Doing great.",
                "Catch you later!",
            ]
            assert msgs[0]["is_read"] is True
            assert msgs[2]["is_read"] is False

        # Verify MongoDB structure directly
        sync_client = MongoClient(settings.mongodb_uri)
        try:
            db = sync_client[settings.db_name]
            persisted_msgs = list(
                db["messages"]
                .find({"conversation_id": ObjectId(conv_id)})
                .sort("timestamp", 1)
            )
            assert len(persisted_msgs) == 3
            persisted_conv = db["conversations"].find_one({"_id": ObjectId(conv_id)})
            assert persisted_conv["last_message"]["text"] == "Catch you later!"
        finally:
            sync_client.close()
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
