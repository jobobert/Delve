"""
world.py — Zone-streaming world manager for Delve.

Memory model
────────────
The world is divided into zones, one TOML file per zone (data/rooms/*.toml).
Only the player's current zone plus its immediate neighbours are kept in RAM.
Zones load on demand and evict automatically when the player moves away.

Always in memory (tiny):
  _zone_index    {zone_id → ZoneMeta}   file path + set of room IDs
  _room_to_zone  {room_id → zone_id}    fast room→zone lookup
  items          {item_id → template}   global item templates
  npcs           {npc_id  → template}   global NPC templates

Loaded on demand:
  _loaded_zones  {zone_id → {room_id → room_dict}}

Door / exit format
──────────────────
Exits can be a plain room ID string, or a door object:
  { to = "room_id", locked = true, lock_tag = "tag", desc = "..." }

_exit_dest() normalises both forms to a bare room ID wherever exits are
iterated internally (adjacency checks, state persistence, etc.).

Live state persistence
──────────────────────
The world remembers what this character did to it: which creatures are where and how
hurt they are, what lies on the ground, which doors were locked or unlocked, and any
light level set by set_room_light. Unloading a zone keeps that in memory;
save_all_zone_state() hands it to engine/saves.py, which decides where it is stored.

Only differences from the world files are kept, so later edits to a world still reach
existing characters: a creature or item added to a room appears, one taken out goes.

NPC spawning
────────────
NPC instances are deepcopied from templates lazily on first room visit
(not at world load). This keeps startup instant regardless of world size.

Item filtering
──────────────
Items with respawn = false that the player has already picked up are
suppressed via player.looted_items (a set of "room_id:item_id" keys).
Items with respawn = true come back when their zone is next loaded.

Zone eviction policy
────────────────────
Keep current zone + all directly adjacent zones loaded. Evict everything
else. "Adjacent" means any zone that has a room reachable by a single exit
from any room in the current zone.
"""

from __future__ import annotations
import random
import time
from collections import Counter
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
import engine.log as log
import engine.saves as saves
from engine.toml_io import load as toml_load

# NPC fields that are normally scalar. If the TOML supplies a list for any of
# these, _resolve_random_fields() picks one element at random on each spawn.
# Fields that are intrinsically lists (tags, shop, give_accepts, kill_script,
# effects, on_hit) are intentionally excluded.
_RANDOM_FIELDS = frozenset({
    "name", "desc_short", "desc_long",
    "hp", "max_hp",
    "attack", "defense",
    "style", "style_prof",
    "xp_reward", "gold_reward",
})


def _resolve_random_fields(inst: dict) -> None:
    """Replace any list-valued scalar fields with a single random choice.

    Called on a freshly deepcopied NPC instance before it is added to a room.
    If an author writes e.g. ``max_hp = [18, 22, 28]``, each wolf that spawns
    will independently roll one of those values.
    """
    for field in _RANDOM_FIELDS:
        val = inst.get(field)
        if isinstance(val, list) and val:
            inst[field] = random.choice(val)


# ── Zone metadata (always in memory, one line per zone) ───────────────────────

@dataclass
class ZoneMeta:
    zone_id:    str
    folder:     Path              # data/<zone_id>/
    name:       str               = ""    # display name from zone.toml; falls back to zone_id
    room_files: list              = None   # .toml files containing [[room]] blocks
    room_ids:   set               = None
    spawns:     dict              = None   # {room_id: NPC ids placed there}
    loaded:     bool              = False

    def __post_init__(self):
        if not self.name:
            self.name = self.zone_id.replace("_", " ").title()
        if self.room_files is None: self.room_files = []
        if self.room_ids   is None: self.room_ids   = set()
        if self.spawns     is None: self.spawns     = {}


# ── Helpers ───────────────────────────────────────────────────────────────────

def _short(obj: dict) -> str:
    return obj.get("desc_short") or obj.get("description", "")

def _long(obj: dict) -> str:
    return obj.get("desc_long") or _short(obj)

def _exit_dest(exit_val) -> str:
    """Extract destination room_id from either a plain string or a door dict."""
    if isinstance(exit_val, dict):
        return exit_val.get("to", "")
    return exit_val or ""

def _spawn_ids(room: dict) -> list[str]:
    """IDs of the creatures the world files place in a room."""
    ids = [s if isinstance(s, str) else s.get("id") for s in room.get("spawns", [])]
    return [i for i in ids if i]

def _drop_removed(records: list[dict], then: list[str], now: list[str]) -> list[dict]:
    """Drop one record for each ID the world files placed here then but don't now."""
    gone, kept = Counter(then) - Counter(now), []
    for rec in records:
        if gone[rec.get("id", "")] > 0:
            gone[rec["id"]] -= 1
        else:
            kept.append(rec)
    return kept


def _records_from_folder(zone_folder, key: str) -> list:
    """
    Collect all [[key]] records from every .toml file in zone_folder.
    Only the top-level *.toml files are scanned here; subdirectory files
    (styles/, quests/, dialogues/) are handled by their own loaders.
    Returns (records, room_file_paths) where room_file_paths is only
    populated when key == "room".
    """
    records: list = []
    room_files: list = []
    for path in sorted(zone_folder.glob("*.toml")):
        try:
            data = toml_load(path)
        except Exception:
            continue
        if key in data:
            records.extend(data[key])
            if key == "room":
                room_files.append(path)
    return records, room_files



# ── World ─────────────────────────────────────────────────────────────────────

class World:
    def __init__(self, world_path: Path):
        self._world_path = world_path
        self._player     = None      # set by attach_player()

        # What this character changed, by zone. Read from the save when first needed;
        # zones named in _unsaved have changes the save doesn't have yet.
        self._zone_state: dict[str, dict] = {}
        self._unsaved:    set[str]        = set()

        # Global lightweight catalogues — always in memory
        self.items: dict[str, dict] = {}   # item templates
        self.npcs:  dict[str, dict] = {}   # npc templates

        # Zone index — tiny, always in memory
        self._zone_index:  dict[str, ZoneMeta]        = {}  # zone_id → meta
        self._room_to_zone: dict[str, str]             = {}  # room_id → zone_id

        # Live zone data — only loaded zones
        self._loaded_zones: dict[str, dict[str, dict]] = {}  # zone_id → {room_id → room}

        # Corpse dict: room_id → list of corpse dicts
        # Each corpse: {owner, items, expires_at}; expires_at None = never decays.
        self._corpses: dict[str, list[dict]] = {}
        self._build_index()

    def attach_player(self, player) -> None:
        """Make this the player's own copy of the world, as they last saved it.

        Raises saves.SaveError if the character belongs to a different world.
        """
        world_id = self._world_path.name
        if player.world_id and player.world_id != world_id:
            raise saves.SaveError(
                f"{player.name} belongs to another world ({player.world_id}).")
        player.world_id = world_id
        self._player = player
        for zone_id in list(self._loaded_zones):
            self._unload_zone(zone_id)
        self._zone_state.clear()
        self._unsaved.clear()
        player._resolve_items(self.items)
        self._corpses = saves.store.read_state(player.name, "_kept_gear")

    # ── Zone discovery ────────────────────────────────────────────────────────

    def _zone_dirs(self) -> list:
        """Return sorted zone folder Paths inside the world folder, skipping runtime dirs."""
        _SKIP = {"zone_state", "players"}
        return sorted(
            p for p in self._world_path.iterdir()
            if p.is_dir() and p.name not in _SKIP
        )

    # ── Index construction (startup — fast, no room data loaded) ─────────────

    def _build_index(self) -> None:
        """
        Scan all zone folders; build item/npc templates and zone index.

        Discovery order: zone folders sorted alphabetically (millhaven < training …).
        For items and NPCs, first definition of a given id wins — duplicates are
        silently ignored here (validate.py warns about them).

        Room files within a zone are also discovered by scanning each zone folder
        for .toml files containing [[room]] blocks. Any number of room files per
        zone is supported.
        """
        for zone_folder in self._zone_dirs():
            zone_id = zone_folder.name

            # ── Items and NPCs: first-definition-wins ─────────────────────────
            item_records, _ = _records_from_folder(zone_folder, "item")
            for item in item_records:
                iid = item.get("id", "")
                if iid and iid not in self.items:
                    self.items[iid] = item

            npc_records, _ = _records_from_folder(zone_folder, "npc")
            for npc in npc_records:
                nid = npc.get("id", "")
                if nid and nid not in self.npcs:
                    self.npcs[nid] = npc

            # ── Zone index: collect room IDs and room file paths ──────────────
            room_records, room_files = _records_from_folder(zone_folder, "room")
            if not room_files:
                continue   # folder has no room data (e.g. a dialogues-only zone)

            zone_toml = zone_folder / "zone.toml"
            zone_name = ""
            if zone_toml.exists():
                try:
                    zone_name = toml_load(zone_toml).get("name", "")
                except Exception:
                    pass
            meta = ZoneMeta(zone_id=zone_id, folder=zone_folder,
                            name=zone_name, room_files=room_files)
            for room in room_records:
                rid = room.get("id", "")
                if rid:
                    meta.room_ids.add(rid)
                    meta.spawns[rid] = _spawn_ids(room)
                    self._room_to_zone[rid] = zone_id
            self._zone_index[zone_id] = meta

    # ── Zone loading / unloading ──────────────────────────────────────────────

    def _load_zone(self, zone_id: str) -> None:
        """Load a zone's rooms into memory from all room files, then restore state."""
        meta = self._zone_index.get(zone_id)
        if not meta or meta.loaded:
            return

        # Collect rooms from all room files in this zone folder
        rooms: list[dict] = []
        for room_file in meta.room_files:
            try:
                rooms.extend(toml_load(room_file).get("room", []))
            except Exception:
                pass
        zone_rooms: dict[str, dict] = {}

        for room in rooms:
            room = dict(room)   # shallow copy — we'll mutate
            rid  = room.get("id", "")

            # Resolve item templates (don't deepcopy yet — done in prepare_room)
            templates = []
            for entry in room.get("items", []):
                if isinstance(entry, str):
                    tmpl = self.items.get(entry)
                    if tmpl:
                        templates.append(tmpl)
                else:
                    templates.append(entry)
            room["_item_templates"] = templates

            # NPCs not spawned yet — defer to first visit
            room["_npcs"]       = None    # sentinel: not spawned
            room["items"]       = None    # sentinel: not initialised for player
            room["_saved"]      = {}      # what the save says about this room
            room.setdefault("exits", {})
            # Kept so that only locks the player or a script changed are saved.
            room["_authored_locks"] = {
                d: bool(v.get("locked", False))
                for d, v in room["exits"].items() if isinstance(v, dict)
            }
            zone_rooms[rid] = room

        self._loaded_zones[zone_id] = zone_rooms
        meta.loaded = True

        for rid, entry in self._state_of(zone_id).items():
            if rid in zone_rooms:
                self._restore_room(zone_rooms[rid], entry)

    def _make_npc(self, npc_id: str, saved: dict | None = None) -> dict | None:
        """A live creature from its template, with any saved fields applied."""
        if npc_id not in self.npcs:
            return None
        inst = deepcopy(self.npcs[npc_id])
        inst.update(deepcopy(saved or {}))
        _resolve_random_fields(inst)
        inst.setdefault("hp", inst.get("max_hp", 10))
        return inst

    def _spawn_npcs(self, room: dict) -> None:
        """Lazily spawn NPC instances into a room on first entry."""
        if room.get("_npcs") is not None:
            return
        authored = _spawn_ids(room)
        records  = [{"id": i} for i in authored]
        saved    = room["_saved"]
        if "spawned" in saved:
            added   = Counter(authored) - Counter(saved["spawned"])
            records = (_drop_removed(saved["npcs"], saved["spawned"], authored)
                       + [{"id": i} for i in added.elements()])
        elif "npcs" in saved:
            # Older saves list only id and HP. Match creatures sharing an id in order:
            # the first saved wolf's HP goes to the first wolf, and so on.
            hp: dict[str, list[int]] = {}
            for n in saved["npcs"]:
                hp.setdefault(n["id"], []).append(n["hp"])
            for rec in records:
                if hp.get(rec["id"]):
                    rec["hp"] = hp[rec["id"]].pop(0)
        live = [self._make_npc(rec["id"], rec) for rec in records]
        room["_npcs"] = [n for n in live if n]

    def _unload_zone(self, zone_id: str) -> None:
        self._loaded_zones.pop(zone_id, None)
        if zone_id in self._zone_index:
            self._zone_index[zone_id].loaded = False

    def _evict_zone(self, zone_id: str) -> None:
        """Remember a zone's live state and free its rooms."""
        if zone_id in self._loaded_zones:
            self._remember_zone(zone_id)
            self._unload_zone(zone_id)

    def _adjacent_zone_ids(self, zone_id: str) -> set[str]:
        """Find zones that share an exit target with any room in this zone."""
        zone_rooms = self._loaded_zones.get(zone_id, {})
        adjacent   = set()
        for room in zone_rooms.values():
            for exit_val in room.get("exits", {}).values():
                dest_id   = _exit_dest(exit_val)
                dest_zone = self._room_to_zone.get(dest_id)
                if dest_zone and dest_zone != zone_id:
                    adjacent.add(dest_zone)
        return adjacent

    def evict_distant_zones(self, current_zone_id: str) -> None:
        """Keep current + adjacent zones; evict everything else."""
        keep = {current_zone_id} | self._adjacent_zone_ids(current_zone_id)
        for zid in list(self._loaded_zones.keys()):
            if zid not in keep:
                self._evict_zone(zid)

    # ── Zone state persistence ────────────────────────────────────────────────

    def _state_of(self, zone_id: str) -> dict:
        """What this character changed in a zone: {room_id: entry}."""
        if zone_id not in self._zone_state:
            self._zone_state[zone_id] = (
                saves.store.read_state(self._player.name, zone_id) if self._player else {})
        return self._zone_state[zone_id]

    def _room_entry(self, room: dict) -> dict:
        """Everything about a room that differs from the world files.

          npcs, spawned       creatures here; the IDs the world files placed when saved
          items, placed       items here; the IDs the world files placed when saved
          exit_locks          {direction: locked} for changed locks
          light               a level set by set_room_light
        """
        entry: dict = {}
        saved = room["_saved"]
        if room["_npcs"] is None:      # not visited since loading: pass the save through
            entry.update({k: saved[k] for k in ("npcs", "spawned") if k in saved})
        else:
            entry["npcs"] = [
                {**saves.slim(n, self.npcs, skip=("status_effects",)), "hp": n.get("hp", 1)}
                for n in room["_npcs"] if n.get("hp", 1) > 0
            ] + [{"id": i} for i in room.get("_fled", [])]
            entry["spawned"] = _spawn_ids(room)
        if room["items"] is None:
            entry.update({k: saved[k] for k in ("items", "placed", "item_ids") if k in saved})
        else:
            entry["items"]  = [saves.slim(i, self.items) for i in room["items"]]
            entry["placed"] = [t.get("id", "") for t in room["_item_templates"]]
        # Without saved locks a door the player opened would lock itself again, and if the
        # script that opened it runs only once, the way through would be lost for good.
        locks = {
            d: bool(v.get("locked", False))
            for d, v in room["exits"].items()
            if isinstance(v, dict)
            and bool(v.get("locked", False)) != room["_authored_locks"].get(d, False)
        }
        if locks:
            entry["exit_locks"] = locks
        if "_light_set" in room:
            entry["light"] = room["_light_set"]
        return entry

    def _restore_room(self, room: dict, entry: dict) -> None:
        """Apply a saved entry. Creatures and items wait until the room is first used."""
        room["_saved"] = entry
        for direction, locked in entry.get("exit_locks", {}).items():
            exit_val = room["exits"].get(direction)
            if isinstance(exit_val, dict):
                exit_val["locked"] = locked
        if "light" in entry:
            room["light"] = room["_light_set"] = entry["light"]

    def _remember_zone(self, zone_id: str) -> None:
        entries = {rid: self._room_entry(room)
                   for rid, room in self._loaded_zones[zone_id].items()}
        # A deep copy: live creatures and items keep changing after this.
        self._zone_state[zone_id] = deepcopy({r: e for r, e in entries.items() if e})
        self._unsaved.add(zone_id)

    def save_all_zone_state(self) -> None:
        """Write every change this character made to the world."""
        if self._player is None:
            return
        for zone_id in self._loaded_zones:
            self._remember_zone(zone_id)
        for zone_id in sorted(self._unsaved):
            saves.store.write_state(self._player.name, zone_id, self._zone_state[zone_id])
        self._unsaved.clear()
        corpses = {rid: self.get_corpses(rid) for rid in list(self._corpses)}
        saves.store.write_state(self._player.name, "_kept_gear",
                                {rid: c for rid, c in corpses.items() if c})

    # ── Public API ────────────────────────────────────────────────────────────

    def _ensure_loaded(self, room_id: str) -> None:
        """Make sure the zone containing room_id is in memory."""
        zone_id = self._room_to_zone.get(room_id)
        if zone_id and not self._zone_index[zone_id].loaded:
            self._load_zone(zone_id)

    def _init_room_items(self, room: dict, player) -> None:
        """Build the live item list for a room, filtered for this player."""
        authored = room["_item_templates"]
        saved    = room["_saved"]

        def looted(item_id: str) -> bool:
            return player is not None and player.has_looted(room["id"], item_id)

        if "items" in saved or "item_ids" in saved:
            records = saved.get("items") or [{"id": i} for i in saved.get("item_ids", [])]
            placed  = [t.get("id", "") for t in authored]
            then    = saved.get("placed", placed)
            live    = [saves.expand(rec, self.items)
                       for rec in _drop_removed(records, then, placed)]
            missing = Counter(placed) - Counter(i.get("id", "") for i in live)
            added   = Counter(placed) - Counter(then)
            for tmpl in authored:
                iid        = tmpl.get("id", "")
                new_here   = added[iid] > 0 and not looted(iid)
                comes_back = tmpl.get("respawn", False) and not tmpl.get("scenery", False)
                if missing[iid] > 0 and (new_here or comes_back):
                    live.append(deepcopy(tmpl))
                    missing[iid] -= 1
                    added[iid]   -= 1
        else:
            live = [
                deepcopy(tmpl) for tmpl in authored
                if tmpl.get("respawn", False) or not looted(tmpl.get("id", ""))
            ]
        room["items"] = live

    def prepare_room(self, room_id: str, player) -> dict | None:
        """
        Return a fully-initialised room for this player:
          - Zone is loaded if needed
          - NPCs are spawned if first visit
          - Items are filtered per player's loot log
        """
        self._ensure_loaded(room_id)
        zone_id   = self._room_to_zone.get(room_id)
        if not zone_id:
            return None
        zone_rooms = self._loaded_zones.get(zone_id, {})
        room       = zone_rooms.get(room_id)
        if not room:
            return None
        self._spawn_npcs(room)
        if room["items"] is None:
            self._init_room_items(room, player)
        return room

    def get_room(self, room_id: str) -> dict | None:
        """Return room as-is (zone must already be loaded). Use prepare_room for player context."""
        zone_id = self._room_to_zone.get(room_id)
        if not zone_id:
            return None
        return self._loaded_zones.get(zone_id, {}).get(room_id)

    def load_room(self, room_id: str) -> dict | None:
        """Return a room, loading its zone if needed, without spawning anything in it."""
        self._ensure_loaded(room_id)
        return self.get_room(room_id)

    def zone_for_room(self, room_id: str) -> str | None:
        return self._room_to_zone.get(room_id)

    def spawn_item(self, item_id: str) -> dict | None:
        tmpl = self.items.get(item_id)
        return deepcopy(tmpl) if tmpl else None

    # ── Changing the world (used by scripts and commands) ─────────────────────
    #
    # These work wherever the room is: its zone is loaded if it has to be.

    def spawn_npc_in_room(self, npc_id: str, room_id: str) -> bool:
        """Add a fresh npc_id to a room. False if there is no such NPC or room."""
        npc  = self._make_npc(npc_id)
        room = self.prepare_room(room_id, self._player) if npc else None
        if room is None:
            log.warn("world", "spawn_npc: no such NPC or room", npc_id=npc_id, room_id=room_id)
            return False
        room["_npcs"].append(npc)
        return True

    def move_npc(self, npc_id: str, room_id: str) -> bool:
        """Move a living npc_id to a room. False if it can't be found or the room doesn't exist.

        If several share the id, one that isn't already there is moved.
        """
        if room_id not in self._room_to_zone:
            log.warn("world", "move_npc: no such room", npc_id=npc_id, room_id=room_id)
            return False
        source, npc = self._find_npc(npc_id, not_in=room_id)
        if npc is None:
            return False
        dest = self.prepare_room(room_id, self._player)
        source["_npcs"] = [n for n in source["_npcs"] if n is not npc]
        dest["_npcs"].append(npc)
        return True

    def _find_npc(self, npc_id: str, not_in: str) -> tuple:
        """(room, npc) for a living npc_id, looking in loaded zones before the others."""
        already_there = False
        for zone_id in list(self._loaded_zones) + [z for z in self._zone_index
                                                   if z not in self._loaded_zones]:
            if zone_id not in self._loaded_zones:
                if already_there:
                    break      # don't fetch a namesake from across the world
                if not self._zone_may_hold(zone_id, npc_id):
                    continue
                self._load_zone(zone_id)
            for rid, room in self._loaded_zones[zone_id].items():
                if room["_npcs"] is None and npc_id in self._expected_npcs(
                        room["_saved"], _spawn_ids(room)):
                    self._spawn_npcs(room)
                for npc in room["_npcs"] or []:
                    if npc.get("id") == npc_id and npc.get("hp", 1) > 0:
                        if rid != not_in:
                            return room, npc
                        already_there = True
        return None, None

    @staticmethod
    def _expected_npcs(saved: dict, authored: list[str]) -> set[str]:
        """IDs that may be alive in a room whose creatures haven't been spawned yet."""
        out = {n["id"] for n in saved.get("npcs", []) if n.get("hp", 1) > 0}
        if "spawned" not in saved:
            out.update(authored)
        return out

    def _zone_may_hold(self, zone_id: str, npc_id: str) -> bool:
        state = self._state_of(zone_id)
        rooms = self._zone_index[zone_id].spawns
        return any(npc_id in self._expected_npcs(state.get(rid, {}), rooms.get(rid, []))
                   for rid in set(state) | set(rooms))

    def npc_flees(self, room: dict, npc: dict) -> None:
        """Take a creature out of a room until its zone is next loaded."""
        room["_npcs"] = [n for n in room["_npcs"] if n is not npc]
        room.setdefault("_fled", []).append(npc.get("id", ""))

    def set_exit_locked(self, room_id: str, direction: str, locked: bool) -> bool:
        """Lock or unlock a door. False if there is no door there."""
        room = self.load_room(room_id)
        door = room["exits"].get(direction) if room else None
        if not isinstance(door, dict):
            log.warn("world", "no door to lock or unlock", room_id=room_id, direction=direction)
            return False
        door["locked"] = locked
        return True

    def set_room_light(self, room_id: str, value: int) -> bool:
        """Set a room's light level for good. False if there is no such room."""
        room = self.load_room(room_id)
        if room is None:
            log.warn("world", "set_room_light: no such room", room_id=room_id)
            return False
        room["light"] = room["_light_set"] = max(0, min(10, value))
        return True

    # ── Corpse system ─────────────────────────────────────────────────────────

    CORPSE_TTL = 600   # seconds before an unclaimed corpse decays

    def drop_corpse(self, room_id: str, owner: str, items: list[dict],
                    keep: bool = False, label: str = "") -> None:
        """Leave a corpse in room_id holding these items. No items, no corpse.

        keep   — never decays
        label  — room text to show instead of the default corpse line
        """
        if not items:
            return
        corpse = {
            "owner":      owner,
            "items":      list(items),
            "expires_at": None if keep else time.time() + self.CORPSE_TTL,
        }
        if label:
            corpse["label"] = label
        self._corpses.setdefault(room_id, []).append(corpse)

    def get_corpses(self, room_id: str, prune: bool = True) -> list[dict]:
        """Return all live corpses in room_id, optionally pruning expired ones."""
        corpses = self._corpses.get(room_id, [])
        if prune:
            now = time.time()
            live = [c for c in corpses
                    if c["expires_at"] is None or c["expires_at"] > now]
            if len(live) != len(corpses):
                self._corpses[room_id] = live
            return live
        return corpses

    def remove_corpse(self, room_id: str, corpse: dict) -> None:
        """Remove a specific corpse from a room (after it's been looted)."""
        self._corpses[room_id] = [c for c in self._corpses.get(room_id, []) if c is not corpse]

    @property
    def start_room(self) -> str:
        """Find the room with start=true by scanning all zone room files."""
        for meta in self._zone_index.values():
            for room_file in meta.room_files:
                for room in toml_load(room_file).get("room", []):
                    if room.get("start"):
                        return room["id"]
        return ""
