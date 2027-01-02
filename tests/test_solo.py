import asyncio
import json
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

from snake import arena as arena_module
from snake.solo import Solo

ROOT = Path(__file__).resolve().parents[1]


def test_playing_alone_keeps_the_rating(monkeypatch):
    monkeypatch.setattr(arena_module.asyncio, "create_task", lambda run: run.close())
    solo = Solo(lambda text: None, 1500, seed=4)
    solo.arena.join(solo.client)
    rng, ratings, rating = solo.arena.world.rng, [], 1500
    for _ in range(3000):
        if solo.client.snake:
            solo.receive(json.dumps({"type": "turn", "direction": rng.randrange(4)}))
        else:
            solo.receive('{"type":"play","name":"Ada","skin":1}')
        solo.arena.step()
        while not solo.client.waiting.empty():
            message = json.loads(solo.client.waiting.get_nowait())
            if message["type"] == "rating":
                ratings.append(message)
    assert len(ratings) > 20
    for message in ratings:
        assert message["before"] >= rating  # only a catch can change it in between
        assert message["after"] < message["before"]
        assert message["run"]["ending"] in ("snake", "self", "edge")
        rating = message["after"]


def test_the_public_page_needs_only_its_own_files_and_numpy(tmp_path):
    site = tmp_path / "site"
    subprocess.run([sys.executable, ROOT / "scripts" / "build_page.py", site], check=True)
    assert 'data-server="https://' in (site / "index.html").read_text(encoding="utf-8")
    check = (
        "import sys\n"
        "for name in ('prometheus_client', 'asyncpg', 'fastapi'): sys.modules[name] = None\n"
        f"sys.path.insert(0, {str(site / 'python')!r})\n"
        "import snake.solo; print(snake.solo.__file__)\n"
    )
    done = subprocess.run(
        [sys.executable, "-c", check], check=True, capture_output=True, text=True, cwd=tmp_path
    )
    assert re.search(r"site.python.snake.solo.py", done.stdout)


def test_the_arena_waits_while_the_page_is_hidden(monkeypatch):
    monkeypatch.setattr(arena_module, "STEP_TIME", 0.002)

    async def steps_in(seconds, solo):
        count = 0

        def step():
            nonlocal count
            count += 1

        monkeypatch.setattr(solo.arena, "step", step)
        await asyncio.sleep(seconds)
        return count

    async def run():
        solo = Solo(lambda text: None, seed=1)
        solo.arena.join(solo.client)
        solo.receive('{"type":"play","name":"Ada","skin":1}')
        started = solo.client.started
        solo.pause(True)
        assert await steps_in(0.1, solo) == 0
        solo.pause(False)
        assert solo.client.started >= started + 0.09  # waiting isn't playing
        assert await steps_in(0.1, solo) > 0
        solo.arena.leave(solo.client)

    asyncio.run(run())


def test_computer_snakes_share_out_the_colours(monkeypatch):
    for seed in range(20):
        colours = Counter(
            snake.skin for snake in Solo(print, seed=seed).arena.world.snakes.values()
        )
        assert len(colours) == 8 and max(colours.values()) == 2
