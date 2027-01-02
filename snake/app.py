"""The web server. Run it with: python -m snake.app"""

from __future__ import annotations

import asyncio
import hmac
import logging
import os
import time
from collections import Counter, deque
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from pathlib import Path
from typing import Annotated, Literal

import asyncpg
import uvicorn
from fastapi import (
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from pydantic import BaseModel, Field, StringConstraints, TypeAdapter, ValidationError

from snake.arena import SKINS, Arena, Client, Ending, pack
from snake.metrics import ARENAS, CONNECTIONS, RUNS, UNSAVED
from snake.store import Player, Run, Side, Store, open_store

logger = logging.getLogger(__name__)

WEB = Path(__file__).resolve().parents[1] / "web"
PLACES = 20  # in one arena, for everyone who has the page open
MAX_CLIENTS = 400
MESSAGES_PER_SECOND = 40
# Another website whose visitors may play here, such as https://someone.github.io
PUBLIC_PAGE = os.environ.get("PUBLIC_PAGE")
# Connections at once, and new players a minute, from one address. A whole school can share one.
PER_ADDRESS = int(os.environ.get("PER_ADDRESS", "60"))
SAVING_AT_ONCE = 2_000  # more unsaved runs than this and new ones are let go
RETRY_AFTER = (1, 2, 4, 8, 16, 32)  # seconds, if the database doesn't answer
STORE_ERRORS = (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError)


class PlayMessage(BaseModel):
    type: Literal["play"]
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=14)]
    skin: Annotated[int, Field(ge=0, lt=SKINS)]
    token: Annotated[str, Field(max_length=64)] | None = None


class TurnMessage(BaseModel):
    type: Literal["turn"]
    direction: Annotated[int, Field(ge=0, le=3)]
    at: int | None = None  # the step it's meant for, or the next one


class PingMessage(BaseModel):
    type: Literal["ping"]


MESSAGE = TypeAdapter(
    Annotated[PlayMessage | TurnMessage | PingMessage, Field(discriminator="type")]
)


class Limits:
    """Stops one computer from taking every place or filling the database."""

    def __init__(self) -> None:
        self.connected: Counter[str] = Counter()
        self._created: dict[str, deque[float]] = {}

    def may_create(self, address: str) -> bool:
        now = time.monotonic()
        if len(self._created) > 10_000:  # forget the addresses that are quiet
            self._created = {a: t for a, t in self._created.items() if now - t[-1] < 60}
        times = self._created.setdefault(address, deque(maxlen=PER_ADDRESS))
        if len(times) == PER_ADDRESS and now - times[0] < 60:
            return False
        times.append(now)
        return True


class Scores:
    """Saves runs beside the game, so a slow or broken database never holds up an arena."""

    def __init__(self, store: Store) -> None:
        self.store = store
        self._saving: set[asyncio.Task] = set()
        self._closing = False
        self.limits = Limits()

    async def sign_in(self, client: Client, name: str, token: str | None, address: str) -> None:
        """Find this browser's player, or make one. Without a database you can still play."""
        try:
            async with asyncio.timeout(2):
                await self._sign_in(client, name, token, address)
        except STORE_ERRORS:
            logger.warning("playing without saving scores", exc_info=True)

    async def _sign_in(self, client: Client, name: str, token: str | None, address: str) -> None:
        if client.player is None:
            player = await self.store.find_player(token) if token else None
            if player is None:
                if not self.limits.may_create(address):
                    return  # they can still play, without saving scores
                player, token = await self.store.create_player(name)
                client.send(pack({"type": "account", "token": token}))
            client.player = player
        if client.player.name != name:
            await self.store.rename_player(client.player.id, name)
            client.player = replace(client.player, name=name)

    def add(self, ending: Ending) -> None:
        if ending.client:
            RUNS.labels(ending.ending).inc()
        if len(self._saving) >= SAVING_AT_ONCE:
            UNSAVED.inc()
            return
        task = asyncio.create_task(self._save(ending))
        self._saving.add(task)
        task.add_done_callback(self._saving.discard)

    async def _save(self, ending: Ending) -> None:
        client, player = ending.client, ending.client and ending.client.player
        winner = ending.other_client and ending.other_client.player
        if not (player or winner):
            return
        run = player and Run(
            player.id,
            len(ending.snake.cells),
            ending.caught,
            ending.seconds,
            ending.ending,
            ending.other and ending.other.name,
        )
        for wait in (*RETRY_AFTER, None):
            try:
                async with asyncio.timeout(10):
                    if ending.ending == "left":
                        await self.store.save_exit(run)
                        return
                    sides = _side(player, ending), _side(winner, ending)
                    run = await self.store.save_crash(*sides, run)
                break
            except asyncpg.UniqueViolationError:
                return  # an earlier try did save it, but the answer got lost
            except STORE_ERRORS:
                if wait is None or self._closing:
                    UNSAVED.inc()
                    logger.warning("a run wasn't saved", exc_info=True)
                    return
                await asyncio.sleep(wait)
        if run:
            client.send(
                pack({"type": "rating", "before": run.rating_before, "after": run.rating_after})
            )

    async def close(self) -> None:
        self._closing = True
        if self._saving:
            await asyncio.wait(self._saving, timeout=5)
        await self.store.close()


def _side(player: Player | None, ending: Ending) -> Side:
    return Side(player.id) if player else Side(rating=ending.rating)


class Arenas:
    def __init__(self, scores: Scores) -> None:
        self.open: list[Arena] = []
        self._scores = scores

    def pick(self) -> Arena:
        """The busiest arena that still has space, so people meet each other."""
        self.open = [arena for arena in self.open if arena.clients]
        free = [arena for arena in self.open if len(arena.clients) < PLACES]
        if not free:
            free = [Arena(on_end=self._scores.add)]
            self.open += free
        return max(free, key=lambda arena: arena.people)


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.scores = Scores(await open_store(os.environ.get("DATABASE_URL")))
    app.state.arenas = Arenas(app.state.scores)
    ARENAS.set_function(lambda: sum(bool(arena.clients) for arena in app.state.arenas.open))
    CONNECTIONS.set_function(lambda: sum(len(arena.clients) for arena in app.state.arenas.open))
    yield
    for arena in app.state.arenas.open:  # save the runs of everyone still playing
        for client in list(arena.clients):
            arena.leave(client)
    await app.state.scores.close()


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


if PUBLIC_PAGE:  # let it read the scores too
    app.add_middleware(CORSMiddleware, allow_origins=[PUBLIC_PAGE], allow_headers=["Authorization"])


@app.websocket("/ws")
async def connect(socket: WebSocket) -> None:
    # Browsers don't apply the same-origin rule to WebSockets, so check it here.
    origin = socket.headers.get("origin")
    here = origin and origin.split("://", 1)[-1] == socket.headers.get("host")
    if origin and not here and origin != PUBLIC_PAGE:
        await socket.close(1008)
        return
    arenas: Arenas = app.state.arenas
    await socket.accept()
    if sum(len(arena.clients) for arena in arenas.open) >= MAX_CLIENTS:
        await socket.close(4429)
        return
    address = socket.client.host if socket.client else ""
    connected = app.state.scores.limits.connected
    if connected[address] >= PER_ADDRESS:
        await socket.close(4429)
        return
    connected[address] += 1
    client, arena = Client(), arenas.pick()
    arena.join(client)
    sending = asyncio.create_task(_send(socket, client))
    try:
        await _listen(socket, client, arena, address)
    except (WebSocketDisconnect, RuntimeError):
        pass  # they left
    finally:
        connected[address] -= 1
        if not connected[address]:
            del connected[address]
        arena.leave(client)
        sending.cancel()


async def _send(socket: WebSocket, client: Client) -> None:
    with suppress(WebSocketDisconnect, RuntimeError, OSError):
        while (message := await client.waiting.get()) is not None:
            await socket.send_text(message)
        await socket.close(4408)  # too slow to keep up


async def _listen(socket: WebSocket, client: Client, arena: Arena, address: str) -> None:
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
            arena.turn(client, message.direction, message.at)
        elif message.type == "ping":
            client.send('{"type":"pong"}')
        elif client.snake is None:
            await app.state.scores.sign_in(client, message.name, message.token, address)
            if not arena.play(client, message.name, message.skin):
                client.send('{"type":"full"}')


@app.get("/healthz")
async def health(response: Response) -> dict:
    saving = await app.state.scores.store.is_healthy()
    if not saving:
        response.status_code = 503
    return {"ok": saving}


@app.get("/metrics")
async def metrics(authorization: Annotated[str, Header()] = "") -> Response:
    password = os.environ.get("METRICS_TOKEN")
    if password and not hmac.compare_digest(authorization.encode(), f"Bearer {password}".encode()):
        raise HTTPException(401)
    return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)


@app.get("/api/leaders")
async def leaders() -> dict:
    store = app.state.scores.store
    return {
        order: [
            {"name": p.name, "rating": p.rating, "best": p.best, "caught": p.caught}
            for p in await store.leaders(order)
        ]
        for order in ("rating", "best")
    }


@app.get("/api/me")
async def me(authorization: Annotated[str, Header()] = "") -> dict:
    store = app.state.scores.store
    player = await store.find_player(authorization.removeprefix("Bearer "))
    if player is None:
        raise HTTPException(401)
    fields = ("length", "caught", "seconds", "ending", "ended_by", "rating_before", "rating_after")
    return {
        "name": player.name,
        "rating": player.rating,
        "best": player.best,
        "caught": player.caught,
        "runs": [
            {name: getattr(run, name) for name in fields} | {"at": run.ended_at.isoformat()}
            for run in await store.recent_runs(player.id)
        ],
    }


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
