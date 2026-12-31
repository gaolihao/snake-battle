"""Where players, ratings and finished runs are kept.

PostgresStore is the real one. MemoryStore does the same without a database, so the game
runs on a new computer with nothing to set up. The same tests check both.
"""

from __future__ import annotations

import asyncio
import hashlib
import secrets
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal, Protocol
from uuid import UUID, uuid4

import asyncpg

from snake.rating import START, points_moved

SCHEMA = Path(__file__).with_name("schema.sql")
HISTORY = 20
Order = Literal["rating", "best"]


@dataclass(frozen=True)
class Player:
    id: UUID
    name: str
    rating: int = START
    runs: int = 0
    best: int = 0
    caught: int = 0


@dataclass(frozen=True)
class Run:
    player_id: UUID
    length: int
    caught: int
    seconds: int
    ending: Literal["snake", "self", "edge", "left"]
    ended_by: str | None = None
    rating_before: int = START
    rating_after: int = START
    id: UUID = field(default_factory=uuid4)
    ended_at: datetime = field(default_factory=lambda: datetime.now(UTC))


@dataclass(frozen=True)
class Side:
    """One of the two snakes in a crash. Computer snakes have a rating that never changes."""

    player_id: UUID | None = None
    rating: int = START


class Store(Protocol):
    async def create_player(self, name: str) -> tuple[Player, str]: ...
    async def find_player(self, token: str) -> Player | None: ...
    async def rename_player(self, player_id: UUID, name: str) -> None: ...
    async def save_crash(self, loser: Side, winner: Side, run: Run | None) -> Run | None: ...
    async def save_exit(self, run: Run) -> None: ...
    async def recent_runs(self, player_id: UUID) -> list[Run]: ...
    async def leaders(self, order: Order, count: int = 10) -> list[Player]: ...
    async def is_healthy(self) -> bool: ...
    async def close(self) -> None: ...


def _hash(token: str) -> bytes:
    # Tokens are long and random, so a plain fast hash is safe here.
    return hashlib.sha256(token.encode()).digest()


def _after(ratings: dict[UUID, int], loser: Side, winner: Side) -> tuple[int, int, int]:
    """The loser's old rating, then both new ones."""
    lost = ratings.get(loser.player_id, loser.rating)
    won = ratings.get(winner.player_id, winner.rating)
    if loser.player_id and loser.player_id == winner.player_id:
        return lost, lost, won  # the same person in two windows
    moved = points_moved(won, lost)
    return lost, lost - moved, won + moved


class MemoryStore:
    def __init__(self) -> None:
        self._players: dict[UUID, Player] = {}
        self._tokens: dict[bytes, UUID] = {}
        self._runs: list[Run] = []

    async def create_player(self, name: str) -> tuple[Player, str]:
        player, token = Player(uuid4(), name), secrets.token_urlsafe(24)
        self._players[player.id] = player
        self._tokens[_hash(token)] = player.id
        return player, token

    async def find_player(self, token: str) -> Player | None:
        player_id = self._tokens.get(_hash(token))
        return self._players[player_id] if player_id else None

    async def rename_player(self, player_id: UUID, name: str) -> None:
        self._players[player_id] = replace(self._players[player_id], name=name)

    async def save_crash(self, loser: Side, winner: Side, run: Run | None) -> Run | None:
        ratings = {player.id: player.rating for player in self._players.values()}
        before, lost, won = _after(ratings, loser, winner)
        if player := self._players.get(winner.player_id):
            self._players[player.id] = replace(player, rating=won, caught=player.caught + 1)
        if player := self._players.get(loser.player_id):
            self._players[player.id] = replace(player, rating=lost)
        if run:
            run = replace(run, rating_before=before, rating_after=lost)
            self._add(run)
        return run

    async def save_exit(self, run: Run) -> None:
        rating = self._players[run.player_id].rating
        self._add(replace(run, rating_before=rating, rating_after=rating))

    def _add(self, run: Run) -> None:
        player = self._players[run.player_id]
        best = max(player.best, run.length)
        self._players[player.id] = replace(player, runs=player.runs + 1, best=best)
        self._runs.append(run)

    async def recent_runs(self, player_id: UUID) -> list[Run]:
        return [run for run in reversed(self._runs) if run.player_id == player_id][:HISTORY]

    async def leaders(self, order: Order, count: int = 10) -> list[Player]:
        played = [player for player in self._players.values() if player.runs]
        return sorted(played, key=lambda player: -getattr(player, order))[:count]

    async def is_healthy(self) -> bool:
        return True

    async def close(self) -> None:
        pass


PLAYER = "id, name, rating, runs, best, caught"
RUN = (
    "player_id, length, caught, seconds, ending, ended_by, rating_before, rating_after, id,"
    " ended_at"
)


class PostgresStore:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @classmethod
    async def connect(cls, url: str) -> PostgresStore:
        pool = await asyncpg.create_pool(url, min_size=1, max_size=10, command_timeout=10)
        async with pool.acquire() as db, db.transaction():
            # Only one server at a time may create the tables.
            await db.execute("select pg_advisory_xact_lock(7264)")
            if await db.fetchval("select to_regclass('runs_by_player')") is None:
                await db.execute(SCHEMA.read_text(encoding="utf-8"))
        return cls(pool)

    async def create_player(self, name: str) -> tuple[Player, str]:
        player, token = Player(uuid4(), name), secrets.token_urlsafe(24)
        await self._pool.execute(
            "insert into players (id, token_hash, name) values ($1, $2, $3)",
            player.id,
            _hash(token),
            name,
        )
        return player, token

    async def find_player(self, token: str) -> Player | None:
        row = await self._pool.fetchrow(
            f"select {PLAYER} from players where token_hash = $1", _hash(token)
        )
        return Player(**row) if row else None

    async def rename_player(self, player_id: UUID, name: str) -> None:
        await self._pool.execute("update players set name = $2 where id = $1", player_id, name)

    async def save_crash(self, loser: Side, winner: Side, run: Run | None) -> Run | None:
        ids = [side.player_id for side in (loser, winner) if side.player_id]
        async with self._pool.acquire() as db, db.transaction():
            # Lock both players in a fixed order, so two crashes at once can't deadlock or
            # overwrite each other's ratings.
            rows = await db.fetch(
                "select id, rating from players where id = any($1) order by id for update", ids
            )
            ratings = {row["id"]: row["rating"] for row in rows}
            before, lost, won = _after(ratings, loser, winner)
            if winner.player_id:
                await db.execute(
                    "update players set rating = $2, caught = caught + 1 where id = $1",
                    winner.player_id,
                    won,
                )
            if loser.player_id:
                await db.execute(
                    "update players set rating = $2 where id = $1", loser.player_id, lost
                )
            if run:
                run = replace(run, rating_before=before, rating_after=lost)
                await self._add(db, run)
        return run

    async def save_exit(self, run: Run) -> None:
        async with self._pool.acquire() as db, db.transaction():
            rating = await db.fetchval(
                "select rating from players where id = $1 for update", run.player_id
            )
            await self._add(db, replace(run, rating_before=rating, rating_after=rating))

    async def _add(self, db: asyncpg.Connection, run: Run) -> None:
        await db.execute(
            f"insert into runs ({RUN}) values ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10)",
            *(getattr(run, name) for name in RUN.split(", ")),
        )
        await db.execute(
            "update players set runs = runs + 1, best = greatest(best, $2) where id = $1",
            run.player_id,
            run.length,
        )

    async def recent_runs(self, player_id: UUID) -> list[Run]:
        rows = await self._pool.fetch(
            f"select {RUN} from runs where player_id = $1 order by ended_at desc limit {HISTORY}",
            player_id,
        )
        return [Run(**row) for row in rows]

    async def leaders(self, order: Order, count: int = 10) -> list[Player]:
        column = {"rating": "rating", "best": "best"}[order]  # never anything a user typed
        rows = await self._pool.fetch(
            f"select {PLAYER} from players where runs > 0 order by {column} desc limit $1", count
        )
        return [Player(**row) for row in rows]

    async def is_healthy(self) -> bool:
        try:
            async with asyncio.timeout(2):  # including the wait for a connection
                return await self._pool.fetchval("select 1") == 1
        except (OSError, TimeoutError, asyncpg.PostgresError, asyncpg.InterfaceError):
            return False

    async def close(self) -> None:
        await self._pool.close()


async def open_store(url: str | None) -> Store:
    return await PostgresStore.connect(url) if url else MemoryStore()
