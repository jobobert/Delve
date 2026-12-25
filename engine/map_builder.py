"""
engine/map_builder.py - where rooms go on a map, and what of it the player knows.

Nothing here draws. The `map` command draws build_map_data() as text; another frontend
could draw the same data as a picture.

Public API
----------
layout(rooms) -> {room_id: (x, y)}
    A place for every room. A room's ``coord`` is used as it is; the others are placed
    from their exits. The rooms are not changed.

apply_auto_layout(rooms)
    The same for the tools: writes the place into ``room["_display_coord"]``, and
    ``room["_auto_placed"] = True`` where it did not come from a ``coord``.

build_map_data(rooms, visited, current, sees, names) -> MapData(cells, links)
    The map of one zone, with only what the player has seen of it.

DIR_DELTA     direction name -> (dx, dy) on the grid. +x = east, +y = north.
FACE_OFFSET   direction name -> the side of a room's box where that exit leaves it.
REVERSE_DIR   direction name -> opposite direction name.
VERTICAL      the direction names that lead to another floor.
exit_dest(exit_val)   the destination room ID of an exit value (string or table).
"""

from __future__ import annotations

from collections import deque
from typing import Callable, NamedTuple


# ── Direction → grid-delta mapping ───────────────────────────────────────────
# "up"/"down" use Δy ±2 to keep them visually separated from north/south.

DIR_DELTA: dict[str, tuple[int, int]] = {
    "north": (0,  1),  "south": (0, -1),
    "east":  (1,  0),  "west":  (-1,  0),
    "northeast": ( 1,  1),  "northwest": (-1,  1),
    "southeast": ( 1, -1),  "southwest": (-1, -1),
    "up":   (0,  2),  "down": (0, -2),
    # Abbreviations accepted by some zones
    "n": (0,  1),  "s": (0, -1),  "e": (1, 0),  "w": (-1, 0),
    "ne": ( 1,  1),  "nw": (-1,  1),
    "se": ( 1, -1),  "sw": (-1, -1),
    "u":  (0,  2),  "d":  (0, -2),
}

# Fractional offset from room CENTER toward the exit face, as fractions of
# (half-width, half-height).  Renderers multiply by (CW/2, CH/2).
# SVG convention: +x = right, +y = down  →  north = (0, -1) in SVG.
FACE_OFFSET: dict[str, tuple[float, float]] = {
    "north":     ( 0.0, -1.0),
    "south":     ( 0.0,  1.0),
    "east":      ( 1.0,  0.0),
    "west":      (-1.0,  0.0),
    "northeast": ( 1.0, -1.0),
    "northwest": (-1.0, -1.0),
    "southeast": ( 1.0,  1.0),
    "southwest": (-1.0,  1.0),
    "up":        ( 0.0, -1.0),   # visually same as north
    "down":      ( 0.0,  1.0),   # visually same as south
    # abbreviations
    "n":  ( 0.0, -1.0), "s":  ( 0.0,  1.0),
    "e":  ( 1.0,  0.0), "w":  (-1.0,  0.0),
    "ne": ( 1.0, -1.0), "nw": (-1.0, -1.0),
    "se": ( 1.0,  1.0), "sw": (-1.0,  1.0),
    "u":  ( 0.0, -1.0), "d":  ( 0.0,  1.0),
}

REVERSE_DIR: dict[str, str] = {
    "north": "south", "south": "north",
    "east":  "west",  "west":  "east",
    "northeast": "southwest", "southwest": "northeast",
    "northwest": "southeast", "southeast": "northwest",
    "up":   "down",   "down":  "up",
    "n": "s",  "s": "n",  "e": "w",  "w": "e",
    "ne": "sw", "sw": "ne", "nw": "se", "se": "nw",
    "u": "d",  "d": "u",
}

VERTICAL = {"up", "down", "u", "d"}


# ── Helpers ───────────────────────────────────────────────────────────────────

def exit_dest(exit_val) -> str:
    """Return the destination room ID from an exit value (str or dict)."""
    if isinstance(exit_val, dict):
        return exit_val.get("to", "")
    return exit_val or ""


def _fixed_place(room: dict) -> "tuple[int, int] | None":
    """A room's ``coord``, or None if it has none or it is not two numbers."""
    coord = room.get("coord")
    if (isinstance(coord, (list, tuple)) and len(coord) == 2
            and all(isinstance(n, (int, float)) for n in coord)):
        return int(coord[0]), int(coord[1])
    return None


def _nearest_free(grid: dict, pos: tuple) -> tuple:
    """Spiral outward from *pos* until an unoccupied grid cell is found."""
    if pos not in grid:
        return pos
    for radius in range(1, 40):
        for dx in range(-radius, radius + 1):
            for dy in range(-radius, radius + 1):
                if abs(dx) == radius or abs(dy) == radius:
                    p = (pos[0] + dx, pos[1] + dy)
                    if p not in grid:
                        return p
    return (pos[0] + 50, pos[1] + 50)


def _nearest_free_along_direction(
    grid: dict, ideal: tuple, delta: tuple
) -> tuple:
    """
    When *ideal* is occupied, prefer positions that continue along *delta*
    before falling back to the generic spiral.

    This keeps displaced rooms on the same directional axis as their parent,
    which dramatically reduces line crossings.
    """
    if ideal not in grid:
        return ideal
    dx, dy = delta
    if dx != 0 or dy != 0:
        sx = (1 if dx > 0 else -1) if dx else 0
        sy = (1 if dy > 0 else -1) if dy else 0
        for dist in range(1, 30):
            p = (ideal[0] + sx * dist, ideal[1] + sy * dist)
            if p not in grid:
                return p
    return _nearest_free(grid, ideal)


def _pull_positions(pos_of: dict, grid: dict, rooms: dict, fixed: set) -> None:
    """
    Move rooms that were pushed aside to where a neighbour wants them, if that is free now.

    Converges quickly (usually 1-3 rounds).
    """
    for _ in range(10):           # cap the rounds to avoid infinite loops
        changed = False
        for rid in list(pos_of):
            if rid in fixed:
                continue
            cur = pos_of[rid]
            for direction, ev in rooms[rid].get("exits", {}).items():
                dest = exit_dest(ev)
                if dest not in pos_of or direction in VERTICAL or direction not in DIR_DELTA:
                    continue
                dx, dy = DIR_DELTA[direction]
                ideal = (pos_of[dest][0] - dx, pos_of[dest][1] - dy)
                if ideal == cur:
                    break          # already in ideal spot - stop checking
                if ideal not in grid:
                    del grid[cur]
                    pos_of[rid] = ideal
                    grid[ideal] = rid
                    changed = True
                    break
        if not changed:
            break


# ── Layout ────────────────────────────────────────────────────────────────────

def layout(rooms: dict) -> "dict[str, tuple[int, int]]":
    """
    A place for every room: {room_id: (x, y)}. No two rooms share one.

    1. Rooms with a ``coord`` go there. If two have the same, the first one gets it and the
       other is placed like a room without a coord.
    2. The rest follow from the exits of rooms already placed: first along compass
       directions, then stairs (two steps up or down), then exits with names of their own
       ("enter"), which go next to the room. A room whose place is taken goes further along
       the same direction, so that it keeps its bearing.
    3. Rooms that nothing placed so far leads to start a group of their own to the right.
    4. Rooms pushed aside move back if their place has become free.
    """
    pos_of: dict[str, tuple] = {}
    grid:   dict[tuple, str] = {}

    # Exits still to follow, best guide first
    compass: deque = deque()
    stairs:  deque = deque()
    named:   deque = deque()

    def put(rid: str, place: tuple) -> None:
        pos_of[rid] = place
        grid[place] = rid
        for direction, ev in rooms[rid].get("exits", {}).items():
            dest = exit_dest(ev)
            if dest in rooms and dest not in pos_of:
                queue = (stairs if direction in VERTICAL
                         else compass if direction in DIR_DELTA else named)
                queue.append((dest, rid, DIR_DELTA.get(direction, (0, 0))))

    fixed: set[str] = set()
    for rid, room in rooms.items():
        place = _fixed_place(room)
        if place and place not in grid:
            fixed.add(rid)
            put(rid, place)

    def follow_exits() -> None:
        while compass or stairs or named:
            rid, parent, (dx, dy) = (compass or stairs or named).popleft()
            if rid not in pos_of:
                x, y = pos_of[parent]
                put(rid, _nearest_free_along_direction(grid, (x + dx, y + dy), (dx, dy)))

    follow_exits()
    # The start room begins if nothing is placed yet; then whatever is left, in file order
    for rid in sorted(rooms, key=lambda rid: not rooms[rid].get("start")):
        if rid not in pos_of:
            put(rid, _nearest_free(grid, (max(x for x, _ in grid) + 3, 0)) if grid else (0, 0))
            follow_exits()

    _pull_positions(pos_of, grid, rooms, fixed)
    return pos_of


def apply_auto_layout(rooms: dict) -> None:
    """Write each room's place into the room, for the tools. See layout()."""
    for rid, place in layout(rooms).items():
        rooms[rid]["_display_coord"] = list(place)
        rooms[rid].pop("_auto_placed", None)
        if place != _fixed_place(rooms[rid]):
            rooms[rid]["_auto_placed"] = True


# ── What the player knows ─────────────────────────────────────────────────────

class MapData(NamedTuple):
    cells: "dict[tuple[int, int], dict]"
    links: "list[dict]"


def build_map_data(
    rooms: dict,
    visited: "set[str] | None" = None,
    current: "str | None"      = None,
    sees: "Callable[[object], bool]" = lambda exit_val: True,
    names: "Callable[[str], str]"    = lambda room_id: "?",
) -> MapData:
    """
    The map of one zone. Everything needed to draw it, in text or as a picture.

    Parameters
    ----------
    rooms    {room_id: room} of the zone. Not changed.
    visited  IDs of rooms the player has been in, in any zone. None shows every room.
    current  ID of the room the player is in.
    sees     Called with an exit value; False for an exit the player can't see (show_if).
    names    Called with the ID of a room outside the zone, for its name.

    Returns MapData:

    cells    {(x, y): {
                 "id": str, "name": str,
                 "visited": bool,      # False: known only as the far end of an exit
                 "here": bool,         # the current room
                 "up": bool, "down": bool,   # has visible stairs
             }}
    links    [{
                 "from": id, "to": id, "direction": str,   # seen from a visited room
                 "locked": bool,       # from either side the player has seen
                 "drawn": bool,        # a straight line with nothing in between; if False,
                                       # the map can't show it and it must be told in words
             }]

    Rooms the player hasn't visited are included only where a drawn link leads to them, so
    nothing on the map is out of place or gives away an exit the player can't see. Stairs to
    another zone are never drawn: the deck above has no place on this one.
    """
    place = layout(rooms)

    # Rooms of other zones that compass exits lead to. Placed after this zone's rooms, and
    # whether the player knows them or not, so that the map doesn't shift while exploring.
    taken = {p: rid for rid, p in place.items()}
    for rid in rooms:
        for direction, ev in rooms[rid].get("exits", {}).items():
            dest = exit_dest(ev)
            if dest and dest not in place and direction in DIR_DELTA and direction not in VERTICAL:
                (x, y), (dx, dy) = place[rid], DIR_DELTA[direction]
                place[dest] = _nearest_free_along_direction(taken, (x + dx, y + dy), (dx, dy))
                taken[place[dest]] = dest

    known = [rid for rid in rooms if visited is None or rid in visited or rid == current]
    links: dict[tuple, dict] = {}
    stairs: set[tuple] = set()
    for rid in known:
        for direction, ev in rooms[rid].get("exits", {}).items():
            dest = exit_dest(ev)
            if not dest or not sees(ev):
                continue
            if direction in VERTICAL:
                stairs.add((rid, direction[0]))
            locked = isinstance(ev, dict) and bool(ev.get("locked"))
            other  = links.get((dest, rid, REVERSE_DIR.get(direction)))
            if other:
                other["locked"] |= locked       # the same door from its other side
            else:
                links[rid, dest, direction] = {"from": rid, "to": dest, "direction": direction,
                                               "locked": locked, "drawn": False}

    def path(link: dict) -> "list[tuple] | None":
        """The places a straight line passes through, or None if there is no such line."""
        a, b = place[link["from"]], place.get(link["to"])
        dx, dy = DIR_DELTA.get(link["direction"], (0, 0))
        if not b or not (dx or dy):
            return None
        sx, sy = (dx > 0) - (dx < 0), (dy > 0) - (dy < 0)
        steps  = max(abs(b[0] - a[0]), abs(b[1] - a[1]))
        if (a[0] + sx * steps, a[1] + sy * steps) != b:
            return None
        return [(a[0] + sx * n, a[1] + sy * n) for n in range(1, steps)]

    # Shown: the known rooms, and those a clear line leads to from them. Short lines first.
    shown = {place[rid]: rid for rid in known}
    lines: set[tuple] = set()
    for link in sorted(links.values(), key=lambda k: len(path(k) or ())):
        between, end = path(link), place.get(link["to"])
        if between is None or end in lines or any(p in shown for p in between):
            continue
        link["drawn"] = True
        lines.update(between)
        shown[end] = link["to"]

    cells = {
        p: {
            "id":      rid,
            "name":    rooms[rid].get("name", "?") if rid in rooms else names(rid),
            "visited": visited is None or rid in visited or rid == current,
            "here":    rid == current,
            "up":      (rid, "u") in stairs,
            "down":    (rid, "d") in stairs,
        }
        for p, rid in shown.items()
    }
    return MapData(cells, list(links.values()))
