"""Computer snakes that learned to play from nothing, only by playing each other.

A small neural network looks at the squares around a snake's head, turned so that the snake
always faces up, and gives a score to each of three moves: left, straight on and right.
`scripts/train.py` trains it. Playing needs only NumPy.
"""

from __future__ import annotations

from pathlib import Path

import numpy as np

from snake.world import DOWN, LEFT, RIGHT, UP, Snake, World

WEIGHTS = Path(__file__).with_name("learned.npz")
REACH = 7  # squares seen in each direction
SIDE = 2 * REACH + 1
PLANES = 5  # blocked, how long it stays blocked, fruit, bigger heads, smaller heads
EXTRAS = 9
INPUTS = PLANES * SIDE * SIDE + EXTRAS
MOST_SPACE = 150
TURNS = {  # facing → what left, straight on and right mean
    UP: (LEFT, UP, RIGHT),
    DOWN: (RIGHT, DOWN, LEFT),
    LEFT: (DOWN, LEFT, UP),
    RIGHT: (UP, RIGHT, DOWN),
}


def _windows() -> np.ndarray:
    """(row, col) offsets of every square in view, for each way of facing."""
    row, col = np.mgrid[-REACH : REACH + 1, -REACH : REACH + 1]
    return np.array([[row, col], [-row, -col], [-col, row], [col, -row]])


WINDOWS = _windows()


def count_spaces(world: World, starts: list[int]) -> list[int]:
    """How many free squares can be reached from each start, counting up to MOST_SPACE."""
    steps = world.steps
    found: dict[int, int] = {}
    for start in starts:
        if start in found:
            continue
        if world.taken[start]:
            found[start] = 0
            continue
        taken = bytearray(world.taken)
        taken[start] = 1
        reached = [start]
        for cell in reached:  # the list grows while it's read
            if len(reached) >= MOST_SPACE:
                break
            for step in steps:
                if not taken[cell + step]:
                    taken[cell + step] = 1
                    reached.append(cell + step)
        space = min(len(reached), MOST_SPACE)
        found[start] = space
        # The other starts are nearly always in the same area, so one count is enough.
        for other in starts:
            if other not in found and other in reached:
                found[other] = space
    return [found[start] for start in starts]


def describe(world: World, snakes: list[Snake]) -> np.ndarray:
    """What each snake sees, one row of numbers per snake."""
    wide, tall = world.width + 2 * REACH, world.height + 2 * REACH
    padded = np.ones((tall, wide), np.uint8)
    inner = np.frombuffer(world.taken, np.uint8).reshape(world.height, world.width)
    padded[REACH:-REACH, REACH:-REACH] = inner
    lasting = padded.astype(np.float32).ravel()
    padded = padded.ravel()
    fruit = np.zeros(wide * tall, np.float32)
    lengths = np.zeros(wide * tall, np.int32)  # the snake's length where each head is

    def at(cells) -> np.ndarray:
        row, col = np.divmod(np.fromiter(cells, np.int64), world.width)
        return (row + REACH) * wide + col + REACH

    fruit_cells = np.fromiter(world.fruit, np.int64, len(world.fruit))
    fruit[at(fruit_cells)] = 1
    for snake in world.snakes.values():
        cells = at(snake.cells)
        lasting[cells] = np.minimum(np.arange(len(cells), 0, -1), 30) / 30
        lengths[cells[0]] = len(cells)

    heads = np.array([snake.cells[0] for snake in snakes])
    facing = np.array([snake.direction for snake in snakes])
    mine = np.array([len(snake.cells) for snake in snakes])[:, None]
    row, col = np.divmod(heads, world.width)
    view = WINDOWS[facing]
    look = (row[:, None, None] + REACH + view[:, 0]) * wide + col[:, None, None] + REACH
    look = (look + view[:, 1]).reshape(len(snakes), -1)
    seen = lengths[look]
    seen[:, seen.shape[1] // 2] = 0  # not my own head

    extras = np.zeros((len(snakes), EXTRAS), np.float32)
    fruit_row, fruit_col = np.divmod(fruit_cells, world.width)
    for i, snake in enumerate(snakes):
        length = len(snake.cells)
        extras[i, 0] = min(length, 100) / 50
        starts = [snake.cells[0] + world.steps[way] for way in TURNS[snake.direction]]
        for k, space in enumerate(count_spaces(world, starts)):
            extras[i, 1 + k] = space / MOST_SPACE
            extras[i, 4 + k] = min(space / length, 2) / 2
        if len(fruit_cells):
            down, right = fruit_row - row[i], fruit_col - col[i]
            nearest = np.argmin(np.abs(down) + np.abs(right))
            y, x = down[nearest], right[nearest]
            ahead, side = {UP: (-y, x), DOWN: (y, -x), LEFT: (-x, -y), RIGHT: (x, y)}[
                snake.direction
            ]
            extras[i, 7], extras[i, 8] = np.tanh(ahead / 5), np.tanh(side / 5)
    return np.concatenate(
        [
            padded[look],
            lasting[look],
            fruit[look],
            seen >= mine,
            (seen > 0) & (seen < mine),
            extras,
        ],
        axis=1,
        dtype=np.float32,
    )


class Brain:
    def __init__(self, layers: list[np.ndarray]) -> None:
        self.layers = [np.asarray(layer, np.float32) for layer in layers]

    def scores(self, seen: np.ndarray) -> np.ndarray:
        for i in range(0, len(self.layers) - 2, 2):
            seen = np.maximum(seen @ self.layers[i] + self.layers[i + 1], 0)
        return seen @ self.layers[-2] + self.layers[-1]

    def save(self, path: Path = WEIGHTS) -> None:
        np.savez_compressed(path, *(layer.astype(np.float16) for layer in self.layers))


def load_brain(path: Path = WEIGHTS) -> Brain:
    with np.load(path) as saved:
        return Brain([saved[name] for name in saved.files])


def choose_turns(world: World, snakes: list[Snake], brain: Brain) -> None:
    """Turn every one of these snakes. Doing them together is much faster."""
    if not snakes:
        return
    best = brain.scores(describe(world, snakes)).argmax(axis=1)
    for snake, move in zip(snakes, best, strict=True):
        snake.turn(TURNS[snake.direction][move])
