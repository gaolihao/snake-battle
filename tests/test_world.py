from collections import deque

import pytest

from snake.bots import Style, choose_turn
from snake.world import DOWN, FROM_EDGE, LEFT, RIGHT, START_LENGTH, UP, Snake, World


def world_from(drawing, directions):
    """Draw an arena. A-D are heads, a-d bodies in order from the head, * is fruit."""
    rows = [line.split() for line in drawing.strip().splitlines()]
    world = World(len(rows[0]) + 2, len(rows) + 2, 0, seed=1)
    cells = {}
    for r, row in enumerate(rows, 1):
        for c, text in enumerate(row, 1):
            cell = r * world.width + c
            if text == "*":
                world.fruit.add(cell)
            elif text != ".":
                cells.setdefault(text[0].upper(), {})[int(text[1:] or 0)] = cell
                world.taken[cell] = 1
    for number, (letter, parts) in enumerate(sorted(cells.items()), 1):
        body = deque(parts[i] for i in sorted(parts))
        world.snakes[number] = Snake(number, letter, 0, body, directions[letter])
    return world


def draw(world):
    out = [["."] * (world.width - 2) for _ in range(world.height - 2)]
    for cell in world.fruit:
        out[cell // world.width - 1][cell % world.width - 1] = "*"
    for snake in world.snakes.values():
        for i, cell in enumerate(snake.cells):
            text = snake.name if i == 0 else f"{snake.name.lower()}{i}"
            out[cell // world.width - 1][cell % world.width - 1] = text
    return out


def same(world, drawing):
    assert draw(world) == [line.split() for line in drawing.strip().splitlines()]
    used = {cell for snake in world.snakes.values() for cell in snake.cells}
    for cell, taken in enumerate(world.taken):
        assert bool(taken) == (cell in used or world.is_wall(cell))


def test_moving_and_eating():
    world = world_from("a2 a1 A * .\n. . . . .", {"A": RIGHT})
    tick = world.step()
    same(world, "a3 a2 a1 A .\n. . . . .")
    assert tick.moved == [(1, RIGHT, True)]
    world.step()
    same(world, ". a3 a2 a1 A\n. . . . .")


def test_turns_wait_for_their_square_and_reversing_is_ignored():
    world = world_from(". . . .\na2 a1 A .\n. . . .", {"A": RIGHT})
    snake = world.snakes[1]
    snake.turn(LEFT)
    snake.turn(UP)
    snake.turn(LEFT)
    snake.turn(DOWN)  # only two can wait
    world.step()
    world.step()
    same(world, ". A a1 .\n. . a2 .\n. . . .")
    world.step()
    assert snake.direction == LEFT


def test_hitting_a_wall_turns_you_into_fruit():
    world = world_from(". a3 a2 a1 A\n. . . . .", {"A": RIGHT})
    tick = world.step()
    assert tick.died == [(1, None)]
    same(world, ". . * . *\n. . . . .")


def test_hitting_yourself_is_nobodys_fault():
    world = world_from("a3 a2 .\na4 a1 .\na5 A .", {"A": LEFT})
    world.snakes[1].cells.append(world.width * 3 + 3)  # so the square in front stays taken
    assert world.step().died == [(1, None)]


def test_you_can_follow_a_tail_that_moves_away():
    world = world_from("a1 a2 .\nA a3 .", {"A": RIGHT})
    assert world.step().died == []
    same(world, "a2 a3 .\na1 A .")


def test_a_tail_stays_when_its_snake_eats():
    world = world_from("b2 b1 B *\nA . . .\na1 . . .", {"A": UP, "B": RIGHT})
    assert world.step().died == [(1, 2)]


def test_hitting_another_snake():
    world = world_from(". b2 .\nA b1 .\n. B .", {"A": RIGHT, "B": DOWN})
    assert (1, 2) in world.step().died


@pytest.mark.parametrize(
    ("drawing", "dead"),
    [
        ("a2 a1 A . B b1 .", {2}),
        ("a1 A . B b1 . .", {1, 2}),
        ("a2 a1 A B b1 . .", {2}),
        ("a1 A B b1 . . .", {1, 2}),
    ],
    ids=["one square, longer wins", "one square, tie", "swap, longer wins", "swap, tie"],
)
def test_head_to_head(drawing, dead):
    world = world_from(drawing, {"A": RIGHT, "B": LEFT})
    assert {snake_id for snake_id, _ in world.step().died} == dead


def test_new_snakes_get_space():
    world = World(50, 50, 40, seed=3)
    for _ in range(20):
        snake = world.add_snake("x", 0)
        assert snake and len(snake.cells) == START_LENGTH
        for i in range(1, 9):
            assert not world.taken[snake.cells[0] + i * world.steps[snake.direction]]


def test_a_full_arena_says_so():
    assert World(8, 8, 0, seed=1).add_snake("x", 0) is None


@pytest.mark.parametrize("seed", range(4))
def test_long_random_games_keep_every_fact_true(seed):
    world = World(36, 30, 40, seed=seed)
    style = Style(boldness=0.4, carelessness=0.05)
    copy = {}
    for _ in range(1200):
        while len(world.snakes) < 10 and (new := world.add_snake("x", 0)):
            copy[new.id] = list(new.cells)
        for snake in world.snakes.values():
            snake.turn(choose_turn(world, snake, style))
        fruit = set(world.fruit)
        tick = world.step()
        # Follow along with only what a browser is told, and end up in the same place.
        for snake_id, direction, ate in tick.moved:
            cells = copy[snake_id]
            cells.insert(0, cells[0] + world.steps[direction])
            if ate:
                fruit.remove(cells[0])
            else:
                cells.pop()
        for snake_id, _ in tick.died:
            del copy[snake_id]
        fruit.update(tick.fruit)
        assert copy == {s.id: list(s.cells) for s in world.snakes.values()}
        assert fruit == world.fruit
        used = [cell for snake in world.snakes.values() for cell in snake.cells]
        assert len(used) == len(set(used))
        assert not set(used) & world.fruit
        assert sum(world.taken) == len(used) + 2 * 36 + 2 * 28


def test_computer_snakes_live_long_enough_to_be_interesting():
    world = World(56, 56, 70, seed=5)
    style = Style(boldness=0.2, carelessness=0.01)
    longest = deaths = 0
    for _ in range(1500):
        while len(world.snakes) < 12:
            world.add_snake("x", 0)
        for snake in world.snakes.values():
            snake.turn(choose_turn(world, snake, style))
        deaths += len(world.step().died)
        longest = max(longest, *(len(s.cells) for s in world.snakes.values()))
    assert longest > 25
    assert deaths > 5
    print(longest, deaths)


def test_new_snakes_start_away_from_the_edge():
    for seed in range(30):
        world = World(56, 56, 110, seed)
        row, col = divmod(world.add_snake("x", 0).cells[0], 56)
        assert min(row, col, 55 - row, 55 - col) >= FROM_EDGE
