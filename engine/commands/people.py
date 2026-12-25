"""Talking, and companions."""

from __future__ import annotations
import engine.companion as companion_mod
import engine.dialogue as dialogue_mod
from engine.msg import Tag
from engine.commands.base import command, Commands


class People(Commands):
    @command("talk")
    def _cmd_talk(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Talk to whom?")
            return
        target = args.lower()
        npc = self._resolve_npc(target)
        if not npc:
            self._out(Tag.ERROR, f"There is no '{args}' here.")
            return
        # Use branching dialogue engine if a tree exists; fall back to plain string
        dialogue_mod.run_inline(npc, self.player, self._quests, self._ctx, self.bus,
                                   input_fn=self._input_fn)

    @command("companion", takes_time=False)
    def _cmd_companion(self, verb: str, args: str) -> None:
        """companion — Show current companion status."""
        comp = self.player.companion
        self._blank()
        if not comp:
            self._out(Tag.SYSTEM, "  You have no companion at the moment.")
            self._blank()
            return

        cdef   = comp.get("_def", {})
        cname  = comp.get("name", "?")
        ctype  = cdef.get("type", "narrative")
        status = comp.get("status", "unknown")

        self._out(Tag.NPC,    f"  {cname}")
        self._out(Tag.SYSTEM, f"  Type:   {ctype.capitalize()}")
        self._out(Tag.SYSTEM, f"  Status: {status.capitalize()}")

        if ctype == "combat":
            chp  = comp.get("hp", 0)
            cmhp = cdef.get("max_hp", chp)
            self._out(Tag.STATS, f"  HP:     {chp}/{cmhp}")
            if status == "downed":
                self._out(Tag.ERROR, "  Downed — rest at an inn to recover them.")

        if ctype in ("utility", "combat"):
            carry = int(cdef.get("carry_bonus", 0))
            if carry:
                self._out(Tag.STATS, f"  Carry bonus: +{carry} stones")

        if status == "waiting":
            self._out(Tag.SYSTEM, f"  Waiting at: {comp.get('waiting_room', '?')}")

        self._out(Tag.SYSTEM, "  (Type 'dismiss' to part ways.)")
        self._blank()

    @command("dismiss")
    def _cmd_dismiss(self, verb: str, args: str) -> None:
        """dismiss — Part ways with your companion."""
        comp = self.player.companion
        if not comp:
            self._out(Tag.ERROR, "You have no companion to dismiss.")
            return
        cname = comp.get("name", "your companion")
        comp["status"] = "dismissed"
        self.player.companion = None
        self._out(Tag.SYSTEM,
                  f"You part ways with {cname}. You can find them again where you first met.")

    @command("recall")
    def _cmd_recall(self, verb: str, args: str) -> None:
        """recall — Recall a waiting companion to active (if in a compatible room)."""
        comp = self.player.companion
        if not comp:
            self._out(Tag.ERROR, "You have no companion.")
            return
        room = self._current_room()
        if companion_mod.is_active(comp):
            self._out(Tag.SYSTEM, f"{comp.get('name','?')} is already with you.")
            return
        if comp.get("status") == "downed":
            self._out(Tag.ERROR,
                      f"{comp.get('name','?')} is downed. Rest at an inn first.")
            return
        if companion_mod.can_enter_room(comp, room):
            comp["status"]       = "active"
            comp["waiting_room"] = ""
            cdef = comp.get("_def", {})
            self._out(Tag.SYSTEM, cdef.get("rejoin_message",
                                           f"{comp.get('name','?')} rejoins you."))
        else:
            self._out(Tag.ERROR,
                      f"{comp.get('name','?')} cannot enter this area. "
                      f"Lead them somewhere they can follow first.")

    def _update_companion_location(self, dest_room: dict) -> None:
        """
        Called after every move. Checks if the companion can follow into
        the new room or must wait at the previous room.
        """
        comp = self.player.companion
        if not comp:
            return
        ctype = companion_mod.companion_type(comp)
        if ctype == "narrative":
            return   # narrative companions don't physically block

        status = comp.get("status", "")

        if status == "active":
            if not companion_mod.can_enter_room(comp, dest_room):
                # Companion stays behind
                comp["status"]       = "waiting"
                comp["waiting_room"] = dest_room.get("id", self.player.room_id)
                cdef     = comp.get("_def", {})
                wait_msg = cdef.get("wait_message",
                                    f"{comp['name']} can't follow here — they wait for you.")
                self._out(Tag.SYSTEM, wait_msg)
            # else: companion enters with player, no message needed

        elif status == "waiting":
            # Check if player has returned to the room the companion is waiting in
            # OR a room the companion can reach (any room they're allowed into)
            waiting_at = comp.get("waiting_room", "")
            if companion_mod.can_enter_room(comp, dest_room):
                # Companion can be here — rejoin if they were waiting nearby
                comp["status"]       = "active"
                comp["waiting_room"] = ""
                cdef      = comp.get("_def", {})
                rejoin_msg = cdef.get("rejoin_message",
                                      f"{comp['name']} falls back into step with you.")
                self._out(Tag.SYSTEM, rejoin_msg)

    def _companion_rest_recovery(self) -> None:
        """Call after inn rest. Recovers downed companions."""
        comp = self.player.companion
        if companion_mod.rest_companion(comp):
            cname = comp.get("name", "your companion") if comp else "?"
            self._out(Tag.SYSTEM,
                      f"{cname} has recovered. They're ready to fight again.")
