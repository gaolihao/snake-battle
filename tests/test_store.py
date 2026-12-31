"""The same tests run on both stores. Set TEST_DATABASE_URL to include PostgreSQL."""

import asyncio
import os
from uuid import uuid4

import pytest

from snake.rating import points_moved
from snake.store import Run, Side, open_store

STORES = [None]
if os.environ.get("TEST_DATABASE_URL"):
    STORES.append(os.environ["TEST_DATABASE_URL"])


@pytest.fixture(params=STORES, ids=["memory", "postgres"][: len(STORES)])
def with_store(request):
    """Run an async test with an open store."""

    def run(test):
        async def body():
            store = await open_store(request.param)
            try:
                await test(store)
            finally:
                await store.close()

        asyncio.run(body())

    return run


def life(player, length=9, ending="snake", ended_by="Bob"):
    return Run(player.id, length, 2, 31, ending, ended_by)


def test_points_for_a_crash():
    assert points_moved(1000, 1000) == 12
    assert points_moved(1000, 1400) == 22  # catching someone much stronger
    assert points_moved(1400, 1000) == 2


def test_a_player_is_found_by_token(with_store):
    async def test(store):
        player, token = await store.create_player("Ada")
        assert await store.find_player(token) == player
        assert await store.find_player("wrong") is None
        await store.rename_player(player.id, "Grace")
        assert (await store.find_player(token)).name == "Grace"

    with_store(test)


def test_a_crash_moves_points_and_saves_the_run(with_store):
    async def test(store):
        (ada, ada_token), (bob, bob_token) = [await store.create_player(n) for n in ("Ada", "Bob")]
        saved = await store.save_crash(Side(ada.id), Side(bob.id), life(ada))
        assert (saved.rating_before, saved.rating_after) == (1000, 988)
        ada, bob = await store.find_player(ada_token), await store.find_player(bob_token)
        assert (ada.rating, ada.runs, ada.best, ada.caught) == (988, 1, 9, 0)
        assert (bob.rating, bob.runs, bob.best, bob.caught) == (1012, 0, 0, 1)
        assert await store.recent_runs(ada.id) == [saved]

    with_store(test)


def test_a_computer_snake_can_be_on_either_side(with_store):
    async def test(store):
        ada, token = await store.create_player("Ada")
        await store.save_crash(Side(rating=1000), Side(ada.id), None)
        assert (await store.find_player(token)).rating == 1012
        await store.save_crash(Side(ada.id), Side(rating=1400), life(ada))
        assert (await store.find_player(token)).rating == 1012 - points_moved(1400, 1012)

    with_store(test)


def test_leaving_saves_the_run_but_moves_no_points(with_store):
    async def test(store):
        ada, token = await store.create_player("Ada")
        await store.save_exit(life(ada, 30, "left", None))
        await store.save_exit(life(ada, 12, "left", None))
        ada = await store.find_player(token)
        assert (ada.rating, ada.runs, ada.best) == (1000, 2, 30)
        assert [run.length for run in await store.recent_runs(ada.id)] == [12, 30]

    with_store(test)


def test_crashing_into_your_other_window_moves_no_points(with_store):
    async def test(store):
        ada, token = await store.create_player("Ada")
        await store.save_crash(Side(ada.id), Side(ada.id), life(ada))
        assert (await store.find_player(token)).rating == 1000

    with_store(test)


def test_many_crashes_at_once_lose_no_points(with_store):
    async def test(store):
        players = [await store.create_player(f"P{i}") for i in range(4)]
        crashes = [
            store.save_crash(Side(a.id), Side(b.id), life(a))
            for _ in range(8)
            for a, _ in players
            for b, _ in players
            if a.id != b.id
        ]
        await asyncio.gather(*crashes)
        after = [await store.find_player(token) for _, token in players]
        assert sum(player.rating for player in after) == 4000
        assert [player.runs for player in after] == [24] * 4

    with_store(test)


def test_leaders(with_store):
    async def test(store):
        long, _ = await store.create_player("Long")
        await store.save_exit(life(long, 100_000 + uuid4().int % 100_000, "left", None))
        new, _ = await store.create_player("New")
        best = await store.leaders("best", 100)
        assert "Long" in [player.name for player in best]
        assert new.id not in [player.id for player in best]
        assert [p.best for p in best] == sorted((p.best for p in best), reverse=True)
        rated = [player.rating for player in await store.leaders("rating", 100)]
        assert rated == sorted(rated, reverse=True)

    with_store(test)


def test_healthy(with_store):
    async def test(store):
        assert await store.is_healthy()

    with_store(test)
