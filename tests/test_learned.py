import numpy as np
import pytest

from snake.bots import _space
from snake.learned import INPUTS, MOST_SPACE, PLANES, REACH, SIDE, TURNS, count_spaces, describe
from snake.world import DOWN, LEFT, RIGHT, UP, World


@pytest.mark.parametrize("facing", [UP, DOWN, LEFT, RIGHT])
def test_what_a_snake_sees_is_turned_to_face_up(facing):
    world = World(30, 30, 0, seed=1)
    snake = other = None
    while snake is None or snake.direction != facing:
        for old in list(world.snakes):
            world.remove_snake(old)
        world.fruit.clear()
        snake = world.add_snake("me", 0)
    head = snake.cells[0]
    left, ahead, right = (world.steps[d] for d in TURNS[facing])
    world.fruit.add(head + 3 * ahead + left)
    other = world.add_snake("other", 0)
    world._remove(other)
    other.cells.clear()
    other.cells.extend(head + 2 * right + i * right for i in range(5))
    world.snakes[other.id] = other
    for cell in other.cells:
        world.taken[cell] = 1

    seen = describe(world, [snake])
    assert seen.shape == (1, INPUTS)
    planes = seen[0, : PLANES * SIDE * SIDE].reshape(PLANES, SIDE, SIDE)
    blocked, lasting, fruit, bigger, smaller = planes
    assert fruit[REACH - 3, REACH - 1] == 1
    assert fruit.sum() == 1
    assert bigger[REACH, REACH + 2] == 1
    assert bigger.sum() == 1
    assert smaller.sum() == 0
    assert blocked[REACH + 1, REACH] == 1  # my own body behind me
    assert blocked[REACH - 1, REACH] == 0
    assert lasting[REACH + 3, REACH] == pytest.approx(1 / 30)  # my tail is about to move
    ahead_way, side_way = seen[0, -2:]
    assert ahead_way > 0 > side_way
    assert np.all(seen[0, -9 + 1 : -9 + 4] > 0.5)  # lots of space all around


def test_counting_space_matches_the_rule_following_snakes():
    world = World(24, 24, 20, seed=3)
    for i in range(8):
        world.add_snake(str(i), 0)
    for _ in range(150):
        for snake in world.snakes.values():
            snake.turn(world.rng.choice(TURNS[snake.direction]))
        world.step()
        if len(world.snakes) < 8:
            world.add_snake("new", 0)
        for snake in world.snakes.values():
            starts = [snake.cells[0] + step for step in world.steps]
            free = [
                0 if world.taken[s] else min(_space(world, s, MOST_SPACE), MOST_SPACE)
                for s in starts
            ]
            assert count_spaces(world, starts) == free
