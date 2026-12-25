"""look and examine."""

from __future__ import annotations
from collections import defaultdict
import engine.companion as companion_mod
from engine.msg import Tag
from engine.player import is_blind
from engine.script import eval_exit_condition
from engine.world import _long, _short
from engine.commands.base import DIRECTIONS, command, Commands


class Looking(Commands):
    def do_look(self) -> None:
        # Mark current room as visited whenever we look at it
        self.player.visited_rooms.add(self.player.room_id)
        self._cmd_look("look", "")

    @command("look", "l", "examine", takes_time=False)
    def _cmd_look(self, verb: str, args: str) -> None:
        # Strip leading "at" so "look at sword" and "look sword" both work
        target = args.strip()
        if target.startswith("at "):
            target = target[3:].strip()

        if target:
            self._look_at(target)
        else:
            self._look_room()

    def _look_room(self) -> None:
        room = self._current_room()
        if not room:
            self._out(Tag.ERROR, "[Error: you are in the void. This is a bug.]")
            return

        self._blank()
        self._out(Tag.ROOM_NAME,    room["name"])
        self._out(Tag.ROOM_DIVIDER, "─" * len(room["name"]))

        # Light check — blind players get a darkness message instead of room detail.
        blind = is_blind(self.player, room)
        if blind:
            self._out(Tag.ROOM_DESC, "It is pitch black. You cannot see anything.")
        else:
            self._out(Tag.ROOM_DESC, room.get("description", "You see nothing special."))

        # Items — only visible when not blind
        items = room.get("items", [])
        if items and not blind:
            # Group by display_prefix; default is "On the ground"
            by_prefix: dict[str, list[str]] = defaultdict(list)
            for i in items:
                prefix = i.get("display_prefix", "On the ground")
                # Append any visible item commands as a hint
                visible_cmds = [
                    c["verb"] for c in self._item_commands_for(i)
                    if c.get("visible") and c.get("verb")
                ]
                label = i.get("name", "?")
                if visible_cmds:
                    label += f" (you can: {', '.join(visible_cmds)})"
                by_prefix[prefix].append(label)
            for prefix, names in by_prefix.items():
                self._out(Tag.ITEM, f"{prefix}: {', '.join(names)}")

        # Corpses in the room
        corpses = self.world.get_corpses(self.player.room_id)
        for c in corpses:
            if c.get("label"):
                self._out(Tag.ITEM, f"{c['label']} (type 'loot')")
                continue
            if c["expires_at"] is None:
                self._out(Tag.ITEM, "Your belongings lie here. (type 'loot')")
                continue
            import time as _time
            mins_left = max(0, int((c["expires_at"] - _time.time()) / 60))
            owner_tag = "your" if c["owner"] == self.player.name else f"{c['owner']}'s"
            self._out(Tag.ITEM,
                      f"The corpse of {owner_tag} adventurer lies here. "
                      f"[decays in ~{mins_left}m] (type 'loot corpse')")

        # Active companion travelling with the player
        comp = self.player.companion
        if companion_mod.is_active(comp):
            cdef = comp.get("_def", {})
            cname = comp.get("name", "?")
            cdesc = cdef.get("desc_short", "")
            ctype = cdef.get("type", "narrative")
            if ctype == "combat":
                chp   = comp.get("hp", 0)
                cmhp  = cdef.get("max_hp", chp)
                self._out(Tag.NPC, f"{cname} [companion] — {cdesc} ({chp}/{cmhp} HP)")
            else:
                self._out(Tag.NPC, f"{cname} [companion] — {cdesc}")
        elif companion_mod.is_waiting(comp):
            cname = comp.get("name", "?") if comp else "?"
            self._out(Tag.SYSTEM, f"({cname} is waiting — this area won't accommodate them.)")

        # Live NPCs — only visible when not blind
        alive = [n for n in room.get("_npcs", []) if n.get("hp", 1) > 0]
        if alive and not blind:
            for npc, display_name in self.numbered_npcs(alive):
                self._out(Tag.NPC, f"{display_name} — {_short(npc)}")

        # Exits — handle plain string targets and door objects
        exits = room.get("exits", {})
        if exits:
            exit_parts = []
            for direction, dest in exits.items():
                if isinstance(dest, dict):
                    cond = dest.get("show_if")
                    if cond and not eval_exit_condition(cond, self._ctx):
                        continue
                    if dest.get("locked", False):
                        exit_parts.append(f"{direction} [locked]")
                    else:
                        exit_parts.append(direction)
                else:
                    exit_parts.append(direction)
            if exit_parts:
                self._out(Tag.EXIT, "Exits: " + ", ".join(exit_parts))
            else:
                self._out(Tag.EXIT, "There are no obvious exits.")
        else:
            self._out(Tag.EXIT, "There are no obvious exits.")

    def _look_at(self, target: str) -> None:
        """Detailed look at a named item (room or inventory) or NPC."""
        room = self._current_room()
        if not room:
            return
        if is_blind(self.player, room):
            self._out(Tag.SYSTEM, "It is too dark to make that out.")
            return

        # Items here, then carried. A full name beats part of a longer one.
        items = room.get("items", []) + self.player.inventory
        found = next((i for i in items if i.get("name", "").lower() == target), None) \
             or next((i for i in items if target in i.get("name", "").lower()), None)
        if found:
            self._blank()
            self._out(Tag.ITEM,      found["name"])
            self._out(Tag.ROOM_DESC, _long(found))
            self._item_stats(found)
            return

        # Check live NPCs in room
        alive = [n for n in room.get("_npcs", []) if n.get("hp", 1) > 0]
        for npc in alive:
            if target in npc.get("name", "").lower():
                self._blank()
                self._out(Tag.NPC,       npc["name"])
                self._out(Tag.ROOM_DESC, _long(npc))
                return

        # Check if it's a direction — describe the exit/door
        direction = DIRECTIONS.get(target)
        if direction:
            exits = room.get("exits", {})
            exit_val = exits.get(direction)
            # Conditional exit — invisible if show_if condition fails
            if isinstance(exit_val, dict):
                cond = exit_val.get("show_if")
                if cond:
                    if not eval_exit_condition(cond, self._ctx):
                        exit_val = None
            if exit_val is None:
                self._out(Tag.SYSTEM, f"There is nothing to the {direction}.")
            elif isinstance(exit_val, dict):
                locked  = exit_val.get("locked", False)
                desc    = exit_val.get("desc", "a door")
                lock_tag = exit_val.get("lock_tag", "")
                dest    = exit_val.get("to", "?")
                status  = "locked" if locked else "unlocked"
                self._out(Tag.DOOR, f"To the {direction}: {desc} [{status}].")
                if locked and lock_tag:
                    self._out(Tag.DOOR, f"  It requires a key tagged '{lock_tag}'.")
                on_look = exit_val.get("on_look", [])
                if on_look:
                    self._run_script(on_look)
            else:
                dest_room = self.world.prepare_room(exit_val, self.player)                             or self.world.get_room(exit_val)
                dest_name = dest_room.get("name", exit_val) if dest_room else exit_val
                self._out(Tag.EXIT, f"To the {direction}: {dest_name}.")
            return

        self._out(Tag.ERROR, f"You don't see '{target}' here.")

    def _item_stats(self, item: dict) -> None:
        """Emit stat and effect lines for an item based on its effects array."""
        slot = item.get("slot", "")
        if slot:
            self._out(Tag.STATS, f"  Slot: {slot}")
        for fx in item.get("effects", []):
            ftype = fx.get("type", "")
            if ftype == "stat_bonus":
                stat   = fx.get("stat", "")
                amount = int(fx.get("amount", 0))
                sign   = "+" if amount >= 0 else ""
                self._out(Tag.STATS, f"  {stat.replace('_',' ').title()}: {sign}{amount}")
            elif ftype == "on_hit":
                ability = fx.get("ability", "").replace("_", " ").title()
                chance  = int(fx.get("chance", 0) * 100)
                mag     = fx.get("magnitude", "")
                mag_str = f" ({mag} dmg/tick)" if str(ability).lower() == "bleed" and mag else ""
                self._out(Tag.STATS, f"  On hit: {ability}{mag_str} ({chance}% chance)")
            elif ftype == "on_use":
                heal = fx.get("heal", 0)
                if heal:
                    self._out(Tag.STATS, f"  Use: Restores {heal} HP")
        wtags = item.get("weapon_tags", [])
        atags = item.get("armor_tags",  [])
        if wtags:
            self._out(Tag.STATS, f"  Weapon type: {', '.join(wtags)}")
        if atags:
            self._out(Tag.STATS, f"  Armor type: {', '.join(atags)}")
        # Show visible item commands (hidden commands are intentionally omitted)
        visible_cmds = [
            c["verb"] for c in self._item_commands_for(item)
            if c.get("visible") and c.get("verb")
        ]
        if visible_cmds:
            self._out(Tag.STATS, f"  You can: {', '.join(visible_cmds)}")
