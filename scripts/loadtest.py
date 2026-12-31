"""Many simulated people at once, each on their own connection.

    python scripts/loadtest.py --people 200 --seconds 40

Everyone plays: they turn at random and start again when they crash. It measures the time
between steps, which should always be 125 ms, and how long a turn takes to show.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import random
import time
from multiprocessing import Pool

import websockets

LEFT_RIGHT, UP_DOWN = (2, 3), (0, 1)


async def person(url: str, wait: float, until: float, out: dict) -> None:
    await asyncio.sleep(wait)
    try:
        async with websockets.connect(url, max_queue=256, open_timeout=20) as socket:
            await socket.send(json.dumps({"type": "play", "name": "Test", "skin": 1}))
            me, facing, last, sent, wanted = None, None, None, None, None
            while time.monotonic() < until:
                message = json.loads(await asyncio.wait_for(socket.recv(), 15))
                now = time.monotonic()
                if message["type"] == "you":
                    me, facing, sent = message["id"], None, None
                if message["type"] != "step":
                    continue
                if last:
                    out["gaps"].append(now - last)
                last = now
                for snake in message.get("born", []):
                    if snake[0] == me:
                        facing = snake[3]
                for snake_id, direction, _ in message["moved"]:
                    if snake_id == me:
                        facing = direction
                if sent and facing == wanted:
                    out["turns"].append(now - sent)
                    sent = None
                if any(d[0] == me for d in message.get("died", [])):
                    out["runs"] += 1
                    me, facing, sent = None, None, None
                    await socket.send(json.dumps({"type": "play", "name": "Test", "skin": 1}))
                elif facing is not None and not sent and random.random() < 0.2:
                    # People press keys at any moment, not right after a step.
                    await asyncio.sleep(random.random() * 0.1)
                    wanted = random.choice(LEFT_RIGHT if facing in UP_DOWN else UP_DOWN)
                    await socket.send(json.dumps({"type": "turn", "direction": wanted}))
                    sent = time.monotonic()
    except Exception as error:  # count every kind of failure
        out["errors"].append(repr(error)[:90])


def group(job: tuple[str, int, float]) -> dict:
    url, people, seconds = job

    async def run() -> dict:
        out = {"gaps": [], "turns": [], "runs": 0, "errors": []}
        until = time.monotonic() + seconds
        waits = [random.random() * 5 for _ in range(people)]
        await asyncio.gather(*(person(url, wait, until, out) for wait in waits))
        return out

    return asyncio.run(run())


def spread(values: list[float]) -> str:
    values = sorted(values)
    at = [values[int(len(values) * p)] * 1000 for p in (0.5, 0.95, 0.99)]
    return f"half within {at[0]:.0f} ms, 95% within {at[1]:.0f} ms, 99% within {at[2]:.0f} ms"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--url", default="ws://127.0.0.1:8200/ws")
    parser.add_argument("--people", type=int, default=200)
    parser.add_argument("--seconds", type=float, default=40)
    parser.add_argument("--processes", type=int, default=4)
    args = parser.parse_args()
    each = [args.people // args.processes] * args.processes
    each[0] += args.people % args.processes
    with Pool(args.processes) as pool:
        parts = pool.map(group, [(args.url, people, args.seconds) for people in each])
    gaps, turns, errors = (
        [value for part in parts for value in part[key]] for key in ("gaps", "turns", "errors")
    )
    print(f"{args.people} people, {sum(p['runs'] for p in parts)} runs, {len(errors)} errors")
    for error in sorted(set(errors))[:5]:
        print("  ", error)
    print("time between steps:", spread(gaps), f"({len(gaps)} steps)")
    print("a turn showed:     ", spread(turns), f"({len(turns)} turns)")


if __name__ == "__main__":
    main()
