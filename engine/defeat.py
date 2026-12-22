"""
engine/defeat.py — Opt-in defeat handling for worlds with a [defeat] config table.

Worlds without a [defeat] table never reach this module: combat, first strikes,
hazards and status effects keep their original behaviour.

With [defeat] set, every way of reaching 0 HP ends the same way: the player
wakes in their bind room (last `town` room entered, else the start room) and the
session continues. CommandProcessor._resolve_defeat() decides *when* to call
this; the function below only changes state, so frontends see one PLAYER_DIED
event after the player has already been moved and healed.
"""

from __future__ import annotations

from copy import deepcopy

import engine.world_config as wc
from engine.events import Event
from engine.msg import Msg, Tag


def _leave_gear(player, world, cfg: dict) -> None:
    """Move everything that isn't no_drop into a recoverable pile in this room."""
    equipped = [i for i in player.equipped.values() if i]
    in_inventory = {id(i) for i in player.inventory}
    # Equipped items normally also live in inventory; only add true strays.
    carried = player.inventory + [i for i in equipped if id(i) not in in_inventory]
    dropped = [deepcopy(i) for i in carried if not i.get("no_drop")]

    player.inventory = [i for i in player.inventory if i.get("no_drop")]
    player.equipped  = {
        slot: (item if item and item.get("no_drop") else None)
        for slot, item in player.equipped.items()
    }
    if dropped:
        world.drop_corpse(player.room_id, player.name, dropped, {},
                          keep=(cfg["gear"] == "kept"), label=cfg["gear_label"])


def _clear_conditions(player) -> None:
    """End timed effects and anything that would keep draining HP on waking.

    Permanent, harmless effects are left alone: they may be story state.
    """
    for effect, turns in list(player.status_effects.items()):
        definition = wc.get_status_effect(effect) or {}
        if turns != -1 or definition.get("damage_per_move", 0) > 0:
            del player.status_effects[effect]
    player.temp_stats = []


def handle_defeat(ctx) -> None:
    """Apply the world's [defeat] settings to ctx.player and wake them up."""
    cfg, player, world = wc.DEFEAT, ctx.player, ctx.world

    if cfg["message"]:
        ctx.bus.emit(Event.OUTPUT, Msg(Tag.COMBAT_DEATH, cfg["message"]))

    if cfg["gear"] != "carried":
        _leave_gear(player, world, cfg)
    if wc.USE_CURRENCY:
        player.gold = 0
    player.xp_debt = max(player.xp_debt, player.xp * cfg["xp_debt_percent"] // 100)
    _clear_conditions(player)

    dest_id = player.bind_room or world.start_room
    if dest_id and world.prepare_room(dest_id, player):
        player.room_id = dest_id
        player.visited_rooms.add(dest_id)
        zone = world.zone_for_room(dest_id)
        if zone:
            world.evict_distant_zones(zone)
    player.hp = player.max_hp
