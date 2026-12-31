"""Stands in for snake.metrics where prometheus-client isn't installed. It counts nothing."""

from contextlib import nullcontext


class _Nothing:
    def inc(self) -> None: ...

    def observe(self, value: float) -> None: ...

    def time(self) -> nullcontext:
        return nullcontext()


DROPPED = LATENESS = STEP = _Nothing()
