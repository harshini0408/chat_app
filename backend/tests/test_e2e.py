import asyncio
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import httpx
from bson import ObjectId
from pymongo import MongoClient
from websockets.asyncio.client import connect as ws_connect

BACKEND_DIR = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND_DIR))

from config import settings  # noqa: E402

TEST_DB = "chat_application_test"
BASE_HTTP = "http://127.0.0.1:8765"
BASE_WS = "ws://127.0.0.1:8765/ws"


def tok(uid, email, name="", verified=False):
    return f"fake|{uid}|{email}|{name}|{1 if verified else 0}"


def hdr(token):
    return {"Authorization": f"Bearer {token}"}


async def recv(ws, timeout=5.0):
    return json.loads(await asyncio.wait_for(ws.recv(), timeout=timeout))


async def ws_flow(ta, tb, alice_id, bob_id, conv_id, db):
    # Unauthenticated: chat event as first frame -> closed, nothing processed
    async with ws_connect(BASE_WS, proxy=None) as bad:
        await bad.send(json.dumps({"type": "send_message", "conversation_id": conv_id, "message": "x"}))
        try:
            await asyncio.wait_for(bad.recv(), timeout=5)
        except Exception as exc:  # ConnectionClosed with 4001
            assert getattr(getattr(exc, "rcvd", None), "code", None) == 4001
    # Invalid token -> 4001
    async with ws_connect(BASE_WS, proxy=None) as bad:
        await bad.send(json.dumps({"type": "auth", "token": "garbage"}))
        try:
            await asyncio.wait_for(bad.recv(), timeout=5)
            raise AssertionError("expected close")
        except AssertionError:
            raise
        except Exception as exc:
            assert getattr(getattr(exc, "rcvd", None), "code", None) == 4001

    async with ws_connect(BASE_WS, proxy=None) as a:
        await a.send(json.dumps({"type": "auth", "token": ta}))
        assert (await recv(a))["type"] == "auth_ok"
        async with ws_connect(BASE_WS, proxy=None) as b:
            await b.send(json.dumps({"type": "auth", "token": tb}))
            assert (await recv(b))["type"] == "auth_ok"
            evt = await recv(a)
            assert evt["type"] == "online_status" and evt["user_id"] == bob_id and evt["is_online"]
            assert db.users.find_one({"_id": ObjectId(bob_id)})["is_online"] is True

            await a.send(json.dumps({"type": "send_message", "conversation_id": conv_id,
                                     "message": "Hello Bob!", "sender_id": bob_id}))
            ack = await recv(a)
            got = await recv(b)
            assert ack["type"] == "message_ack" and got["type"] == "new_message"
            assert got["sender_id"] == alice_id  # spoofed sender_id ignored
            assert got["message"] == "Hello Bob!"

            await b.send(json.dumps({"type": "send_message", "conversation_id": conv_id, "message": "Hi Alice!"}))
            await recv(b)
            assert (await recv(a))["sender_id"] == bob_id

            await b.send(json.dumps({"type": "mark_read", "conversation_id": conv_id}))
            assert (await recv(a))["type"] == "messages_read"
        off = await recv(a)
        assert off["type"] == "online_status" and off["is_online"] is False
        assert db.users.find_one({"_id": ObjectId(bob_id)})["is_online"] is False

    # Non-participant authenticated user cannot post into the conversation
    async with ws_connect(BASE_WS, proxy=None) as c:
        await c.send(json.dumps({"type": "auth", "token": tok("uid_c", "c@example.com", "Carol")}))
        assert (await recv(c))["type"] == "auth_ok"
        await c.send(json.dumps({"type": "send_message", "conversation_id": conv_id, "message": "intrude"}))
        assert (await recv(c))["type"] == "error"


def test_firebase_integration():
    client = MongoClient(settings.mongodb_uri)
    db = client[TEST_DB]
    client.drop_database(TEST_DB)
    env = {**os.environ, "DB_NAME": TEST_DB}
    proc = subprocess.Popen([sys.executable, str(BACKEND_DIR / "tests" / "run_test_server.py")],
                            cwd=BACKEND_DIR, env=env)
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

            # --- protected APIs reject missing / invalid tokens
            for method, path in [("get", "/api/auth/me"), ("get", "/api/users/search?q=a"),
                                 ("get", "/api/conversations"), ("post", "/api/auth/session")]:
                assert getattr(http, method)(path).status_code == 401
                assert getattr(http, method)(path, headers=hdr("bogus")).status_code == 401

            # --- profile creation, idempotency, unique index
            ta = tok("uid_a", "Alice@Example.com", "Alice")
            tb = tok("uid_b", "bob@example.com", "Bob")
            tc = tok("uid_c", "c@example.com", "Carol")
            r1 = http.post("/api/auth/session", headers=hdr(ta), json={"name": "Spoofed"})
            assert r1.status_code == 200 and r1.json()["created"] is True
            assert r1.json()["user"]["name"] == "Alice"  # token name wins
            assert r1.json()["user"]["email"] == "alice@example.com"
            r2 = http.post("/api/auth/session", headers=hdr(ta))
            assert r2.json()["created"] is False and r2.json()["user"]["id"] == r1.json()["user"]["id"]
            assert db.users.count_documents({"firebase_uid": "uid_a"}) == 1
            doc = db.users.find_one({"firebase_uid": "uid_a"})
            assert doc["devices"] == [] and "password_hash" not in doc
            assert "firebase_uid_unique" in db.users.index_information()
            alice_id = r1.json()["user"]["id"]
            bob_id = http.post("/api/auth/session", headers=hdr(tb)).json()["user"]["id"]
            http.post("/api/auth/session", headers=hdr(tc))
            assert http.get("/api/auth/me", headers=hdr(ta)).json()["id"] == alice_id

            # --- legacy account: never merged on unverified email
            legacy = db.users.insert_one({"name": "Old", "email": "old@example.com",
                                          "password_hash": "x", "is_online": False})
            r = http.post("/api/auth/session", headers=hdr(tok("uid_old", "old@example.com", "Old", False)))
            assert r.status_code == 409
            assert "firebase_uid" not in db.users.find_one({"_id": legacy.inserted_id})
            r = http.post("/api/auth/session", headers=hdr(tok("uid_old", "old@example.com", "Old", True)))
            assert r.status_code == 200 and r.json()["user"]["id"] == str(legacy.inserted_id)
            linked = db.users.find_one({"_id": legacy.inserted_id})
            assert linked["firebase_uid"] == "uid_old" and "password_hash" not in linked
            assert linked["devices"] == []

            # --- search / conversations
            s = http.get("/api/users/search?q=bob", headers=hdr(ta))
            assert [u["id"] for u in s.json()] == [bob_id]
            conv = http.post("/api/conversations", headers=hdr(ta), json={"other_user_id": bob_id})
            assert conv.status_code == 200
            conv_id = conv.json()["id"]
            assert http.post("/api/conversations", headers=hdr(tb), json={"other_user_id": alice_id}).json()["id"] == conv_id
            assert http.get(f"/api/conversations/{conv_id}", headers=hdr(tc)).status_code == 403
            assert http.get(f"/api/conversations/{conv_id}/messages", headers=hdr(tc)).status_code == 403

            asyncio.run(ws_flow(ta, tb, alice_id, bob_id, conv_id, db))

            # --- history persisted
            msgs = http.get(f"/api/conversations/{conv_id}/messages", headers=hdr(ta)).json()
            assert [m["message"] for m in msgs] == ["Hello Bob!", "Hi Alice!"]
            assert db.messages.count_documents({}) == 2
            assert db.users.find_one({"_id": ObjectId(bob_id)})["last_seen"] is not None
    finally:
        proc.terminate()
        try:
            proc.wait(timeout=5)
        except subprocess.TimeoutExpired:
            proc.kill()
        client.drop_database(TEST_DB)
        client.close()
