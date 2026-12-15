
import asyncio
from collections import defaultdict
from fastapi import WebSocket


class WebsiteBuilderConnectionManager:
    def __init__(self):
        self.active_connections = defaultdict(set)
        self.event_loop = None

    async def connect(self, websocket: WebSocket, session_id: int):
        self.event_loop = asyncio.get_running_loop()
        self.active_connections[session_id].add(websocket)

    def disconnect(self, websocket: WebSocket, session_id: int):
        connections = self.active_connections.get(session_id)

        if connections:
            connections.discard(websocket)

            if not connections:
                self.active_connections.pop(session_id, None)

    async def broadcast(self, session_id: int, message: dict):
        connections = list(
            self.active_connections.get(session_id, set())
        )

        disconnected = []

        for connection in connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)

        for connection in disconnected:
            self.disconnect(connection, session_id)

    def publish_from_sync(self, session_id: int, message: dict):
        """
        Publish from synchronous LangGraph/API code
        to the asynchronous WebSocket connections.
        """

        if not self.event_loop:
            return

        if self.event_loop.is_closed():
            return

        try:
            future = asyncio.run_coroutine_threadsafe(
                self.broadcast(session_id, message),
                self.event_loop,
            )

            future.result(timeout=5)

        except Exception:
            # WebSocket delivery must not break generation.
            pass


website_builder_manager = WebsiteBuilderConnectionManager()
