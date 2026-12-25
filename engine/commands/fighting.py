"""attack, and creatures that attack first or keep attacking."""

from __future__ import annotations
import random

from engine.combat import CombatSession
from engine.harm import roll_hit, roll_opportunity
from engine.msg import Tag
from engine.room_flags import RoomFlags
from engine.commands.base import command, Commands


class Fighting(Commands):
    @command("attack", "kill")
    def _cmd_attack(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Attack whom?")
            return
        target = args.lower()
        room = self._current_room()

        # Check no_combat flag before anything else
        if RoomFlags.has(room, RoomFlags.NO_COMBAT):
            self._out(Tag.SYSTEM, "Combat is not permitted here.")
            return

        npc = self._resolve_npc(target)
        if not npc:
            self._out(Tag.ERROR, f"There is no '{args}' here to attack.")
            return
        # Start a new session if: no session, last session is done,
        # OR the target NPC changed (e.g. moved rooms between attacks)
        if (not self._combat
                or self._combat.done
                or self._combat.npc is not npc):
            self._combat = CombatSession(self.player, npc, self.bus, room, ctx=self._ctx)
        self._combat.player_attack()

    def _check_hostile_npcs(self) -> None:
        """On room entry: hostile NPCs growl a warning and land a free first strike."""
        room = self._current_room()
        if not room:
            return
        if RoomFlags.has(room, RoomFlags.NO_COMBAT) or RoomFlags.has(room, RoomFlags.SAFE_COMBAT):
            return
        hostile = [n for n in room.get("_npcs", [])
                   if n.get("hp", 1) > 0 and n.get("hostile", False)]
        for npc in hostile:
            dmg = roll_hit(npc.get("attack", 5), self.player.effective_defense)
            self._out(Tag.COMBAT_RECV,
                      f"{npc['name']} lunges at you before you can react!")
            self.player.hurt(dmg)
            self._out(Tag.COMBAT_RECV,
                      f"  ...for {dmg} damage. ({self.player.hp}/{self.player.effective_max_hp} HP)")
            if not self.player.is_alive:
                return   # _resolve_defeat takes over

    def _maybe_free_npc_attack(self, action: str = "distracted") -> None:
        """
        Give hostile NPCs in the room a chance at a free attack when the player
        is distracted (equipping, using an item, etc.).

        Chance based on NPC speed tag:
          slow  → 20%   (lumbering enemies can't exploit the opening)
          (none)→ 35%   (default)
          fast  → 50%   (quick enemies punish careless item use)

        Only triggers if there's an active combat session or live hostiles.
        """
        room = self._current_room()
        if not room:
            return
        alive_hostile = [
            n for n in room.get("_npcs", [])
            if n.get("hp", 0) > 0 and n.get("hostile", False)
        ]
        if not alive_hostile:
            return
        for npc in alive_hostile:
            tags = npc.get("tags", [])
            if "slow" in tags:
                chance = 0.20
            elif "fast" in tags:
                chance = 0.50
            else:
                chance = 0.35
            if random.random() < chance:
                dmg = roll_opportunity(npc.get("attack", 5), self.player.effective_defense)
                if dmg > 0:
                    self.player.hurt(dmg)
                    self._out(Tag.COMBAT_RECV,
                              f"{npc['name']} takes advantage while you're {action}! "
                              f"(-{dmg} HP)")
                    if not self.player.is_alive:
                        return   # _resolve_defeat takes over
                else:
                    self._out(Tag.SYSTEM,
                              f"{npc['name']} swipes at you while you're {action}, but misses.")

    def _tick_npc_combat(self) -> None:
        """Hostile NPCs with attacks_npcs=True deal tick damage to non-hostile NPCs
        in the same room each player action. Non-hostile NPCs are floored at 1 HP
        (they never die) — when reduced to 1 HP they flee the room. They respawn
        fresh when the zone is next loaded."""
        room = self._current_room()
        if not room:
            return
        npcs = room.get("_npcs", [])
        hostiles     = [n for n in npcs
                        if n.get("hostile") and n.get("attacks_npcs") and n.get("hp", 0) > 0]
        non_hostiles = [n for n in npcs
                        if not n.get("hostile") and n.get("hp", 0) > 1]
        if not hostiles or not non_hostiles:
            return
        fled = []
        for aggressor in hostiles:
            # One attack per hostile per tick — pick first available target
            target = next((t for t in non_hostiles if t not in fled), None)
            if target is None:
                break
            dmg = roll_hit(aggressor.get("attack", 2), target.get("defense", 1), -2, 3)
            target["hp"] = max(1, target["hp"] - dmg)
            self._out(Tag.COMBAT_HIT,
                f"{aggressor.get('name', 'the enemy')} attacks "
                f"{target.get('name', 'someone')} for {dmg} damage!")
            if target["hp"] <= 1:
                fled.append(target)
                self._out(Tag.COMBAT_RECV,
                    f"{target.get('name', 'someone')} flees from the fight!")
        for f in fled:
            self.world.npc_flees(room, f)
