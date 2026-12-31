"""Computer snakes that follow simple rules: find fruit, keep space, avoid bigger heads."""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass

from snake.world import OPPOSITE, Snake, World

NAMES = (
    "Noodle", "Pickle", "Biscuit", "Waffle", "Pretzel", "Mango", "Taco", "Dumpling",
    "Olive", "Churro", "Ravioli", "Pepper", "Bagel", "Radish", "Miso", "Tofu",
)  # fmt: skip
SEARCH = 260  # squares to look through for fruit


@dataclass(frozen=True)
class Style:
    boldness: float  # chance to hunt a nearby snake
    carelessness: float  # chance to miss a danger


def choose_turn(world: World, snake: Snake, style: Style) -> int:
    rng = world.rng
    head = snake.cells[0]
    options = [
        d
        for d in range(4)
        if d != OPPOSITE[snake.direction] and not world.taken[head + world.steps[d]]
    ]
    if not options:
        return snake.direction
    careless = rng.random() < style.carelessness
    if not careless:
        needed = min(len(snake.cells) + 8, 150)
        space = {d: _space(world, head + world.steps[d], needed) for d in options}
        most = max(space.values())
        roomy = [d for d in options if space[d] >= min(needed, most)]
        safe = [d for d in roomy if not _is_risky(world, snake, head + world.steps[d])]
        options = safe or roomy
    wanted = _way_to_goal(world, snake, _prey(world, snake, style))
    if wanted in options:
        return wanted
    if snake.direction in options:
        return snake.direction
    return rng.choice(options)


def _space(world: World, start: int, enough: int) -> int:
    """Count the squares that can be reached, and stop once there are enough."""
    seen = {start}
    queue = deque(seen)
    taken, steps = world.taken, world.steps
    while queue and len(seen) < enough:
        cell = queue.popleft()
        for step in steps:
            near = cell + step
            if not taken[near] and near not in seen:
                seen.add(near)
                queue.append(near)
    return len(seen)


def _is_risky(world: World, snake: Snake, cell: int) -> bool:
    """Could a snake at least as long move into this square at the same moment?"""
    near = {cell + step for step in world.steps}
    return any(
        other is not snake and len(other.cells) >= len(snake.cells) and other.cells[0] in near
        for other in world.snakes.values()
    )


def _prey(world: World, snake: Snake, style: Style) -> set[int]:
    """Squares in front of a nearby snake, to cut it off."""
    if len(snake.cells) < 8 or world.rng.random() > style.boldness:
        return set()
    row, col = divmod(snake.cells[0], world.width)
    goals = set()
    for other in world.snakes.values():
        r, c = divmod(other.cells[0], world.width)
        if other is not snake and abs(r - row) + abs(c - col) < 9:
            ahead = other.cells[0] + 2 * world.steps[other.direction]
            if 0 <= ahead < len(world.taken) and not world.taken[ahead]:
                goals.add(ahead)
    return goals


def _way_to_goal(world: World, snake: Snake, prey: set[int]) -> int | None:
    """The first turn of the shortest way to fruit, or to a snake worth cutting off."""
    head, taken, steps = snake.cells[0], world.taken, world.steps
    queue: deque[tuple[int, int]] = deque()
    seen = {head}
    order = [snake.direction, *(d for d in range(4) if d != snake.direction)]
    for direction in order:
        cell = head + steps[direction]
        if not taken[cell]:
            seen.add(cell)
            queue.append((cell, direction))
    while queue and len(seen) < SEARCH:
        cell, first = queue.popleft()
        if cell in prey or (not prey and cell in world.fruit):
            return first
        for step in steps:
            near = cell + step
            if not taken[near] and near not in seen:
                seen.add(near)
                queue.append((near, first))
    return None
