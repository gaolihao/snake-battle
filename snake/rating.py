"""Elo ratings. The arena never ends, so every crash counts as one small match.

The snake that was hit wins and the one that crashed loses. Hitting the edge or yourself is
a loss against an average player.
"""

from __future__ import annotations

START = 1000
TRAINED_RATING = 1100  # from scripts/compare.py; snakes that follow rules have START
STEP = 24  # the most a rating can change in one crash


def points_moved(winner: int, loser: int) -> int:
    """How many points go to the winner. Beating someone stronger is worth more."""
    expected = 1 / (1 + 10 ** ((loser - winner) / 400))
    return round(STEP * (1 - expected))
