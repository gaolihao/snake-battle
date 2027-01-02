"""One arena inside the visitor's own browser, for the public page without a server.

`web/solo-worker.js` runs this with Pyodide, which is Python built for browsers. The rules,
the computer snakes and the messages are the same as on the server. Only the scores differ:
they stay in the browser.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable

from snake.arena import Arena, Client, Ending, pack
from snake.rating import START, points_moved


class Solo:
    def __init__(self, send: Callable[[str], None], rating: int = START, seed=None) -> None:
        self._send = send
        self.rating = rating
        self.client = Client()
        self.arena = Arena(seed, self._on_end)
        self._paused_at = 0.0

    async def run(self) -> None:
        self.arena.join(self.client)
        while (message := await self.client.waiting.get()) is not None:
            self._send(message)

    def receive(self, text: str) -> None:
        message = json.loads(text)
        if message["type"] == "turn":
            self.arena.turn(self.client, message["direction"], message.get("at"))
        elif message["type"] == "ping":
            self.client.send(pack({"type": "pong"}))
        elif message["type"] == "play" and not self.arena.play(
            self.client, message["name"], message["skin"]
        ):
            self.client.send(pack({"type": "full"}))

    def pause(self, paused: bool) -> None:
        """Hold the arena still while the page is hidden. It doesn't count as playing time."""
        if paused == self.arena.paused:
            return
        self.arena.paused = paused
        if paused:
            self._paused_at = time.monotonic()
        else:
            self.client.started += time.monotonic() - self._paused_at

    def _on_end(self, ending: Ending) -> None:
        before = self.rating
        if ending.client is None:  # a computer snake crashed into the player
            self.rating += points_moved(before, ending.rating)
            return
        self.rating -= points_moved(ending.rating, before)
        run = {
            "length": len(ending.snake.cells),
            "caught": ending.caught,
            "seconds": ending.seconds,
            "ending": ending.ending,
            "ended_by": ending.other and ending.other.name,
        }
        self.client.send(
            pack({"type": "rating", "before": before, "after": self.rating, "run": run})
        )
