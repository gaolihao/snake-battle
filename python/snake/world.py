"""The arena and its rules.

Every snake moves one square at the same moment, so nobody goes first. A position is one
number, `row * width + column`, and the outermost squares are walls.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from random import Random

START_LENGTH = 4
MAX_WAITING_TURNS = 2
FROM_EDGE = 8  # squares between a new snake and the edge, if there's space
UP, DOWN, LEFT, RIGHT = range(4)
OPPOSITE = (DOWN, UP, RIGHT, LEFT)


@dataclass(eq=False)
class Snake:
    id: int
    name: str
    skin: int
    cells: deque[int]  # head first
    direction: int
    turns: deque[int] = field(default_factory=deque)

    def turn(self, direction: int) -> None:
        """Remember a turn. Two can wait, so a quick U-turn works."""
        last = self.turns[-1] if self.turns else self.direction
        if len(self.turns) < MAX_WAITING_TURNS and direction not in (last, OPPOSITE[last]):
            self.turns.append(direction)


@dataclass
class Tick:
    """What changed in one step, which is all a browser needs to keep up."""

    moved: list[tuple[int, int, bool]] = field(default_factory=list)  # id, direction, ate
    died: list[tuple[int, int | None]] = field(default_factory=list)  # id, whose fault
    fruit: list[int] = field(default_factory=list)  # new fruit


class World:
    def __init__(self, width: int, height: int, fruit: int, seed: int | None = None) -> None:
        self.width, self.height = width, height
        self.steps = (-width, width, -1, 1)
        self.snakes: dict[int, Snake] = {}
        self.fruit: set[int] = set()
        self.rng = Random(seed)
        self._fruit_wanted = fruit
        self._next_id = 1
        # 0 for free, otherwise 1. Walls never change.
        self.taken = bytearray(width * height)
        for i in range(width * height):
            row, col = divmod(i, width)
            self.taken[i] = row in (0, height - 1) or col in (0, width - 1)
        self._grow_fruit()

    # Joining

    def add_snake(self, name: str, skin: int) -> Snake | None:
        """Put a new snake somewhere with space around it. None if the arena is too full."""
        spot = self._find_space()
        if spot is None:
            return None
        head, direction = spot
        back = -self.steps[direction]
        cells = deque(head + back * i for i in range(START_LENGTH))
        snake = Snake(self._next_id, name, skin, cells, direction)
        self._next_id += 1
        self.snakes[snake.id] = snake
        for cell in cells:
            self.taken[cell] = 1
        return snake

    def _find_space(self) -> tuple[int, int] | None:
        heads = [divmod(s.cells[0], self.width) for s in self.snakes.values()]
        for attempt in range(200):
            row, col = self.rng.randrange(1, self.height), self.rng.randrange(1, self.width)
            direction = self.rng.randrange(4)
            step, head = self.steps[direction], row * self.width + col
            back = -step
            # Free squares behind for the body, and ahead for time to look around.
            path = range(-START_LENGTH + 1, 9)
            if not all(self._is_free(head + step * i) for i in path):
                continue
            if any(head + back * i in self.fruit for i in range(START_LENGTH)):
                continue
            if attempt < 100:  # then take what there is
                edge = min(row, col, self.height - 1 - row, self.width - 1 - col)
                crowded = any(abs(r - row) + abs(c - col) < 9 for r, c in heads)
                if crowded or edge < min(FROM_EDGE, self.height // 4, self.width // 4):
                    continue
            return head, direction
        return None

    def _is_free(self, cell: int) -> bool:
        return 0 <= cell < len(self.taken) and not self.taken[cell]

    # Playing

    def step(self) -> Tick:
        tick = Tick()
        snakes = list(self.snakes.values())
        old_heads = {}
        new_heads: dict[int, list[Snake]] = {}
        for snake in snakes:
            if snake.turns:
                snake.direction = snake.turns.popleft()
            old_heads[snake.cells[0]] = snake
            head = snake.cells[0] + self.steps[snake.direction]
            new_heads.setdefault(head, []).append(snake)

        # Tails move out of the way first, so you can follow right behind one.
        owners: dict[int, Snake] = {}
        ate = set()
        for head, arriving in new_heads.items():
            if head in self.fruit:
                ate.update(s.id for s in arriving)
        for snake in snakes:
            if snake.id not in ate:
                self.taken[snake.cells[-1]] = 0
        for snake in snakes:
            stays = len(snake.cells) - (snake.id not in ate)
            for i, cell in enumerate(snake.cells):
                if i < stays:
                    owners[cell] = snake

        for head, arriving in new_heads.items():
            for snake in arriving:
                dead, by = self._crash(snake, head, arriving, owners.get(head), old_heads)
                if dead:
                    tick.died.append((snake.id, by.id if by else None))
        dead_ids = {snake_id for snake_id, _ in tick.died}

        for snake in snakes:
            if snake.id not in dead_ids:
                self._move(snake, snake.id in ate)
                tick.moved.append((snake.id, snake.direction, snake.id in ate))
        dropped = [self._remove(self.snakes[snake_id]) for snake_id in dead_ids]
        for snake in self.snakes.values():
            for cell in snake.cells:
                self.taken[cell] = 1
        for cells in dropped:
            tick.fruit += self._drop_fruit(cells)
        tick.fruit += self._grow_fruit()
        return tick

    def _crash(
        self,
        snake: Snake,
        head: int,
        arriving: list[Snake],
        owner: Snake | None,
        old_heads: dict[int, Snake],
    ) -> tuple[bool, Snake | None]:
        """Whether this snake dies, and which snake it ran into."""
        length = len(snake.cells)
        # Head to head on one square: only the longest gets through.
        for other in arriving:
            if other is not snake and len(other.cells) >= length:
                return True, other
        if owner is None:
            return bool(self.is_wall(head)), None
        # Head to head between two squares works the same way.
        facing = old_heads.get(head)
        if facing and facing is not snake:
            swapped = head + self.steps[facing.direction] == snake.cells[0]
            if swapped and len(facing.cells) < length:
                return False, None
        return True, owner if owner is not snake else None

    def is_wall(self, cell: int) -> bool:
        row, col = divmod(cell, self.width)
        return row in (0, self.height - 1) or col in (0, self.width - 1)

    def _move(self, snake: Snake, ate: bool) -> None:
        head = snake.cells[0] + self.steps[snake.direction]
        snake.cells.appendleft(head)
        self.taken[head] = 1
        if ate:
            self.fruit.discard(head)
        else:
            snake.cells.pop()

    def remove_snake(self, snake_id: int) -> list[int]:
        """Take out a snake whose player left. Returns the fruit it turned into."""
        snake = self.snakes.get(snake_id)
        return self._drop_fruit(self._remove(snake)) if snake else []

    def _remove(self, snake: Snake) -> list[int]:
        del self.snakes[snake.id]
        for cell in snake.cells:
            self.taken[cell] = 0
        return list(snake.cells)

    def _drop_fruit(self, cells: list[int]) -> list[int]:
        """A snake turns into fruit, one for every second square."""
        new = [c for c in cells[::2] if not self.taken[c] and c not in self.fruit]
        self.fruit.update(new)
        return new

    def _grow_fruit(self) -> list[int]:
        new = []
        for _ in range(4 * self._fruit_wanted):
            if len(self.fruit) >= self._fruit_wanted:
                break
            cell = self.rng.randrange(len(self.taken))
            if not self.taken[cell] and cell not in self.fruit:
                self.fruit.add(cell)
                new.append(cell)
        return new
