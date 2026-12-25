"""
ops — The script operations, one function each.

An op in a TOML file, { op = "give_gold", amount = 10 }, calls the function registered
under that name, with the op's attributes as its arguments:

    @op("give_gold")
    def give_gold(run, amount=0):
        '''Text for world builders.'''

  run         the ScriptRunner (engine/script.py): run.player, run.world, run.quests,
              run.ctx, run.emit(tag, text), run.do(ops)
  parameters  the attributes the op understands. All of them need a default.
              tools/validate.py reports any other attribute in a TOML file.

A condition returns True or False, and the runner then runs the op's `then` or `else`
list. Returning None runs neither.

To add an op, write its function in the module it fits; nothing else has to be registered.
Then add it to OP_SCHEMA in wct/wct.html and to wct/WORLD_MANUAL.md.

  flow.py       say, conditions on flags/items/quests, fail, script files, quests, journal
  character.py  flags, gold, XP, HP, status effects, skills, styles, prestige, attributes
  items.py      give, take, spawn and change items
  world.py      exits, light, moving people and things, companions, processes
  combat.py     ops for fights and fighting-style passives
"""

from __future__ import annotations
import inspect
from typing import Callable


class ScriptAbort(Exception):
    """Raised to stop the whole script, however deeply nested. ScriptRunner.run() catches it."""


OPS: dict[str, Callable] = {}               # op name → function
ATTRIBUTES: dict[str, frozenset[str]] = {}  # op name → the attributes it understands


def op(*names: str):
    """Register a function as one or more script ops."""
    def register(function: Callable) -> Callable:
        parameters = frozenset(list(inspect.signature(function).parameters)[1:])
        for name in names:
            OPS[name]        = function
            ATTRIBUTES[name] = parameters
        return function
    return register


# Importing the modules registers their ops.
from engine.ops import character, combat, flow, items, world   # noqa: E402,F401
