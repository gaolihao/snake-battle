"""One live arena: its clock, its computer snakes, and everyone connected to it."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from dataclasses import dataclass, field

from snake.bots import NAMES, Style, choose_turn
from snake.world import Snake, World

logger = logging.getLogger(__name__)

SIZE = 56
FRUIT = 110
STEP_TIME = 0.125
SNAKES = 12  # computer snakes fill the arena up to this many
SKINS = 8
MAX_WAITING = 40  # unsent messages before a slow connection is dropped


@dataclass(eq=False)
class Client:
    """Someone watching or playing. Each has its own queue, so a slow one delays nobody."""

    waiting: asyncio.Queue[str | None] = field(
        default_factory=lambda: asyncio.Queue(maxsize=MAX_WAITING)
    )
    snake: Snake | None = None

    def send(self, message: str) -> None:
        try:
            self.waiting.put_nowait(message)
        except asyncio.QueueFull:
            while not self.waiting.empty():
                self.waiting.get_nowait()
            self.waiting.put_nowait(None)  # tells the connection to close


def pack(message: dict) -> str:
    return json.dumps(message, separators=(",", ":"))


def pack_snake(snake: Snake) -> list:
    return [snake.id, snake.name, snake.skin, snake.direction, list(snake.cells)]


class Arena:
    def __init__(self, seed: int | None = None) -> None:
        self.world = World(SIZE, SIZE, FRUIT, seed)
        self.clients: set[Client] = set()
        self._styles: dict[int, Style] = {}
        self._born: list[Snake] = []
        self._fruit: list[int] = []
        self._gone: list[int] = []
        self._task: asyncio.Task | None = None
        self._fill()
        self._born.clear()

    @property
    def people(self) -> int:
        return sum(client.snake is not None for client in self.clients)

    def join(self, client: Client) -> None:
        """Start watching. The first message has everything that's in the arena."""
        # Anything that happened since the last step must go out before the snapshot.
        self._broadcast_step([], [])
        client.send(
            pack(
                {
                    "type": "arena",
                    "size": SIZE,
                    "step": STEP_TIME * 1000,
                    "snakes": [pack_snake(s) for s in self.world.snakes.values()],
                    "fruit": sorted(self.world.fruit),
                }
            )
        )
        self.clients.add(client)
        if self._task is None or self._task.done():
            self._task = asyncio.create_task(self._run())

    def leave(self, client: Client) -> None:
        self.clients.discard(client)
        if client.snake and client.snake.id in self.world.snakes:
            self._gone.append(client.snake.id)
            self._fruit += self.world.remove_snake(client.snake.id)
        client.snake = None

    def play(self, client: Client, name: str, skin: int) -> bool:
        if client.snake:
            return True
        if self.people + len(self._styles) >= SNAKES and self._styles:
            self._retire_a_bot()
        snake = self.world.add_snake(name, skin)
        if snake is None:
            return False
        client.snake = snake
        self._born.append(snake)
        client.send(pack({"type": "you", "id": snake.id}))
        return True

    def _retire_a_bot(self) -> None:
        """Make space for a person by taking out the shortest computer snake."""
        shortest = min(self._styles, key=lambda i: len(self.world.snakes[i].cells))
        del self._styles[shortest]
        self._gone.append(shortest)
        self._fruit += self.world.remove_snake(shortest)

    def _fill(self) -> None:
        rng = self.world.rng
        used = {s.name for s in self.world.snakes.values()}
        names = [name for name in NAMES if name not in used]
        while len(self.world.snakes) < SNAKES and names:
            name = names.pop(rng.randrange(len(names)))
            snake = self.world.add_snake(name, rng.randrange(SKINS))
            if snake is None:
                return
            self._styles[snake.id] = Style(rng.uniform(0, 0.35), rng.uniform(0.002, 0.03))
            self._born.append(snake)

    async def _run(self) -> None:
        next_step = time.monotonic()
        try:
            while self.clients:
                next_step += STEP_TIME
                delay = next_step - time.monotonic()
                if delay < -1:  # the computer was asleep or overloaded, so don't rush to catch up
                    next_step = time.monotonic()
                await asyncio.sleep(max(0, delay))
                self.step()
        except Exception:
            logger.exception("an arena stopped")
            for client in self.clients:
                client.send(pack({"type": "stopped"}))

    def step(self) -> None:
        for snake_id, style in self._styles.items():
            snake = self.world.snakes[snake_id]
            snake.turn(choose_turn(self.world, snake, style))
        tick = self.world.step()
        for snake_id, _ in tick.died:
            self._styles.pop(snake_id, None)
        for client in self.clients:
            if client.snake and client.snake.id not in self.world.snakes:
                client.snake = None
        # New snakes that nobody has heard of yet are sent whole, after their first move.
        if len(self.world.snakes) < SNAKES and self.world.rng.random() < 0.1:
            self._fill()
        self._fruit += tick.fruit
        new = {snake.id for snake in self._born}
        moved = [m for m in tick.moved if m[0] not in new]
        self._broadcast_step(moved, tick.died, stepped=True)

    def _broadcast_step(self, moved: list, died: list, *, stepped: bool = False) -> None:
        born = [pack_snake(s) for s in self._born if s.id in self.world.snakes]
        if not (stepped or born or self._gone or self._fruit):
            return
        # Fruit a newborn snake already ate, or that was eaten since, isn't there any more.
        fruit = [cell for cell in self._fruit if cell in self.world.fruit]
        eaten = [s.cells[0] for s in self._born]
        message = {"type": "step" if stepped else "change", "moved": moved}
        for key, value in (
            ("died", died),
            ("gone", self._gone),
            ("born", born),
            ("eaten", eaten),
            ("fruit", fruit),
        ):
            if value:
                message[key] = value
        packed = pack(message)
        for client in self.clients:
            client.send(packed)
        self._born, self._gone, self._fruit = [], [], []
