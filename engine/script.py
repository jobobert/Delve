"""
script.py — Runs the scripts in the TOML files.

A script is a list of ops, { op = "give_gold", amount = 10 }, run in order. They appear in
dialogue nodes and responses, NPC scripts, item and room hooks, quests, exits, styles and
processes. The ops themselves are functions in engine/ops/, which is also where each one's
attributes are listed; wct/WORLD_MANUAL.md describes them for world builders.

Every op may also carry:
  then / else     the ops to run after a condition (if_flag, if_item, ...), nested freely
  admin_comment   a note, shown in the World Creation Tool

`fail` and `require_tag` stop the whole script, including any script that ran this one with
run_script_file. An op the engine doesn't know is skipped; tools/validate.py reports it.
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import TYPE_CHECKING

import engine.log as log
from engine.events import Event
from engine.msg import Msg
from engine.ops import ATTRIBUTES, OPS, ScriptAbort

if TYPE_CHECKING:
    from engine.player import Player
    from engine.world import World
    from engine.events import EventBus
    from engine.quests import QuestTracker


@dataclass
class GameContext:
    player: "Player"
    world:  "World"
    bus:    "EventBus"
    quests: "QuestTracker"
    round:  int = 0              # current combat round (0 = outside combat)
    npc:    "dict | None" = None # NPC being fought; None outside a combat round
    end_combat: bool = False     # set by the end_combat op, read by CombatSession
    # Mutable state dict shared between CombatSession and combat-only script ops.
    # Set by _run_passives(); None outside of passive execution.
    combat_ctx: "dict | None" = None
    # ProcessManager instance; None when running outside CommandProcessor
    # (e.g. tools, validators).  Script ops silently skip if None.
    processes: "object | None" = None


def eval_exit_condition(cond, ctx: "GameContext") -> bool:
    """Evaluate a show_if condition against the current player state.

    Returns True (exit is visible/usable) if the condition passes.
    Unknown op values default to True so future world data doesn't break
    older engine versions.

    Accepts a dict or a string shorthand:
      "has_flag:flag_name"   — player has the flag set
      "not_flag:flag_name"   — player does NOT have the flag
      "flag_name"            — bare flag name, treated as has_flag

    Supported dict ops:
      has_flag   flag (str)              — player has the flag set
      not_flag   flag (str)              — player does NOT have the flag
      min_level  level (int)             — player.level >= level
      has_item   item_id (str)           — item in inventory or equipped
      min_skill  skill (str), value (N)  — player.skills[skill] >= value
    """
    if isinstance(cond, str):
        if ":" in cond:
            op_part, _, flag_part = cond.partition(":")
            cond = {"op": op_part.strip(), "flag": flag_part.strip()}
        else:
            cond = {"op": "has_flag", "flag": cond.strip()}
    op = cond.get("op", "")
    p  = ctx.player
    if op == "has_flag":
        return cond.get("flag", "") in p.flags
    if op == "not_flag":
        return cond.get("flag", "") not in p.flags
    if op == "min_level":
        return p.level >= int(cond.get("level", 1))
    if op == "has_item":
        item_id     = cond.get("item_id", "")
        in_inv      = any(i.get("id") == item_id for i in p.inventory)
        in_equipped = any(i.get("id") == item_id for i in p.equipped.values() if i)
        return in_inv or in_equipped
    if op == "min_skill":
        skill = cond.get("skill", "")
        return p.skills.get(skill, 0.0) >= float(cond.get("value", 0))
    return True   # unknown op — don't hide the exit


class ScriptRunner:
    """Runs scripts for one game. This is the `run` that every op function receives."""

    def __init__(self, ctx: GameContext):
        self.ctx    = ctx
        self.player = ctx.player
        self.world  = ctx.world
        self.quests = ctx.quests

    def run(self, ops: list[dict]) -> bool:
        """Run a script. False if `fail` or `require_tag` stopped it."""
        try:
            self.do(ops)
            return True
        except ScriptAbort:
            return False

    # ── For the ops ───────────────────────────────────────────────────────────

    def do(self, ops) -> None:
        """Run ops as part of the script already running."""
        for op in ops:
            name = op.get("op", "")
            if name not in OPS:
                log.warn("script", "unknown op", op=name)
                continue
            arguments = {key: op[key] for key in ATTRIBUTES[name] if key in op}
            passed    = OPS[name](self, **arguments)
            if passed is not None:
                self.do(op.get("then" if passed else "else", []))

    def emit(self, tag: str, text: str) -> None:
        self.ctx.bus.emit(Event.OUTPUT, Msg(tag, text))

    def room_id(self, room_id: str) -> str:
        """A room attribute's value, where "current" is the room the player is in."""
        return self.player.room_id if room_id == "current" else room_id
