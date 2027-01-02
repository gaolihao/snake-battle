"""One live arena: its clock, its computer snakes, and everyone connected to it."""

from __future__ import annotations

import asyncio
import json
import logging
import time
from collections import Counter, deque
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Literal

from snake.bots import NAMES, Style, choose_turn
from snake.learned import choose_turns, load_brain
from snake.rating import START, TRAINED_RATING
from snake.world import Snake, World

try:
    from snake.metrics import DROPPED, LATENESS, STEP
except ImportError:  # inside a browser, where nobody collects them
    from snake.nometrics import DROPPED, LATENESS, STEP

if TYPE_CHECKING:
    from snake.store import Player

logger = logging.getLogger(__name__)

SIZE = 56
FRUIT = 110
STEP_TIME = 0.125
SNAKES = 12  # computer snakes fill the arena up to this many
SKINS = 8
TRAINED = 0.5  # how many of the computer snakes are trained, the rest follow simple rules
FURTHEST = 4  # a turn can be meant for a step this far ahead, at most
MAX_WAITING = 40  # unsent messages before a slow connection is dropped

BRAIN = load_brain()


@dataclass(eq=False)
class Client:
    """Someone watching or playing. Each has its own queue, so a slow one delays nobody."""

    waiting: asyncio.Queue[str | None] = field(
        default_factory=lambda: asyncio.Queue(maxsize=MAX_WAITING)
    )
    snake: Snake | None = None
    player: Player | None = None  # None when scores can't be saved
    started: float = 0
    caught: int = 0
    plan: deque[tuple[int, int]] = field(default_factory=deque)  # turns for later steps

    def send(self, message: str) -> None:
        try:
            self.waiting.put_nowait(message)
        except asyncio.QueueFull:
            DROPPED.inc()
            while not self.waiting.empty():
                self.waiting.get_nowait()
            self.waiting.put_nowait(None)  # tells the connection to close


@dataclass(frozen=True)
class Ending:
    """How a life ended, for the scores. Either side can be a computer snake."""

    snake: Snake
    client: Client | None
    ending: Literal["snake", "self", "edge", "left"]
    rating: int = START  # of the computer snake, if there was one
    seconds: int = 0
    caught: int = 0
    other: Snake | None = None
    other_client: Client | None = None


def pack(message: dict) -> str:
    return json.dumps(message, separators=(",", ":"))


def pack_snake(snake: Snake) -> list:
    return [snake.id, snake.name, snake.skin, snake.direction, list(snake.cells)]


class Arena:
    def __init__(
        self, seed: int | None = None, on_end: Callable[[Ending], None] = lambda ending: None
    ) -> None:
        self._on_end = on_end
        self.world = World(SIZE, SIZE, FRUIT, seed)
        self.clients: set[Client] = set()
        self.steps = 0  # since the arena opened
        self.paused = False  # only when someone plays alone
        self._styles: dict[int, Style | None] = {}  # None for a trained snake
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
                    "n": self.steps,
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
            self._end(client, client.snake, "left")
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
        client.snake, client.started, client.caught = snake, time.monotonic(), 0
        client.plan.clear()
        self._born.append(snake)
        client.send(pack({"type": "you", "id": snake.id}))
        return True

    def turn(self, client: Client, direction: int, at: int | None = None) -> None:
        """Turn in step `at`, which the browser has already shown. Too late means the next step."""
        if not client.snake:
            return
        if at is None or not self.steps + 1 < at <= self.steps + FURTHEST:
            client.snake.turn(direction)
        elif len(client.plan) < FURTHEST:
            client.plan.append((at, direction))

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
            colours = Counter(s.skin for s in self.world.snakes.values())
            skin = min(range(SKINS), key=lambda skin: (colours[skin], rng.random()))
            snake = self.world.add_snake(name, skin)
            if snake is None:
                return
            trained = rng.random() < TRAINED
            style = Style(rng.uniform(0, 0.35), rng.uniform(0.002, 0.03))
            self._styles[snake.id] = None if trained else style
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
                if self.paused:
                    continue
                LATENESS.observe(max(0, time.monotonic() - next_step))
                with STEP.time():
                    self.step()
        except Exception:
            logger.exception("an arena stopped")
            for client in self.clients:
                client.send(pack({"type": "stopped"}))

    def step(self) -> None:
        self.steps += 1
        for client in self.clients:
            while client.snake and client.plan and client.plan[0][0] <= self.steps:
                client.snake.turn(client.plan.popleft()[1])
        for snake_id, style in self._styles.items():
            if style:
                snake = self.world.snakes[snake_id]
                snake.turn(choose_turn(self.world, snake, style))
        trained = [self.world.snakes[i] for i, style in self._styles.items() if style is None]
        choose_turns(self.world, trained, BRAIN)
        before = dict(self.world.snakes)
        tick = self.world.step()
        if tick.died:
            self._settle(before, tick.died)
        # New snakes that nobody has heard of yet are sent whole, after their first move.
        if len(self.world.snakes) < SNAKES and self.world.rng.random() < 0.1:
            self._fill()
        self._fruit += tick.fruit
        new = {snake.id for snake in self._born}
        moved = [m for m in tick.moved if m[0] not in new]
        self._broadcast_step(moved, tick.died, stepped=True)

    def _settle(self, before: dict[int, Snake], died: list[tuple[int, int | None]]) -> None:
        playing = {client.snake.id: client for client in self.clients if client.snake}
        for _, by in died:  # count first, in case two snakes crash into each other
            if by in playing:
                playing[by].caught += 1
        styles = {snake_id: self._styles.get(snake_id, 0) for pair in died for snake_id in pair}
        for snake_id, by in died:
            self._styles.pop(snake_id, None)
            # At most one side is a computer snake when a score is saved.
            rating = TRAINED_RATING if None in (styles[snake_id], styles[by]) else START
            snake, client = before[snake_id], playing.get(snake_id)
            if by is not None:
                self._end(client, snake, "snake", before[by], playing.get(by), rating)
            else:
                ahead = snake.cells[0] + self.world.steps[snake.direction]
                self._end(client, snake, "edge" if self.world.is_wall(ahead) else "self")
            if client:
                client.snake = None

    def _end(self, client, snake, ending, other=None, other_client=None, rating=START) -> None:
        if client or other_client:
            seconds = round(time.monotonic() - client.started) if client else 0
            caught = client.caught if client else 0
            self._on_end(
                Ending(snake, client, ending, rating, seconds, caught, other, other_client)
            )

    def _broadcast_step(self, moved: list, died: list, *, stepped: bool = False) -> None:
        born = [pack_snake(s) for s in self._born if s.id in self.world.snakes]
        if not (stepped or born or self._gone or self._fruit):
            return
        # Fruit a newborn snake already ate, or that was eaten since, isn't there any more.
        fruit = [cell for cell in self._fruit if cell in self.world.fruit]
        eaten = [s.cells[0] for s in self._born]
        message = {"type": "step" if stepped else "change", "moved": moved}
        if stepped:
            message["n"] = self.steps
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
