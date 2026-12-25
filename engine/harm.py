"""
harm.py — How much a blow hurts.

Every hit in the game is rolled here, whoever throws it: the player, creatures,
companions, allies, first strikes and free attacks. Change the formula here and it
changes everywhere.

What happens afterwards is one path too: Player.hurt() takes the HP, and when it reaches 0
CommandProcessor._resolve_defeat() calls engine/defeat.py. Nothing else decides that the
player has died.
"""

from __future__ import annotations

import random

MAX_HIT = 999


def roll_hit(attack: int, defense: int, low: int = -2, high: int = 4) -> int:
    """Damage of a blow that lands: attack against defense, plus luck. At least 1."""
    return max(1, min(MAX_HIT, attack - defense + random.randint(low, high)))


def roll_opportunity(attack: int, defense: int) -> int:
    """Damage of a quick swipe at someone who is distracted. 0 is a miss."""
    return max(0, attack + random.randint(1, 6) - defense - random.randint(0, 3))
