"""Teach a neural network to play, starting from nothing, by playing against itself.

    python scripts/train.py --minutes 20

This is PPO, a common way to do reinforcement learning. Several processes play games and
write down what each snake saw, did and got for it. Then the network is changed to do more
of what went better than expected, and the next games use the new network.

Needs PyTorch: pip install -e ".[train]"
"""

from __future__ import annotations

import argparse
import sys
import time
from itertools import pairwise
from multiprocessing import get_context
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from snake.bots import Style, choose_turn
from snake.learned import INPUTS, TURNS, WEIGHTS, Brain, describe
from snake.world import World

FRUIT_REWARD, CRASH_REWARD, DEATH_REWARD = 1.0, 4.0, -8.0
DISCOUNT, SMOOTHING = 0.99, 0.95
STEPS = 128  # per arena before each update
SNAKES = 12
HIDDEN = (160, 96)


class Games:
    """Arenas in one process. Half of them also have snakes that follow simple rules."""

    def __init__(self, seed: int) -> None:
        self.arenas = []
        for i in range(2):
            size = 40 if i else 56
            world = World(size, size, size * size // 28, seed * 10 + i)
            self.arenas.append((world, [None] * SNAKES, 5 if i == seed % 2 else 0))

    def play(self, actor: list, critic: list) -> dict[str, np.ndarray]:
        parts = [self._play(*arena, Brain(actor), Brain(critic)) for arena in self.arenas]
        return {key: np.concatenate([part[key] for part in parts]) for key in parts[0]}

    def _play(self, world, slots, ruled, actor, critic) -> dict[str, np.ndarray]:
        learning = SNAKES - ruled
        seen = np.zeros((STEPS, learning, INPUTS), np.float16)
        moves = np.zeros((STEPS, learning), np.int64)
        logs, rewards, alive = (np.zeros((STEPS, learning), np.float32) for _ in range(3))
        values = np.zeros((STEPS + 1, learning), np.float32)
        ate = died = got = 0
        style = Style(0.2, 0.005)
        for step in range(STEPS + 1):
            while None in slots:
                snake = world.add_snake("", 0)
                if snake:
                    slots[slots.index(None)] = snake
                else:  # too full, so take out the longest
                    longest = max(filter(None, slots), key=lambda s: len(s.cells))
                    world.remove_snake(longest.id)
                    slots[slots.index(longest)] = None
            mine = slots[:learning]
            now = describe(world, mine)
            values[step] = critic.scores(now)[:, 0]
            if step == STEPS:
                break
            seen[step] = now
            scores = actor.scores(now)
            scores -= scores.max(1, keepdims=True)
            chance = np.exp(scores) / np.exp(scores).sum(1, keepdims=True)
            draw = np.array([world.rng.random() for _ in mine])[:, None]
            move = np.minimum((chance.cumsum(1) < draw).sum(1), 2)
            moves[step] = move
            logs[step] = np.log(chance[np.arange(learning), move])
            for snake, m in zip(mine, move, strict=True):
                snake.turn(TURNS[snake.direction][m])
            for snake in slots[learning:]:
                snake.turn(choose_turn(world, snake, style))
            tick = world.step()
            index = {snake.id: i for i, snake in enumerate(mine)}
            alive[step] = 1
            for snake_id, _, fed in tick.moved:
                if fed and snake_id in index:
                    rewards[step, index[snake_id]] += FRUIT_REWARD
                    ate += 1
            for snake_id, by in tick.died:
                if snake_id in index:
                    rewards[step, index[snake_id]] += DEATH_REWARD
                    alive[step, index[snake_id]] = 0
                    died += 1
                if by in index:
                    rewards[step, index[by]] += CRASH_REWARD
                    got += 1
            for i, snake in enumerate(slots):
                if snake.id not in world.snakes:
                    slots[i] = None
        # How much better each move went than the network expected.
        better = np.zeros_like(rewards)
        ahead = np.zeros(learning, np.float32)
        for step in reversed(range(STEPS)):
            surprise = rewards[step] + DISCOUNT * alive[step] * values[step + 1] - values[step]
            ahead = surprise + DISCOUNT * SMOOTHING * alive[step] * ahead
            better[step] = ahead
        return {
            "seen": seen.reshape(-1, INPUTS),
            "moves": moves.ravel(),
            "logs": logs.ravel(),
            "better": better.ravel(),
            "returns": (better + values[:-1]).ravel(),
            "counts": np.array([[STEPS * learning, ate, died, got]]),
        }


def worker(seed: int, pipe) -> None:
    games = Games(seed)
    while (layers := pipe.recv()) is not None:
        pipe.send(games.play(*layers))


def main() -> None:
    import torch
    from torch import nn

    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--minutes", type=float, default=20)
    parser.add_argument("--workers", type=int, default=12)
    parser.add_argument("--out", type=Path, default=WEIGHTS)
    parser.add_argument("--resume", type=Path)
    args = parser.parse_args()

    torch.manual_seed(1)
    torch.set_num_threads(12)

    def network(outputs: int) -> nn.Sequential:
        sizes = [INPUTS, *HIDDEN]
        parts = []
        for a, b in pairwise(sizes):
            parts += [nn.Linear(a, b), nn.ReLU()]
        last = nn.Linear(sizes[-1], outputs)
        nn.init.orthogonal_(last.weight, 0.01 if outputs == 3 else 1)
        return nn.Sequential(*parts, last)

    actor, critic = network(3), network(1)

    def layers(net: nn.Sequential) -> list[np.ndarray]:
        out = []
        for part in net:
            if isinstance(part, nn.Linear):
                out += [part.weight.detach().numpy().T.copy(), part.bias.detach().numpy().copy()]
        return out

    if args.resume:
        for net, name in ((actor, "actor"), (critic, "critic")):
            net.load_state_dict(torch.load(args.resume)[name])

    context = get_context("spawn")
    pipes = []
    for seed in range(args.workers):
        ours, theirs = context.Pipe()
        context.Process(target=worker, args=(seed + 1, theirs), daemon=True).start()
        pipes.append(ours)

    weights = [*actor.parameters(), *critic.parameters()]
    optimizer = torch.optim.Adam(weights, lr=3e-4, eps=1e-5)
    started = time.monotonic()
    total, totals, update = 0, np.zeros(4), 0
    while (done := (time.monotonic() - started) / 60 / args.minutes) < 1:
        for group in optimizer.param_groups:
            group["lr"] = 5e-4 * (1 - done) + 2e-5
        calm = 0.012 * (1 - done) + 0.002  # less trying of random things over time
        message = (layers(actor), layers(critic))
        for pipe in pipes:
            pipe.send(message)
        played = [pipe.recv() for pipe in pipes]
        data = {key: np.concatenate([p[key] for p in played]) for key in played[0]}
        totals += data.pop("counts").sum(0)
        seen, moves, logs, better, returns = (
            torch.from_numpy(data[k]) for k in ("seen", "moves", "logs", "better", "returns")
        )
        total += len(seen)
        for _ in range(3):
            for batch in torch.randperm(len(seen)).split(2048):
                x = seen[batch].float()
                chances = torch.distributions.Categorical(logits=actor(x))
                ratio = (chances.log_prob(moves[batch]) - logs[batch]).exp()
                gain = better[batch]
                gain = (gain - gain.mean()) / (gain.std() + 1e-6)
                policy = -torch.min(ratio * gain, ratio.clamp(0.8, 1.2) * gain).mean()
                guess = nn.functional.smooth_l1_loss(critic(x)[:, 0], returns[batch])
                loss = policy + 0.5 * guess - calm * chances.entropy().mean()
                optimizer.zero_grad()
                loss.backward()
                nn.utils.clip_grad_norm_(weights, 0.5)
                optimizer.step()
        update += 1
        if update % 20 == 0:
            moved, ate, died, got = totals
            print(
                f"{(time.monotonic() - started) / 60:5.1f} min, {total / 1e6:5.1f} million moves:"
                f" per life {ate / max(died, 1):6.1f} fruit, {moved / max(died, 1):6.0f} moves,"
                f" {got / max(died, 1):4.2f} others crashed",
                flush=True,
            )
            totals[:] = 0
            Brain(layers(actor)).save(args.out)
            state = {"actor": actor.state_dict(), "critic": critic.state_dict()}
            torch.save(state, args.out.with_suffix(".pt"))
    for pipe in pipes:
        pipe.send(None)
    Brain(layers(actor)).save(args.out)


if __name__ == "__main__":
    main()
