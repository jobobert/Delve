"""
content.py — Everything the files of one world define.

This is the only engine module that knows how a world folder is laid out and reads it:

  <world>/config.toml                    settings, see world_config.py
  <world>/<zone>/zone.toml               display name
  <world>/<zone>/*.toml                  [[room]] [[item]] [[npc]], in any files
  <world>/<zone>/processes.toml          [[process]]
  <world>/<zone>/quests/<id>.toml        one quest each
  <world>/<zone>/dialogues/<npc_id>.toml
  <world>/<zone>/companions/<id>.toml
  <world>/<zone>/crafting/*.toml         [[commission]]
  <world>/<zone>/styles/*.toml           [[style]]

world_config.init() calls use(world_path), which makes `current` the world being played.
Other modules ask `content.current` for what they need: `content.current.quests["id"]`.
Each kind is read the first time it is asked for. use() starts afresh, so calling it
again picks up edited files.

Zones are read in alphabetical order. When two files define the same ID the first wins;
tools/validate.py reports the second.

A mistake in a file is skipped and listed in `problems`, so a slip doesn't stop the game
but doesn't go unnoticed either.

What is in here never changes during play. The live world, with everything the player did
to it, is engine/world.py.
"""

from __future__ import annotations
from dataclasses import dataclass, field
from functools import cached_property
from pathlib import Path
from typing import Iterator

import engine.log as log
from engine.toml_io import load as toml_load

_NOT_ZONES = {"zone_state", "players", "__pycache__"}


@dataclass
class Zone:
    """One zone, without its rooms: those are read when the player comes near."""
    id:       str
    folder:   Path
    name:     str                  = ""
    room_ids: list[str]            = field(default_factory=list)
    names:    dict[str, str]       = field(default_factory=dict)   # {room_id: room name}
    spawns:   dict[str, list[str]] = field(default_factory=dict)   # {room_id: NPC ids}


def zone_dirs(world_path: Path) -> list[Path]:
    """The zone folders of a world, in reading order."""
    if not world_path.is_dir():
        return []
    return sorted(p for p in world_path.iterdir() if p.is_dir() and p.name not in _NOT_ZONES)


def spawn_ids(room: dict) -> list[str]:
    """IDs of the creatures the world files place in a room."""
    ids = [s if isinstance(s, str) else s.get("id") for s in room.get("spawns", [])]
    return [i for i in ids if i]


class Content:
    def __init__(self, world_path: Path):
        self.path = world_path
        self.problems: list[str] = []     # what report() was told
        self._dialogue_files: dict[Path, dict | None] = {}

    # ── Reading files ─────────────────────────────────────────────────────────

    def read(self, path: Path) -> dict | None:
        """One file's data, without anything that couldn't be understood, which is
        reported. None if the file can't be read at all."""
        name = path.relative_to(self.path).as_posix()
        mistakes: list[str] = []
        try:
            data = toml_load(path, mistakes)
        except FileNotFoundError:
            self.report(f"World file {name} is missing.")
            return None
        except (OSError, UnicodeDecodeError) as e:
            self.report(f"World file {name} can't be read: {e}")
            return None
        for mistake in mistakes:
            self.report(f"World file {name}, {mistake}")
        return data

    def report(self, problem: str) -> None:
        """Note something wrong with the world files. The player is told once."""
        if problem not in self.problems:
            log.warn("content", problem)
            self.problems.append(problem)

    def files(self, folder: str = "") -> Iterator[tuple[str, Path, dict]]:
        """(zone_id, path, data) of every readable file directly in each zone, or in the
        given folder of each zone: files("quests")."""
        for zone in zone_dirs(self.path):
            for path in sorted((zone / folder).glob("*.toml")):
                data = self.read(path)
                if data is not None:
                    yield zone.name, path, data

    def _by_id(self, folder: str, key: str) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for _, _, data in self.files(folder):
            _add(found, data.get(key, []))
        return found

    @cached_property
    def config(self) -> dict | None:
        """config.toml, for world_config. None if the world has none."""
        path = self.path / "config.toml"
        return self.read(path) if path.exists() else None

    # ── Rooms, items, NPCs, processes ─────────────────────────────────────────

    @cached_property
    def _basics(self) -> dict:
        """Everything in the files directly in the zone folders, read in one pass."""
        items: dict[str, dict] = {}
        npcs:  dict[str, dict] = {}
        processes: dict[str, dict] = {}
        zones: dict[str, Zone] = {}
        names: dict[str, str] = {}
        start = ""
        for zone_id, path, data in self.files():
            _add(items, data.get("item", []))
            _add(npcs, data.get("npc", []))
            if path.name == "processes.toml":
                _add(processes, data.get("process", []))
            if path.name == "zone.toml":
                names[zone_id] = data.get("name", "")
            if "room" in data:
                zone = zones.setdefault(zone_id, Zone(zone_id, path.parent))
                for room in data["room"]:
                    if room.get("id"):
                        zone.room_ids.append(room["id"])
                        zone.names[room["id"]] = room.get("name", "?")
                        zone.spawns[room["id"]] = spawn_ids(room)
                        if room.get("start") and not start:
                            start = room["id"]
        for zone in zones.values():
            zone.name = names.get(zone.id) or zone.id.replace("_", " ").title()
        return {"items": items, "npcs": npcs, "processes": processes, "zones": zones,
                "start": start}

    @property
    def items(self) -> dict[str, dict]:
        return self._basics["items"]

    @property
    def npcs(self) -> dict[str, dict]:
        return self._basics["npcs"]

    @property
    def processes(self) -> dict[str, dict]:
        return self._basics["processes"]

    @property
    def zones(self) -> dict[str, Zone]:
        """The zones that have rooms."""
        return self._basics["zones"]

    @property
    def start_room(self) -> str:
        return self._basics["start"]

    def read_rooms(self, zone_id: str) -> list[dict]:
        """A fresh copy of a zone's rooms, straight from its files."""
        rooms: list[dict] = []
        for path in sorted(self.zones[zone_id].folder.glob("*.toml")):
            rooms.extend((self.read(path) or {}).get("room", []))
        return rooms

    # ── The rest ──────────────────────────────────────────────────────────────

    @cached_property
    def quests(self) -> dict[str, dict]:
        found: dict[str, dict] = {}
        for _, _, data in self.files("quests"):
            _add(found, [data])
        return found

    @cached_property
    def styles(self) -> dict[str, dict]:
        return self._by_id("styles", "style")

    @cached_property
    def companions(self) -> dict[str, dict]:
        """Named after their file, as dialogues are."""
        found: dict[str, dict] = {}
        for _, path, data in self.files("companions"):
            found.setdefault(path.stem, data)
        return found

    @cached_property
    def commissions(self) -> dict[str, list[dict]]:
        """{npc_id: what that crafter makes}, each with its zone in `_zone`."""
        found: dict[str, list[dict]] = {}
        for zone_id, _, data in self.files("crafting"):
            for commission in data.get("commission", []):
                if commission.get("npc_id"):
                    found.setdefault(commission["npc_id"], []).append(
                        {**commission, "_zone": zone_id})
        return found

    @cached_property
    def _dialogue_paths(self) -> dict[str, Path]:
        found: dict[str, Path] = {}
        for zone in zone_dirs(self.path):
            for path in sorted((zone / "dialogues").glob("*.toml")):
                found.setdefault(path.stem, path)
        return found

    def dialogue(self, npc_id: str) -> dict | None:
        """{node_id: node} of an NPC's own dialogue, with each node's responses in it."""
        path = self._dialogue_paths.get(npc_id)
        return self._dialogue_nodes(path) if path else None

    def dialogue_file(self, relative_path: str) -> dict | None:
        """The same for a file anywhere in the world folder (an NPC's `dialogue_file`)."""
        return self._dialogue_nodes(self.path / relative_path)

    def _dialogue_nodes(self, path: Path) -> dict | None:
        if path not in self._dialogue_files:
            data  = self.read(path)
            nodes = None
            if data is not None:
                nodes = {n["id"]: n for n in data.get("node", []) if n.get("id")}
                for response in data.get("response", []):
                    if response.get("node") in nodes:
                        nodes[response["node"]].setdefault("response", []).append(response)
            self._dialogue_files[path] = nodes
        return self._dialogue_files[path]

    def script_ops(self, relative_path: str) -> list[dict]:
        """The ops of a script file, read each time so that edits show at once."""
        data = self.read(self.path / relative_path) or {}
        return data.get("ops", data.get("script", []))


def _add(found: dict[str, dict], records: list[dict]) -> None:
    for record in records:
        if record.get("id"):
            found.setdefault(record["id"], record)


# ── The world being played ────────────────────────────────────────────────────

current = Content(Path(__file__).parent / "no_world_yet")


def use(world_path: Path) -> Content:
    """Make world_path the world being played, reading its files afresh."""
    global current
    current = Content(world_path)
    return current
