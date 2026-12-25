from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: dict[str, set[WebSocket]] = {}
        self.connection_active_conversation: dict[WebSocket, str | None] = {}

    async def connect(
        self, user_id: str, websocket: WebSocket, accept: bool = True
    ) -> bool:
        if accept:
            await websocket.accept()
        conns = self.active_connections.setdefault(user_id, set())
        was_offline = len(conns) == 0
        conns.add(websocket)
        self.connection_active_conversation[websocket] = None
        return was_offline

    def disconnect(self, user_id: str, websocket: WebSocket) -> bool:
        self.connection_active_conversation.pop(websocket, None)
        conns = self.active_connections.get(user_id)
        if not conns:
            return False
        conns.discard(websocket)
        if not conns:
            self.active_connections.pop(user_id, None)
            return True
        return False

    def set_active_conversation(
        self, websocket: WebSocket, conversation_id: str | None
    ) -> None:
        if websocket in self.connection_active_conversation:
            self.connection_active_conversation[websocket] = conversation_id

    def is_user_online(self, user_id: str) -> bool:
        return bool(self.active_connections.get(user_id))

    def is_user_viewing_conversation(
        self, user_id: str, conversation_id: str
    ) -> bool:
        if not conversation_id:
            return False
        for ws in self.active_connections.get(user_id, ()):
            if self.connection_active_conversation.get(ws) == conversation_id:
                return True
        return False

    async def send_to_user(self, user_id: str, payload: dict) -> None:
        conns = list(self.active_connections.get(user_id, ()))
        for ws in conns:
            try:
                await ws.send_json(payload)
            except Exception:
                self.disconnect(user_id, ws)

    async def broadcast(self, payload: dict, exclude_user_id: str | None = None) -> None:
        for uid in list(self.active_connections.keys()):
            if exclude_user_id and uid == exclude_user_id:
                continue
            await self.send_to_user(uid, payload)


manager = ConnectionManager()
