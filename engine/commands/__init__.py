"""
commands — What the player can type.

CommandProcessor.process(raw) splits a line into a verb and the rest, finds the method
registered for the verb and calls it. Its methods are spread over one module per topic:

  processor.py   the loop itself, the passing of time, defeat, saving
  base.py        the @command register, output, finding the item or person meant
  looking.py     look, examine              moving.py     directions, doors, attempt
  fighting.py    attack                     items.py      get, drop, equip, use, mine, ...
  people.py      talk, companions           character.py  stats, skills, styles, rest, journal
  trading.py     shops, banks               crafting.py   commissions, give, collect
  mapping.py     map                        system.py     help, aliases, save, quit

To add a command, write a method in the module it fits and add a line to help in system.py:

    @command("wave", "greet", takes_time=False)
    def _cmd_wave(self, verb, args):
        self._out(Tag.SYSTEM, "You wave.")

Everything the player sees goes out through self._out(tag, text). How it looks is up to
the frontend.
"""

from engine.commands.base import DIRECTIONS, VERBS
from engine.commands.processor import CommandProcessor

__all__ = ["CommandProcessor", "DIRECTIONS", "VERBS"]
