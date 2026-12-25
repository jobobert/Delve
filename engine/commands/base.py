"""What every group of commands needs: registering verbs, output, and finding what the
player meant."""

from __future__ import annotations
from collections import Counter
from typing import Callable, NamedTuple

from engine.combat import CombatSession
from engine.events import Event, EventBus
from engine.msg import Msg, Tag
from engine.player import Player
from engine.processes import ProcessManager
from engine.quests import QuestTracker
from engine.script import GameContext, ScriptRunner
from engine.world import World


# ── Verbs ─────────────────────────────────────────────────────────────────────

class Verb(NamedTuple):
    method:     str    # name of the CommandProcessor method that handles it
    takes_time: bool   # whether poison, buffs, world processes and so on move on


VERBS: dict[str, Verb] = {}


def command(*verbs: str, takes_time: bool = True) -> Callable:
    """Register a method as the handler of these verbs.

    Use takes_time=False for commands that only show something or change settings: it
    would be jarring for poison to work because the player read their journal."""
    def register(method: Callable) -> Callable:
        for verb in verbs:
            VERBS[verb] = Verb(method.__name__, takes_time)
        return method
    return register


DIRECTIONS = {
    # Cardinals
    "n": "north", "s": "south", "e": "east", "w": "west",
    "u": "up",    "d": "down",
    "north": "north", "south": "south", "east": "east", "west": "west",
    "up": "up",   "down": "down",
    # Diagonals
    "ne": "northeast", "nw": "northwest", "se": "southeast", "sw": "southwest",
    "northeast": "northeast", "northwest": "northwest",
    "southeast": "southeast", "southwest": "southwest",
    # Named movement verbs (for narrative exits)
    "climb":  "climb",  "descend": "descend",
    "enter":  "enter",  "leave":   "leave",
    "jump":   "jump",   "cross":   "cross",
    "swim":   "swim",   "crawl":   "crawl",
    "push":   "push",   "pull":    "pull",
    "portal": "portal", "gate":    "gate",
    "inside": "inside", "outside": "outside",
}


# ── Shared by all commands ────────────────────────────────────────────────────

class Commands:
    # Set up by CommandProcessor
    world:   World
    player:  Player
    bus:     EventBus
    _ctx:       GameContext
    _quests:    QuestTracker
    _processes: ProcessManager
    _combat:    CombatSession | None    # the fight going on, if any
    _input_fn:  Callable | None         # asks the player something, for dialogue

    def _out(self, tag: str, text: str) -> None:
        self.bus.emit(Event.OUTPUT, Msg(tag, text))

    def _blank(self) -> None:
        self._out(Tag.BLANK, "")

    def _run_script(self, ops: list[dict]) -> bool:
        """Run a script from the world files. False if `fail` stopped it."""
        return ScriptRunner(self._ctx).run(ops)

    def _current_room(self) -> dict | None:
        return self.world.prepare_room(self.player.room_id, self.player)

    @staticmethod
    def numbered_npcs(alive: list[dict]) -> list[tuple[dict, str]]:
        """
        Return [(npc, display_name), ...] for a list of live NPCs.

        When two or more NPCs share the same name (e.g. two Corrupted Wolves),
        they are numbered: "Corrupted Wolf 1", "Corrupted Wolf 2".
        Unique names are left unchanged.

        The numbered display_name is used both in room descriptions and as the
        target string for attack/talk, so "attack wolf 1" and "attack wolf 2"
        are unambiguous even though both NPCs have id "corrupted_wolf".
        """
        name_counts = Counter(n["name"] for n in alive)
        seen: dict[str, int] = {}
        result = []
        for npc in alive:
            base = npc["name"]
            if name_counts[base] > 1:
                seen[base] = seen.get(base, 0) + 1
                display = f"{base} {seen[base]}"
            else:
                display = base
            result.append((npc, display))
        return result

    def _resolve_npc(self, target: str) -> "dict | None":
        """Find a live NPC in the current room by partial name or numbered name.

        Supports numbered targets for duplicate-name NPCs:
          "attack wolf"   → first Corrupted Wolf (no ambiguity error)
          "attack wolf 1" → Corrupted Wolf 1 specifically
          "attack wolf 2" → Corrupted Wolf 2 specifically

        Returns the NPC dict on a match, None if not found.
        Never emits AMBIGUOUS — duplicate names are resolved by number or
        by picking the first match.
        """
        room  = self._current_room()
        alive = [n for n in room.get("_npcs", []) if n.get("hp", 1) > 0]
        numbered = self.numbered_npcs(alive)  # [(npc, display_name), ...]
        t = target.lower().strip()

        # Try exact match against display name first ("wolf 2" → Corrupted Wolf 2)
        exact = [(npc, dn) for npc, dn in numbered if dn.lower() == t]
        if exact:
            return exact[0][0]

        # Partial match against display name ("wolf" matches "Corrupted Wolf 1" etc.)
        partial = [(npc, dn) for npc, dn in numbered if t in dn.lower()]
        if partial:
            return partial[0][0]   # first match wins — no ambiguity error

        return None

    def _resolve_item_room(self, target: str) -> "dict | None | object":
        """Find an item on the ground. See _match_items for what is returned."""
        return self._match_items(self._current_room().get("items", []), target)

    # Sentinel returned when a resolver already emitted its own error message.
    # Callers must check `result is _ALREADY_HANDLED` and stay silent.
    # (Defined as a class attribute so it is a stable singleton.)
    _ALREADY_HANDLED: object = object()

    def _match_items(self, source: list, query: str) -> "dict | None | object":
        """Find the item a player means by a name or part of one.

        Returns:
          item dict            — the match; a spare copy before one being worn
          _ALREADY_HANDLED     — several different items matched and the player has been
                                 asked which; the caller must be silent
          None                 — no match; the caller should say so
        """
        query   = query.strip().lower()
        matches = [i for i in source if query in i.get("name", "").lower()]
        matches = [i for i in matches if i["name"].lower() == query] or matches
        if not matches:
            return None
        names = dict.fromkeys(i["name"] for i in matches)
        if len(names) > 1:
            self._out(Tag.AMBIGUOUS, f"Did you mean: {', '.join(names)}?")
            return self._ALREADY_HANDLED
        return min(matches, key=self.player.is_equipped)

    def _resolve_item_bank(self, target: str) -> "dict | None | object":
        """Find an item in player.bank by partial name."""
        return self._match_items(self.player.bank, target)

    def _resolve_item_inv(self, target: str) -> "dict | None | object":
        """Find an item in player.inventory by partial name."""
        return self._match_items(self.player.inventory, target)
