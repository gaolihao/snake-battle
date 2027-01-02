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
                        self.fruit.discard(cells[0])
                    else:
                        cells.pop()
                for snake_id in [d[0] for d in m.get("died", [])] + m.get("gone", []):
                    self.snakes.pop(snake_id, None)
                self.fruit.difference_update(m.get("eaten", []))
                for s in m.get("born", []):
                    self.snakes[s[0]] = s[4]
                self.fruit.update(m.get("fruit", []))


@pytest.mark.parametrize("seed", range(5))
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


def test_a_turn_waits_for_the_step_it_is_meant_for(monkeypatch):
    monkeypatch.setattr(arena_module.asyncio, "create_task", lambda run: run.close())
    arena = Arena(1)
    client = Client()
    arena.join(client)
    arena.play(client, "Ada", 1)
    snake = client.snake
    side = 2 if snake.direction < 2 else 0
    first = snake.direction
    arena.turn(client, side, arena.steps + 2)
    arena.step()
    assert snake.direction == first
    arena.step()
    assert snake.direction == side
    # Too late, or much too far ahead, means the next step.
    for direction, at in ((first, arena.steps - 1), (side, arena.steps + 1000)):
        arena.turn(client, direction, at)
        arena.step()
        assert snake.direction == direction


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
        arena = socket.receive_json()
        assert arena["type"] == "arena"
        socket.send_json({"type": "nonsense"})
        socket.send_json({"type": "play", "name": "Ada", "skin": 2})
        while (message := socket.receive_json())["type"] != "you":
            pass
        me = message["id"]
        while not (born := [s for s in socket.receive_json().get("born", []) if s[0] == me]):
            pass
        assert born[0][1:3] == ["Ada", 2]
        # Turn toward the middle, because the snake may have started beside the edge.
        way, (row, col) = born[0][3], divmod(born[0][4][0], arena["size"])
        middle = arena["size"] // 2
        turn = (3 if col < middle else 2) if way < 2 else (1 if row < middle else 0)
        socket.send_json({"type": "turn", "direction": turn})
        for _ in range(8):
            moved = {m[0]: m[1] for m in socket.receive_json().get("moved", [])}
            if moved.get(me) == turn:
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


def play_until(browser, kind, **play):
    if play:
        browser.send_json({"type": "play", "skin": 0, **play})
    for _ in range(600):
        message = browser.receive_json()
        if message["type"] == kind:
            return message
    raise AssertionError(f"no {kind} message")


def test_scores_are_saved_and_shown():
    with TestClient(app) as web:
        with web.websocket_connect("/ws") as browser:
            token = play_until(browser, "account", name="Ada")["token"]
            rating = play_until(browser, "rating")  # goes straight on until it hits something
            assert rating["after"] < rating["before"] == 1000
        mine = web.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert mine["name"] == "Ada"
        assert mine["rating"] == rating["after"]
        assert len(mine["runs"]) == 1
        assert mine["runs"][0]["ending"] in ("snake", "edge")
        leaders = web.get("/api/leaders").json()
        assert leaders["best"][0]["name"] == "Ada"
        assert "token" not in str(leaders)
        assert web.get("/api/me").status_code == 401

        with web.websocket_connect("/ws") as browser:  # the same browser, later
            browser.send_json({"type": "play", "name": "Ada L", "skin": 0, "token": token})
            play_until(browser, "you")
        mine = web.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert mine["name"] == "Ada L"


def test_playing_works_while_the_database_is_down(monkeypatch):
    with TestClient(app) as web, web.websocket_connect("/ws") as browser:

        async def broken(*_):
            raise OSError("no database")

        store = app.state.scores.store
        for name in ("create_player", "find_player", "save_crash", "save_exit"):
            monkeypatch.setattr(store, name, broken)
        play_until(browser, "you", name="Ada")


def test_metrics_can_need_a_password(monkeypatch):
    with TestClient(app) as web:
        assert "snake_connections 0.0" in web.get("/metrics").text
        monkeypatch.setenv("METRICS_TOKEN", "test-only")
        assert web.get("/metrics").status_code == 401
        allowed = web.get("/metrics", headers={"Authorization": "Bearer test-only"})
        assert allowed.status_code == 200


def test_the_arena_reports_every_kind_of_ending(monkeypatch):
    monkeypatch.setattr(arena_module.asyncio, "create_task", lambda run: run.close())
    endings = []
    arena = Arena(5, endings.append)
    clients = [Client() for _ in range(10)]
    for client in clients:
        arena.join(client)
    rng = arena.world.rng
    for _ in range(2500):
        for client in clients:
            while not client.waiting.empty():
                client.waiting.get_nowait()
            if not client.snake:
                arena.play(client, "Ada", 0)
            elif rng.random() < 0.3:
                client.snake.turn(rng.randrange(4))
        arena.step()
    arena.leave(clients[0])
    kinds = {ending.ending for ending in endings}
    assert kinds == {"snake", "self", "edge", "left"}
    assert all(e.client or e.other_client for e in endings)
    assert all((e.other is not None) == (e.ending == "snake") for e in endings)
    caught = sum(e.other_client is not None for e in endings)
    alive = sum(client.caught for client in clients[1:] if client.snake)
    assert caught == sum(e.caught for e in endings) + alive


def test_a_run_is_saved_once_the_database_is_back(monkeypatch):
    monkeypatch.setattr("snake.app.RETRY_AFTER", (0.01, 0.01, 0.01))
    with TestClient(app) as web, web.websocket_connect("/ws") as browser:
        token = play_until(browser, "account", name="Ada")["token"]
        store = app.state.scores.store
        save, tries = store.save_crash, []

        async def broken_twice(*crash):
            tries.append(crash)
            if len(tries) < 3:
                raise OSError("no database")
            return await save(*crash)

        monkeypatch.setattr(store, "save_crash", broken_twice)
        play_until(browser, "rating")
        me = web.get("/api/me", headers={"Authorization": f"Bearer {token}"}).json()
        assert len(tries) >= 3
        assert len(me["runs"]) == 1


def test_one_address_cant_take_every_place(monkeypatch):
    monkeypatch.setattr("snake.app.PER_ADDRESS", 2)
    with TestClient(app) as web:
        with web.websocket_connect("/ws") as first, web.websocket_connect("/ws") as second:
            play_until(first, "account", name="Ada")
            play_until(second, "account", name="Bob")
            with web.websocket_connect("/ws") as third, pytest.raises(WebSocketDisconnect):
                third.receive_json()
        # There's space again, but no more new players this minute. Playing still works.
        with web.websocket_connect("/ws") as fourth:
            play_until(fourth, "you", name="Cy")
        assert len(app.state.scores.store._players) == 2
        assert not app.state.scores.limits.connected


def test_a_crowd_arriving_at_once_is_spread_over_arenas():
    with TestClient(app):
        arenas = app.state.arenas
        for _ in range(45):
            arenas.pick().clients.add(Client())
        assert [len(arena.clients) for arena in arenas.open] == [20, 20, 5]
