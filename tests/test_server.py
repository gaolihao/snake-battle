import json

import pytest
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect

from snake import arena as arena_module
from snake.app import app
from snake.arena import MAX_WAITING, Arena, Client


class Follower:
    """Keeps up with an arena the way the browser does, from messages only."""

    def __init__(self, arena):
        self.client = Client()
        arena.join(self.client)
        self.snakes, self.fruit, self.me = {}, set(), None
        self.read()

    def read(self):
        while not self.client.waiting.empty():
            m = json.loads(self.client.waiting.get_nowait())
            if m["type"] == "arena":
                self.steps = (-m["size"], m["size"], -1, 1)
                self.snakes = {s[0]: s[4] for s in m["snakes"]}
                self.fruit = set(m["fruit"])
            elif m["type"] == "you":
                self.me = m["id"]
            else:
                for snake_id, direction, ate in m["moved"]:
                    cells = self.snakes[snake_id]
                    cells.insert(0, cells[0] + self.steps[direction])
                    if ate:
                        self.fruit.remove(cells[0])
                    else:
                        cells.pop()
                for snake_id in [d[0] for d in m.get("died", [])] + m.get("gone", []):
                    self.snakes.pop(snake_id, None)
                self.fruit.difference_update(m.get("eaten", []))
                for s in m.get("born", []):
                    self.snakes[s[0]] = s[4]
                self.fruit.update(m.get("fruit", []))


@pytest.mark.parametrize("seed", range(3))
def test_browsers_never_drift_from_the_server(seed, monkeypatch):
    monkeypatch.setattr(arena_module.asyncio, "create_task", lambda run: run.close())
    arena = Arena(seed)
    followers = [Follower(arena)]
    rng = arena.world.rng
    for i in range(900):
        arena.step()
        if rng.random() < 0.05 and len(followers) < 8:
            followers.append(Follower(arena))  # someone new, in the middle of things
        for follower in followers:
            if not follower.client.snake and rng.random() < 0.1:
                arena.play(follower.client, "Ada", 1)
            elif follower.client.snake:
                follower.client.snake.turn(rng.randrange(4))
        if len(followers) > 2 and rng.random() < 0.04:
            arena.leave(followers.pop().client)
        if i % 5 == 0:
            arena._broadcast_step([], [])  # so nothing is still on its way
            for follower in followers:
                follower.read()
                truth = {s.id: list(s.cells) for s in arena.world.snakes.values()}
                assert follower.snakes == truth
                assert follower.fruit == arena.world.fruit


def test_a_slow_browser_is_dropped(monkeypatch):
    monkeypatch.setattr(arena_module.asyncio, "create_task", lambda run: run.close())
    arena = Arena(1)
    client = Client()
    arena.join(client)
    for _ in range(MAX_WAITING):
        arena.step()
    assert client.waiting.get_nowait() is None


def test_playing_over_a_real_connection():
    with TestClient(app) as http, http.websocket_connect("/ws") as socket:
        assert socket.receive_json()["type"] == "arena"
        socket.send_json({"type": "nonsense"})
        socket.send_json({"type": "play", "name": "Ada", "skin": 2})
        while (message := socket.receive_json())["type"] != "you":
            pass
        me = message["id"]
        while not (born := [s for s in socket.receive_json().get("born", []) if s[0] == me]):
            pass
        assert born[0][1:3] == ["Ada", 2]
        way = born[0][3]
        socket.send_json({"type": "turn", "direction": 3 if way < 2 else 0})
        for _ in range(6):
            moved = {m[0]: m[1] for m in socket.receive_json()["moved"]}
            if moved.get(me) == (3 if way < 2 else 0):
                break
        else:
            raise AssertionError("the snake never turned")


def test_other_websites_cant_connect():
    with (
        TestClient(app) as http,
        pytest.raises(WebSocketDisconnect),
        http.websocket_connect("/ws", headers={"origin": "https://evil.example"}),
    ):
        pass
