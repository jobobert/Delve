"""The command loop: takes what the player typed, runs the command, moves time on."""

from __future__ import annotations
from typing import Callable

import engine.saves as saves
import engine.world_config as _wc
from engine.combat import CombatSession
from engine.defeat import handle_defeat
from engine.events import Event, EventBus
from engine.msg import Tag
from engine.player import Player
from engine.processes import ProcessManager
from engine.quests import QuestTracker
from engine.script import GameContext
from engine.world import World
from engine.commands.base import VERBS
from engine.commands.character import Character
from engine.commands.crafting import Crafting
from engine.commands.fighting import Fighting
from engine.commands.items import Items
from engine.commands.looking import Looking
from engine.commands.mapping import Mapping
from engine.commands.moving import Moving
from engine.commands.people import People
from engine.commands.system import System
from engine.commands.trading import Trading


class CommandProcessor(Looking, Moving, Fighting, Items, People, Character, Trading,
                       Crafting, Mapping, System):
    def __init__(self, world: World, player: Player, bus: EventBus,
                 input_fn=None):
        self.world    = world
        self.player   = player
        self.bus      = bus
        self._input_fn = input_fn
        self._combat: CombatSession | None = None
        self._quit_requested = False
        self._defeats        = 0   # counts _resolve_defeat, so chained commands can stop

        self._problems_told  = 0   # how many of the world's unreadable files were reported

        # Build GameContext for scripts/dialogues/quests
        self._quests    = QuestTracker(player)
        self._processes = ProcessManager(player.name)
        self._ctx       = GameContext(player=player, world=world, bus=bus,
                                      quests=self._quests, processes=self._processes)

        # Teleport handler: scripts emit LOOK_ROOM after updating player.room_id
        bus.subscribe(Event.LOOK_ROOM, self._on_look_room)

        self._commands: dict[str, Callable] = {
            verb: getattr(self, entry.method) for verb, entry in VERBS.items()}

    @property
    def quit_requested(self) -> bool:
        return self._quit_requested

    def close(self) -> None:
        """Stop listening to the bus. Call before replacing this processor."""
        self.bus.unsubscribe(Event.LOOK_ROOM, self._on_look_room)

    def save_game(self) -> None:
        """Store the character and everything they changed in the world, together."""
        self.world.save_all_zone_state()
        self._processes.save_state()
        self.player.save()

    def _report_problems(self) -> None:
        """Tell the player about saves and world files that couldn't be read."""
        found = self.world.content.problems
        for text in saves.store.take_problems() + found[self._problems_told:]:
            self._out(Tag.ERROR, text)
        self._problems_told = len(found)

    def on_session_start(self, new_player: bool = False) -> None:
        """Call once after the processor is ready. Shows the starting room and,
        for brand-new players, fires the start room's on_enter script."""
        self.do_look()
        self._report_problems()
        if new_player:
            room = self.world.prepare_room(self.player.room_id, self.player)
            if room:
                self._run_room_on_enter(room)
        self._resolve_defeat()

    def process(self, raw: str) -> None:
        raw = raw.strip()
        if not raw:
            return
        # Semicolon chaining — split before alias expansion so macros work
        if ';' in raw:
            defeats = self._defeats
            for part in raw.split(';'):
                part = part.strip()
                if part:
                    self.process(part)
                if self._defeats != defeats:
                    break   # woke up elsewhere — the rest no longer applies
            return
        parts = raw.lower().split(None, 1)
        verb  = parts[0]
        args  = parts[1] if len(parts) > 1 else ""

        # Expand player-defined aliases before dispatch
        expansion = self.player.aliases.get(verb)
        if expansion:
            expanded = (expansion + " " + args).strip() if args else expansion
            exp_parts = expanded.split(None, 1)
            verb  = exp_parts[0]
            args  = exp_parts[1] if len(exp_parts) > 1 else ""
        # Reading something, or a word the game doesn't know, takes no time: room
        # effects, status effects and world processes only move on when the player acts.
        takes_time = verb not in VERBS or VERBS[verb].takes_time
        handler = self._commands.get(verb)
        if handler:
            handler(verb, args)
        elif not self._try_item_command(verb, args):
            self._out(Tag.ERROR, f"Unknown command '{raw}'. Type 'help' for a list.")
            takes_time = False
        self._report_problems()
        # Before room effects: a healing room must not undo a defeat.
        if self._resolve_defeat():
            return
        if takes_time:
            self._apply_room_effects()
            self._tick_status_effects()
            self._tick_temp_stats()
            self._apply_status_damage()
            self._tick_npc_combat()
            self._processes.tick(self._ctx)
        self._resolve_defeat()

    def _resolve_defeat(self) -> bool:
        """Wake a player who is at 0 HP. Returns True if there was a defeat to handle."""
        if self.player.is_alive:
            return False
        self._defeats += 1
        self._combat = None
        handle_defeat(self._ctx)
        room = self._current_room()
        if room:
            self._update_companion_location(room)
        self.bus.emit(Event.PLAYER_DIED)   # frontends show the notice and look
        if _wc.DEFEAT["script"]:
            self._run_script(_wc.DEFEAT["script"])
        return True

    def _tick_status_effects(self) -> None:
        """Decrement turn-based status effects; remove expired ones.

        Duration -1 is a sentinel for permanent effects (applied via apply_status
        with no turns value). These are only removed by a clear_status script op.
        """
        expired = []
        for effect, turns in list(self.player.status_effects.items()):
            if turns == -1:
                continue   # permanent until cleared by script
            turns -= 1
            if turns <= 0:
                expired.append(effect)
            else:
                self.player.status_effects[effect] = turns
        for eff in expired:
            del self.player.status_effects[eff]
            se_def = _wc.get_status_effect(eff)
            msg = se_def["expiry_msg"] if se_def else f"The {eff} condition ends."
            self._out(Tag.SYSTEM, msg)

    def _tick_temp_stats(self) -> None:
        """Decrement timed stat buffs from the temp_stat op; drop expired ones.

        Duration -1 is a sentinel for a buff that lasts until something else clears
        it (death, rest) rather than ticking out on its own.
        """
        if not self.player.temp_stats:
            return
        remaining = []
        expired   = []
        for buff in self.player.temp_stats:
            turns = int(buff.get("turns", 0))
            if turns == -1:
                remaining.append(buff)
                continue
            turns -= 1
            if turns <= 0:
                expired.append(buff)
            else:
                buff["turns"] = turns
                remaining.append(buff)
        self.player.temp_stats = remaining
        for buff in expired:
            stat = str(buff.get("stat", "")).replace("_", " ")
            self._out(Tag.SYSTEM, f"Your {stat} boost fades.")
        # Losing a max_hp buff must not leave the player above their new maximum.
        if expired and self.player.hp > self.player.effective_max_hp:
            self.player.hp = self.player.effective_max_hp

    def _apply_status_damage(self) -> None:
        """Apply per-move damage from active status effects (damage_per_move > 0)."""
        for se_def in _wc.STATUS_EFFECTS:
            dmg = se_def.get("damage_per_move", 0)
            if dmg <= 0:
                continue
            if se_def["id"] not in self.player.status_effects:
                continue
            self.player.hurt(dmg)
            self._out(Tag.COMBAT_RECV,
                      f"{se_def['label']} damages you. "
                      f"(-{dmg} HP — {self.player.hp}/{self.player.effective_max_hp})")
