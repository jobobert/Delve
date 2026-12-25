"""Ops that change the world around the player: exits, light, people, companions, processes."""

from __future__ import annotations

import engine.companion as companions
import engine.log as log
from engine.events import Event
from engine.msg import Tag
from engine.ops import op
from engine.player import effective_light


# ── Exits ─────────────────────────────────────────────────────────────────────

@op("unlock_exit")
def unlock_exit(run, room_id="", direction=""):
    run.world.set_exit_locked(room_id, direction, False)


@op("lock_exit")
def lock_exit(run, room_id="", direction=""):
    run.world.set_exit_locked(room_id, direction, True)


# ── Light ─────────────────────────────────────────────────────────────────────

@op("set_room_light")
def set_room_light(run, room_id="current", value=10):
    """0 is pitch dark, 10 full light. Lasts for good."""
    run.world.set_room_light(run.room_id(room_id), int(value))


@op("adjust_light")
def adjust_light(run, amount=0):
    """Only the player's room, and only until its zone is next loaded."""
    room = run.world.prepare_room(run.player.room_id, run.player)
    if room is not None:
        old = int(room.get("light", 10))
        room["light"] = max(0, min(10, old + int(amount)))
        log.debug("light", "adjust_light",
                  room_id=run.player.room_id, old=old, new=room["light"])


@op("if_light")
def if_light(run, max=10):
    """The room's light, with what the player carries, is at most this."""
    room = run.world.prepare_room(run.player.room_id, run.player)
    return (effective_light(run.player, room) if room else 10) <= int(max)


# ── People ────────────────────────────────────────────────────────────────────

@op("spawn_npc")
def spawn_npc(run, npc_id="", room_id="current"):
    if npc_id:
        run.world.spawn_npc_in_room(npc_id, run.room_id(room_id))


@op("move_npc")
def move_npc(run, npc_id="", to_room=""):
    """Find a living NPC anywhere in the world and move it for good."""
    run.world.move_npc(npc_id, to_room)


@op("teleport_player")
def teleport_player(run, room_id="", message=""):
    """Move the player. The new room is shown and its on_enter runs."""
    if message:
        run.emit(Tag.SYSTEM, message)
    world, player = run.world, run.player
    if not world.prepare_room(room_id, player):
        run.emit(Tag.ERROR, f"[teleport_player: room '{room_id}' not found]")
        return
    player.room_id = room_id
    player.visited_rooms.add(room_id)
    world.evict_distant_zones(world.zone_for_room(room_id))
    run.ctx.bus.emit(Event.LOOK_ROOM)   # CommandProcessor does the rest


@op("give_companion")
def give_companion(run, companion_id=""):
    companion = companions.create_active(companion_id)
    if companion:
        run.player.companion = companion
        run.emit(Tag.SYSTEM, companion.get("_def", {}).get(
            "join_message", f"{companion['name']} joins you as a companion."))
    else:
        run.emit(Tag.ERROR, f"[Script error: companion '{companion_id}' not found]")


@op("dismiss_companion")
def dismiss_companion(run, message=""):
    if run.player.companion:
        if message:
            run.emit(Tag.SYSTEM, message)
        run.player.companion = None


# ── World processes (engine/processes.py) ─────────────────────────────────────
# ctx.processes is None when a script runs outside a game.

@op("process_start")
def process_start(run, process_id=""):
    """Start, or go on with, a process."""
    if process_id and run.ctx.processes is not None:
        run.ctx.processes.start(process_id)


@op("process_stop")
def process_stop(run, process_id=""):
    """Stop a process and set its count back to the beginning."""
    if process_id and run.ctx.processes is not None:
        run.ctx.processes.stop(process_id)


@op("process_pause")
def process_pause(run, process_id=""):
    """Stop a process where it is."""
    if process_id and run.ctx.processes is not None:
        run.ctx.processes.pause(process_id)
