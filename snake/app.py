"""The web server. Run it with: python -m snake.app"""

from __future__ import annotations

import asyncio
import logging
import os
import time
from contextlib import asynccontextmanager, suppress
from pathlib import Path
from typing import Annotated, Literal

import uvicorn
from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError

from snake.arena import SKINS, Arena, Client

WEB = Path(__file__).resolve().parents[1] / "web"
PEOPLE_PER_ARENA = 16
CLIENTS_PER_ARENA = 40
MAX_CLIENTS = 400
MESSAGES_PER_SECOND = 40


class PlayMessage(BaseModel):
    type: Literal["play"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=14)]
    skin: Annotated[int, Field(ge=0, lt=SKINS)]


class TurnMessage(BaseModel):
    type: Literal["turn"]
    direction: Annotated[int, Field(ge=0, le=3)]


MESSAGE = TypeAdapter(Annotated[PlayMessage | TurnMessage, Field(discriminator="type")])


class Arenas:
    def __init__(self) -> None:
        self.open: list[Arena] = []

    def pick(self) -> Arena:
        """The busiest arena that still has space, so people meet each other."""
        self.open = [arena for arena in self.open if arena.clients]
        free = [
            arena
            for arena in self.open
            if arena.people < PEOPLE_PER_ARENA and len(arena.clients) < CLIENTS_PER_ARENA
        ]
        if not free:
            free = [Arena()]
            self.open += free
        return max(free, key=lambda arena: arena.people)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.arenas = Arenas()
    yield


app = FastAPI(title="Snake Battle", lifespan=lifespan, docs_url=None, redoc_url=None)


@app.middleware("http")
async def headers(request: Request, call_next):
    response = await call_next(request)
    response.headers["Content-Security-Policy"] = (
        "default-src 'self'; style-src 'self' https://fonts.googleapis.com;"
        " font-src https://fonts.gstatic.com; base-uri 'none'; frame-ancestors 'none'"
    )
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.websocket("/ws")
async def connect(socket: WebSocket) -> None:
    # Browsers don't apply the same-origin rule to WebSockets, so check it here.
    origin = socket.headers.get("origin")
    if origin and origin.split("://", 1)[-1] != socket.headers.get("host"):
        await socket.close(1008)
        return
    arenas: Arenas = app.state.arenas
    await socket.accept()
    if sum(len(arena.clients) for arena in arenas.open) >= MAX_CLIENTS:
        await socket.close(4429)
        return
    client, arena = Client(), arenas.pick()
    arena.join(client)
    sending = asyncio.create_task(_send(socket, client))
    try:
        await _listen(socket, client, arena)
    except (WebSocketDisconnect, RuntimeError):
        pass  # they left
    finally:
        arena.leave(client)
        sending.cancel()


async def _send(socket: WebSocket, client: Client) -> None:
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        while (message := await client.waiting.get()) is not None:
            await socket.send_text(message)
        await socket.close(4408)  # too slow to keep up


async def _listen(socket: WebSocket, client: Client, arena: Arena) -> None:
    second, count = 0, 0
    while True:
        text = await socket.receive_text()
        now = int(time.monotonic())
        second, count = now, count + 1 if now == second else 1
        if len(text) > 200 or count > MESSAGES_PER_SECOND:
            await socket.close(1008)
            return
        try:
            message = MESSAGE.validate_json(text)
        except ValidationError:
            continue
        if message.type == "turn":
            if client.snake:
                client.snake.turn(message.direction)
        elif not arena.play(client, message.name, message.skin):
            client.send('{"type":"full"}')


@app.get("/healthz")
async def health() -> dict:
    return {"ok": True}


app.mount("/", StaticFiles(directory=WEB, html=True, check_dir=False))


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    uvicorn.run(
        app,
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8200")),
        ws_max_size=4_000,
        access_log=False,
    )


if __name__ == "__main__":
    main()
