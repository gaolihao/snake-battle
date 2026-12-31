"""Put trained snakes and rule-following snakes in the same arenas and compare them.

    python scripts/compare.py --arenas 12 --steps 6000

Each arena is the size people play in, with 6 snakes of each kind. A snake that crashes is
replaced by a new one of its kind.
"""

from __future__ import annotations

import argparse
import sys
import time
from multiprocessing import Pool
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from snake.arena import FRUIT, SIZE
from snake.bots import Style, choose_turn
from snake.learned import WEIGHTS, choose_turns, load_brain
from snake.world import World

KINDS = ("trained", "rules")


def play(job: tuple[int, int, Path]) -> dict:
    seed, steps, weights = job
    world, brain = World(SIZE, SIZE, FRUIT, seed), load_brain(weights)
    kind_of: dict[int, str] = {}
    lengths = {kind: [] for kind in KINDS}  # at the end of each life
    moves = dict.fromkeys(KINDS, 0)
    beaten = dict.fromkeys(KINDS, 0)  # crashes of one kind into the other
    alone = dict.fromkeys(KINDS, 0)  # edges, themselves
    thinking = dict.fromkeys(KINDS, 0.0)
    for _ in range(steps):
        for kind in KINDS:
            while sum(kind_of[i] == kind for i in world.snakes) < 6:
                snake = world.add_snake("", 0)
                if snake is None:
                    break
                kind_of[snake.id] = kind
        teams = {k: [s for s in world.snakes.values() if kind_of[s.id] == k] for k in KINDS}
        start = time.perf_counter()
        choose_turns(world, teams["trained"], brain)
        middle = time.perf_counter()
        for snake in teams["rules"]:
            snake.turn(choose_turn(world, snake, Style(0.2, 0)))
        thinking["trained"] += middle - start
        thinking["rules"] += time.perf_counter() - middle
        before = dict(world.snakes)
        for kind in KINDS:
            moves[kind] += len(teams[kind])
        for snake_id, by in world.step().died:
            kind = kind_of[snake_id]
            lengths[kind].append(len(before[snake_id].cells))
            if by is None:
                alone[kind] += 1
            elif kind_of[by] != kind:
                beaten[kind_of[by]] += 1
    return {
        "lengths": lengths,
        "moves": moves,
        "beaten": beaten,
        "alone": alone,
        "thinking": thinking,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--arenas", type=int, default=12)
    parser.add_argument("--steps", type=int, default=6000)
    parser.add_argument("--workers", type=int, default=6)
    parser.add_argument("--weights", type=Path, default=WEIGHTS)
    args = parser.parse_args()
    with Pool(args.workers) as pool:
        results = pool.map(play, [(i, args.steps, args.weights) for i in range(args.arenas)], 1)
    for kind in KINDS:
        lengths = np.concatenate([r["lengths"][kind] for r in results])
        moves, beaten, alone, thinking = (
            sum(r[key][kind] for r in results) for key in ("moves", "beaten", "alone", "thinking")
        )
        print(
            f"{kind:8} {len(lengths):5} lives, {moves / len(lengths):5.0f} moves per life,"
            f" {lengths.mean():5.1f} long at the end, best {lengths.max()},"
            f" made {beaten} of the other kind crash, crashed alone {alone},"
            f" {thinking / moves * 1000:.2f} ms per move"
        )
    wins = [r["beaten"]["trained"] / max(1, sum(r["beaten"].values())) for r in results]
    middle, spread = np.mean(wins), 1.96 * np.std(wins, ddof=1) / len(wins) ** 0.5
    print(f"trained snakes win {middle:.0%} of crashes between the kinds (± {spread:.0%})")


if __name__ == "__main__":
    main()
