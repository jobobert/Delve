"""Ops that give, take, place and change items."""

from __future__ import annotations
import random

from engine.msg import Tag
from engine.ops import op


@op("give_item")
def give_item(run, item_id=""):
    item = run.world.spawn_item(item_id)
    if item:
        run.player.add_item(item)
        run.emit(Tag.ITEM, f"  You receive: {item['name']}")


@op("take_item")
def take_item(run, item_id=""):
    """Take one, a spare before one the player is wearing."""
    held = [i for i in run.player.inventory if i.get("id") == item_id]
    if held:
        run.player.remove_item(min(held, key=run.player.is_equipped))


@op("spawn_item")
def spawn_item(run, item_id=""):
    """Put an item in the player's room."""
    item = run.world.spawn_item(item_id)
    if not item:
        return
    room = run.world.get_room(run.player.room_id)
    if room is not None and isinstance(room.get("items"), list):
        room["items"].append(item)
        run.emit(Tag.ITEM, f"  A {item.get('name', item_id)} falls to the ground.")
    else:
        run.player.inventory.append(item)


@op("spawn_item_random")
def spawn_item_random(run, items=()):
    """Put one of these items, picked at random, in the player's room."""
    if items:
        spawn_item(run, random.choice(items))


@op("move_item")
def move_item(run, item_id="", to_room="", from_room="current"):
    """Move one item lying in a room to another room."""
    world, player = run.world, run.player
    source = world.prepare_room(run.room_id(from_room), player)
    target = world.prepare_room(run.room_id(to_room), player)
    if source and target:
        for item in source["items"]:
            if item.get("id") == item_id:
                source["items"].remove(item)
                target["items"].append(item)
                break


# ── Lasting changes to one item the player has ────────────────────────────────
# Say which with slot = "weapon" (what is worn there) or item_id = "...".
# stat: attack, defense, max_hp or carry_capacity.

def _bonus(run, stat: str, slot: str, item_id: str) -> dict:
    """The item's stat_bonus effect for that stat, added if it has none."""
    if slot:
        item = run.player.equipped.get(slot)
    else:
        item = next((i for i in run.player.inventory if item_id and i.get("id") == item_id), None)
    if not item or not stat:
        return {}
    effects = item.setdefault("effects", [])
    for effect in effects:
        if effect.get("type") == "stat_bonus" and effect.get("stat") == stat:
            return effect
    effects.append({"type": "stat_bonus", "stat": stat, "amount": 0})
    return effects[-1]


@op("adjust_item_stat")
def adjust_item_stat(run, stat="", amount=0, slot="", item_id=""):
    bonus = _bonus(run, stat, slot, item_id)
    bonus["amount"] = int(bonus.get("amount", 0)) + int(amount)


@op("set_item_stat")
def set_item_stat(run, stat="", value=0, slot="", item_id=""):
    _bonus(run, stat, slot, item_id)["amount"] = int(value)
