"""Going from room to room, what a room does on arrival, retrying a check, and door locks."""

from __future__ import annotations
import random

import engine.prestige as prestige_mod
from engine.msg import Tag
from engine.room_flags import RoomFlags
from engine.script import eval_exit_condition
from engine.commands.base import DIRECTIONS, command, Commands


class Moving(Commands):
    @command("go")
    def _cmd_go(self, verb: str, args: str) -> None:
        direction = DIRECTIONS.get(args.strip())
        if not direction:
            self._out(Tag.ERROR, "Go where? (e.g. 'go north')")
            return
        self._move(direction)

    @command(*DIRECTIONS)
    def _cmd_direction(self, verb: str, args: str) -> None:
        self._move(DIRECTIONS.get(verb))

    def _move(self, direction: str) -> None:
        room = self._current_room()
        exits = room.get("exits", {}) if room else {}
        exit_val = exits.get(direction)
        # Conditional exit — treat as non-existent if show_if condition fails
        if isinstance(exit_val, dict):
            cond = exit_val.get("show_if")
            if cond:
                if not eval_exit_condition(cond, self._ctx):
                    exit_val = None
        if not exit_val:
            self._out(Tag.ERROR, f"You can't go {direction} from here.")
            return
        # Resolve door object vs plain string
        if isinstance(exit_val, dict):
            door = exit_val
            dest_id = door.get("to", "")
            if door.get("locked", False):
                door_desc = door.get("desc", "the door")
                self._out(Tag.DOOR,
                          f"The way {direction} is locked. ({door_desc})")
                return
        else:
            door    = None
            dest_id = exit_val
        if not dest_id:
            self._out(Tag.ERROR, f"You can't go {direction} from here.")
            return
        # on_exit — fires in the source room before the player moves
        # Room-level hook first, then exit-dict hook
        src_room = self.world.prepare_room(self.player.room_id, self.player)
        if src_room:
            room_on_exit = src_room.get("on_exit", [])
            if room_on_exit:
                self._run_script(room_on_exit)
        if isinstance(exit_val, dict):
            on_exit = exit_val.get("on_exit", [])
            if on_exit:
                self._run_script(on_exit)
        if not self.player.is_alive or self.player.room_id != src_room["id"]:
            return   # on_exit felled the player (see _resolve_defeat) or took them elsewhere
        # prepare_room triggers zone loading if the destination is in an unloaded zone
        dest = self.world.prepare_room(dest_id, self.player)
        if not dest:
            self._out(Tag.ERROR, f"[Error: room '{dest_id}' not found. This is a bug.]")
            return
        self._out(Tag.MOVE, f"You head {direction}.")
        self._arrive(dest, exit_val.get("on_enter", []) if isinstance(exit_val, dict) else [])
        # Advance crafting commissions by 1 turn per room move
        self._tick_commissions(1)

    def _arrive(self, room: dict, exit_script: list[dict] = ()) -> None:
        """Everything that happens when the player enters a room, however they got there."""
        room_id = room["id"]
        self.player.room_id = room_id
        self.player.visited_rooms.add(room_id)
        # Auto-bind: entering a town room sets the player's respawn point
        if RoomFlags.has(room, RoomFlags.TOWN) and self.player.bind_room != room_id:
            self.player.bind_room = room_id
            self._out(Tag.SYSTEM,
                      f"You feel at home here. "
                      f"If you fall, you'll wake in {room.get('name', room_id)}.")
        self.world.evict_distant_zones(self.world.zone_for_room(room_id))
        self.do_look()
        self._check_hostile_npcs()
        if not self.player.is_alive:
            return   # felled on arrival: don't run this room's story
        # The room's on_enter, then the exit's. Either may send the player on to another
        # room, which has then been entered in full; this one is behind them.
        self._run_room_on_enter(room)
        if exit_script and self.player.room_id == room_id:
            self._run_script(exit_script)
        if self.player.room_id == room_id:
            self._update_companion_location(room)

    def _on_look_room(self) -> None:
        """Handler for Event.LOOK_ROOM: a script has put the player in another room."""
        room = self.world.prepare_room(self.player.room_id, self.player)
        if room:
            self._arrive(room)

    def _run_room_on_enter(self, room: dict) -> None:
        """Execute the room's on_enter script block, if any.
        Also checks prestige-based hostile-on-sight for NPCs in the room."""
        on_enter = room.get("on_enter", [])
        if on_enter:
            self._run_script(on_enter)
            if self.player.room_id != room["id"]:
                return
        # Prestige: turn peaceful NPCs hostile if threshold crossed
        for npc in room.get("_npcs", []):
            if npc.get("hp", 1) <= 0:
                continue
            if npc.get("hostile"):
                continue   # already hostile
            if prestige_mod.hostile_on_sight(npc, self.player):
                npc["hostile"] = True
                self._out(Tag.COMBAT_RECV,
                          f"{npc['name']} eyes you with recognition — and draws a weapon.")

    @command("attempt", "try")
    def _cmd_attempt(self, verb: str, args: str) -> None:
        """attempt / try  — Re-run the current room's on_enter script.

        Useful for retrying failed skill checks (perception, athletics, stealth,
        etc.) without leaving and re-entering the room.  The script runs in full
        — any one-time if_not_flag guards still prevent already-completed events
        from triggering again; only checks whose flag was NOT set (i.e. ones
        that failed or haven't been attempted yet) will fire.
        """
        room = self.world.prepare_room(self.player.room_id, self.player)
        if not room:
            self._out(Tag.ERROR, "You can't attempt anything here.")
            return
        on_enter = room.get("on_enter", [])
        if not on_enter:
            self._out(Tag.SYSTEM, "There is nothing obvious to attempt here.")
            return
        self._out(Tag.SYSTEM, "You try again.")
        self._run_room_on_enter(room)

    def _apply_room_effects(self) -> None:
        """Applies passive room flag effects after each command that takes time."""
        room = self._current_room()
        if not room:
            return
        if RoomFlags.has(room, RoomFlags.HEALING):
            healed = self.player.heal(room.get("heal_rate", 5))
            if healed:
                self._out(Tag.SYSTEM, f"The air soothes your wounds. (+{healed} HP)")
        if RoomFlags.has(room, RoomFlags.HAZARD):
            # Passive hazard damage — bypassed if player has an exemption flag
            exempt_flag = room.get("hazard_exempt_flag", "")
            if exempt_flag and exempt_flag in self.player.flags:
                return
            chance = room.get("hazard_chance", 1.0)
            if chance < 1.0 and random.random() >= chance:
                return
            dmg = room.get("hazard_damage", 2)
            self.player.hurt(dmg)
            msg = room.get("hazard_message", "The environment bites at you.")
            self._out(Tag.COMBAT_RECV, f"{msg} (-{dmg} HP)")

    def _find_door_exit(self, direction: str) -> "tuple[dict, str] | tuple[None, None]":
        """Return (door_dict, dest_id) for a direction, or (None, None).
        Only returns a result when the exit is a door object (has lock_tag)."""
        room = self._current_room()
        if not room:
            return None, None
        exit_val = room.get("exits", {}).get(direction)
        if isinstance(exit_val, dict) and "lock_tag" in exit_val:
            return exit_val, exit_val.get("to", "")
        return None, None

    def _key_for_lock(self, lock_tag: str) -> "dict | None":
        """Return the first inventory item whose tags include lock_tag, or None."""
        for item in self.player.inventory:
            if lock_tag in item.get("tags", []):
                return item
        return None

    @command("unlock")
    def _cmd_unlock(self, verb: str, args: str) -> None:
        direction = args.strip().lower() or "north"
        direction = DIRECTIONS.get(direction, direction)
        door, dest_id = self._find_door_exit(direction)
        if not door:
            self._out(Tag.DOOR, f"There's no lockable door to the {direction}.")
            return
        if not door.get("locked", False):
            self._out(Tag.DOOR, "That door is already unlocked.")
            return
        lock_tag = door.get("lock_tag", "")
        key = self._key_for_lock(lock_tag)
        if not key:
            self._out(Tag.DOOR,
                      f"You don't have the right key. (lock: {lock_tag})")
            return
        door["locked"] = False
        # Also unlock the matching exit in the destination room (two-way unlock)
        dest_room = self.world.load_room(dest_id)
        if dest_room:
            for ex_val in dest_room.get("exits", {}).values():
                if isinstance(ex_val, dict) and ex_val.get("lock_tag") == lock_tag:
                    ex_val["locked"] = False
        self._out(Tag.DOOR,
                  f"You unlock the door to the {direction} with your {key['name']}.")
        if key.get("consumable_key", False):
            msg = key.get("consumable_key_msg", f"The {key['name']} crumbles after use.")
            self._out(Tag.SYSTEM, msg)
            self.player.remove_item(key)
        on_unlock = door.get("on_unlock", [])
        if on_unlock:
            self._run_script(on_unlock)

    @command("lock")
    def _cmd_lock(self, verb: str, args: str) -> None:
        direction = args.strip().lower() or "north"
        direction = DIRECTIONS.get(direction, direction)
        door, dest_id = self._find_door_exit(direction)
        if not door:
            self._out(Tag.DOOR, f"There's no lockable door to the {direction}.")
            return
        if door.get("locked", False):
            self._out(Tag.DOOR, "That door is already locked.")
            return
        lock_tag = door.get("lock_tag", "")
        key = self._key_for_lock(lock_tag)
        if not key:
            self._out(Tag.DOOR, f"You don't have the right key.")
            return
        door["locked"] = True
        dest_room = self.world.load_room(dest_id)
        if dest_room:
            for ex_val in dest_room.get("exits", {}).values():
                if isinstance(ex_val, dict) and ex_val.get("lock_tag") == lock_tag:
                    ex_val["locked"] = True
        self._out(Tag.DOOR, f"You lock the door to the {direction}.")
        on_lock = door.get("on_lock", [])
        if on_lock:
            self._run_script(on_lock)
