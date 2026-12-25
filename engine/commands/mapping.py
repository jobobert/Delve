"""The map command: an ASCII map of the visited part of this zone."""

from __future__ import annotations
from engine.map_builder import build_map_data, exit_dest as _map_exit_dest
from engine.msg import Tag
from engine.player import is_blind
from engine.commands.base import command, Commands


class Mapping(Commands):
    @command("map", takes_time=False)
    def _cmd_map(self, verb: str, args: str) -> None:
        """Render a fog-of-war ASCII map scoped to the current zone.
        Shows visited rooms in the current zone plus the one-exit frontier
        (rooms directly reachable from visited rooms, including cross-zone
        exits which appear as [ ? ]).  Rooms with no connection to explored
        space are invisible.

        Layout constants
        ────────────────
        Every cell is exactly CELL_W (5) chars: [XXX], [ @ ], [ ? ], or spaces.
        Every column slot is COL_W (7) chars: cell (5) + h-connector (2).
        The vertical connector buffer is n_cols * COL_W chars wide so positions
        align exactly with the cell row above/below.

        Cell-center char positions in any row: xi * COL_W + 2
        Diagonal-char positions (in vconn row):
          SW/NE ('/'): xi * COL_W - 2   (gap between col xi-1 and xi)
          SE/NW ('\\'): xi * COL_W + 5  (gap between col xi and xi+1)
        """
        # Blind players cannot read the map.
        room = self._current_room()
        if is_blind(self.player, room):
            self._out(Tag.SYSTEM, "It is too dark to read the map.")
            return

        visited = self.player.visited_rooms

        # This zone's rooms, and those of the zones its exits lead to
        world        = self.world
        current_zone = world.zone_for_room(self.player.room_id) or ""
        all_rooms: dict[str, dict] = {}
        room_zone: dict[str, str]  = {}
        for zone_id in sorted({current_zone} | world.adjacent_zone_ids(current_zone)):
            for room in world.content.read_rooms(zone_id) if zone_id else []:
                if room.get("id"):
                    all_rooms[room["id"]] = room
                    room_zone[room["id"]] = zone_id

        # Scope to the current zone so cross-zone coord collisions don't overlap.
        # Frontier rooms (one exit away, different zone) are included so they
        # appear as [ ? ] nodes at zone boundaries.
        zone_room_ids = {rid for rid, z in room_zone.items() if z == current_zone}
        zone_rooms    = {rid: r for rid, r in all_rooms.items()
                         if rid in zone_room_ids}

        for rid in zone_room_ids:
            for ev in all_rooms.get(rid, {}).get("exits", {}).values():
                dest = _map_exit_dest(ev)
                if dest and dest not in zone_rooms and dest in all_rooms:
                    # Strip coord: frontier rooms belong to another zone whose
                    # coordinate system may not align with this one. Let the
                    # auto-layout place them relative to the local zone.
                    frontier = dict(all_rooms[dest])
                    frontier.pop("coord", None)
                    zone_rooms[dest] = frontier

        visited_in_zone = set(visited) & zone_room_ids

        # Build fog-of-war display grid (auto-layout for rooms without coords)
        coords = build_map_data(zone_rooms, visited=visited_in_zone,
                                current=self.player.room_id)

        if not coords:
            self._out(Tag.MAP, "No map data yet. Explore to reveal the world.")
            return

        xs = [c[0] for c in coords]
        ys = [c[1] for c in coords]
        min_x, max_x = min(xs), max(xs)
        min_y, max_y = min(ys), max(ys)
        n_cols = max_x - min_x + 1

        CELL_W = 5          # [XXX] always 5 chars
        CONN_W = 2          # ── or "  "
        COL_W  = CELL_W + CONN_W   # 7 chars per column slot

        # ── Helpers ───────────────────────────────────────────────────────────

        def _dest(exits: dict, direction: str) -> str:
            val = exits.get(direction)
            if val is None:
                return ""
            return val.get("to", "") if isinstance(val, dict) else (val or "")

        def _linked(a: dict | None, b: dict | None,
                    dir_ab: str, dir_ba: str) -> bool:
            """True if a↔b are connected in either direction and at least one
            side is already visited (so the connection is revealed)."""
            if not a or not b:
                return False
            if not (a["visited"] or b["visited"]):
                return False
            return (_dest(a["exits"], dir_ab) == b["id"] or
                    _dest(b["exits"], dir_ba) == a["id"])

        _NOISE = {"of", "the", "a", "an", "in", "at", "to"}

        def _abbr(name: str) -> str:
            """Three-char abbreviation using initials of significant words."""
            words = [w for w in name.split() if w.lower() not in _NOISE]
            if not words:
                words = name.split()
            if len(words) == 1:
                return words[0][:3].upper()
            initials = [w[0] for w in words if w[0].isalpha()]
            if initials:
                return "".join(initials)[:3].upper()
            return words[0][:3].upper()

        # ── Render ────────────────────────────────────────────────────────────

        map_lines: list[str] = []

        for y in range(max_y, min_y - 1, -1):

            # ── Cell row ──────────────────────────────────────────────────────
            row: list[str] = []
            for xi, x in enumerate(range(min_x, max_x + 1)):
                room = coords.get((x, y))

                # Cell — always exactly CELL_W (5) chars
                if room:
                    if room["here"]:
                        cell = "[ @ ]"
                    elif room["visited"]:
                        cell = f"[{_abbr(room['name']).ljust(3)}]"
                    else:
                        cell = "[ ? ]"
                else:
                    cell = " " * CELL_W
                row.append(cell)

                # H-connector (CONN_W chars) — omitted after the last column
                if x < max_x:
                    if _linked(room, coords.get((x + 1, y)), "east", "west"):
                        row.append("──")
                    else:
                        row.append("  ")

            map_lines.append("".join(row).rstrip())

            # ── Vertical connector row ────────────────────────────────────────
            # Buffer is n_cols * COL_W chars so each xi*COL_W+2 aligns exactly
            # with the cell center in the rows above and below.
            if y > min_y:
                buf: list[str] = [" "] * (n_cols * COL_W)

                for xi, x in enumerate(range(min_x, max_x + 1)):
                    room  = coords.get((x, y))
                    below = coords.get((x, y - 1))
                    center = xi * COL_W + 2

                    # North–South: '|' directly under/above cell center
                    if _linked(room, below, "south", "north"):
                        buf[center] = "|"

                    # Southwest ↙ / Northeast ↗: '/'
                    # Connects (x, y) to (x-1, y-1); char goes between col xi-1 and xi
                    if xi > 0:
                        bl = coords.get((x - 1, y - 1))
                        if _linked(room, bl, "southwest", "northeast"):
                            pos = xi * COL_W - 2   # right edge of col xi-1 gap
                            if 0 <= pos < len(buf):
                                buf[pos] = "/"

                    # Southeast ↘ / Northwest ↖: '\'
                    # Connects (x, y) to (x+1, y-1); char goes between col xi and xi+1
                    if xi < n_cols - 1:
                        br = coords.get((x + 1, y - 1))
                        if _linked(room, br, "southeast", "northwest"):
                            pos = xi * COL_W + CELL_W   # left edge of col xi+1 gap
                            if 0 <= pos < len(buf):
                                buf[pos] = "\\"

                vline = "".join(buf).rstrip()
                if vline.strip():
                    map_lines.append(vline)

        # Zone name for header
        zone_id   = room_zone.get(self.player.room_id, "")
        zone_name = zone_id.replace("_", " ").title() if zone_id else ""
        htitle    = f"Map: {zone_name}" if zone_name else "Map"
        header    = f"── {htitle} " + "─" * max(0, 35 - len(htitle))
        footer    = "─" * len(header)

        self._blank()
        self._out(Tag.MAP, header)
        for line in map_lines:
            if line.strip():
                self._out(Tag.MAP, "  " + line)
        self._out(Tag.MAP, footer)
        self._out(Tag.MAP, "  [ @ ]=you  [XYZ]=visited  [ ? ]=unexplored")
        zone_name = self.world.content.zones[current_zone].name if current_zone else current_zone
        explored  = len(visited_in_zone)
        total     = len(zone_room_ids)
        self._out(Tag.MAP, f"  Explored: {explored}/{total} rooms in {zone_name}")
