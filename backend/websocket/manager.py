from fastapi import WebSocket


class ConnectionManager:
    def __init__(self) -> None:
        self.active_connections: dict[str, set[WebSocket]] = {}

    async def connect(self, user_id: str, websocket: WebSocket) -> bool:
        await websocket.accept()
        conns = self.active_connections.setdefault(user_id, set())
        was_offline = len(conns) == 0
        conns.add(websocket)
        return was_offline

    def disconnect(self, user_id: str, websocket: WebSocket) -> bool:
        conns = self.active_connections.get(user_id)
        if not conns:
            return False
        conns.discard(websocket)
        if not conns:
            self.active_connections.pop(user_id, None)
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
