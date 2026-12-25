"""The map command: draws what the player knows of this zone as text."""

from __future__ import annotations
from engine.map_builder import REVERSE_DIR, VERTICAL, MapData, build_map_data, exit_dest
from engine.msg import Tag
from engine.player import is_blind
from engine.script import eval_exit_condition
from engine.commands.base import command, Commands

_NOISE = {"of", "the", "a", "an", "in", "at", "to"}


def _abbr(name: str) -> str:
    """Up to three letters for a room: the initials of its significant words."""
    words = [w for w in name.split() if w.lower() not in _NOISE] or name.split() or ["?"]
    initials = [w[0] for w in words if w[0].isalpha()]
    if len(words) == 1 or not initials:
        return words[0][:3].upper()
    return "".join(initials)[:3].upper()


def draw(data: MapData, width: int = 0) -> tuple[list[str], str]:
    """The map as lines of text, and which sides were cut off to fit *width* (0 = no limit).

    A room is "[ABC]", followed by "^" or "v" if it has stairs. The exits are drawn in the
    gap between two columns and the line between two rows.
    """
    cells  = data.cells
    marks  = {p: "^" * c["up"] + "v" * c["down"] for p, c in cells.items()}
    cell_w = 5
    mark_w = max(map(len, marks.values()))
    gap    = 2 + mark_w
    col_w  = cell_w + gap
    min_x, max_x = min(x for x, _ in cells), max(x for x, _ in cells)
    min_y, max_y = min(y for _, y in cells), max(y for _, y in cells)

    canvas: dict[tuple[int, int], str] = {}     # (row, column) -> character

    def put(row: int, col: int, char: str) -> None:
        there = canvas.get((row, col), char)
        if there != char:       # two lines cross; a lock stays visible
            char = "x" if "x" in (there, char) else "X" if {there, char} == {"/", "\\"} else "+"
        canvas[row, col] = char

    def corner(place: tuple) -> tuple[int, int]:
        return (max_y - place[1]) * 2, (place[0] - min_x) * col_w

    where = {c["id"]: p for p, c in cells.items()}
    for link in data.links:
        if not link["drawn"]:
            continue
        a, b = where[link["from"]], where[link["to"]]
        (row_a, col_a), (row_b, col_b) = corner(a), corner(b)
        lock = "x" if link["locked"] else ""
        if row_a == row_b:                                              # east-west
            start, end = min(col_a, col_b) + cell_w, max(col_a, col_b)
            for col in range(start, end):
                put(row_a, col, lock if lock and col >= end - 2 else "─")
        elif col_a == col_b:                                            # north-south, stairs
            char  = ":" if link["direction"] in VERTICAL else "|"
            start = min(row_a, row_b) + 1
            for row in range(start, max(row_a, row_b)):
                put(row, col_a + 2, lock if lock and row == start else char)
        else:                                                           # diagonal
            down  = 1 if row_b > row_a else -1
            right = 1 if col_b > col_a else -1
            char  = "\\" if down == right else "/"
            for n in range(abs(b[0] - a[0])):
                put(row_a + down * (2 * n + 1), col_a + right * n * col_w + (cell_w + gap // 2 if right > 0 else gap // 2 - gap),
                    lock if lock and n == 0 else char)
                if n:
                    put(row_a + down * 2 * n, col_a + right * n * col_w + 2, char)

    for place, cell in cells.items():
        row, col = corner(place)
        name = " @ " if cell["here"] else _abbr(cell["name"]) if cell["visited"] else " ? "
        for i, char in enumerate(f"[{name:<3}]{marks[place]}"):
            canvas[row, col + i] = char

    # Too wide: the columns around the player
    first, last, cut = min_x, max_x, ""
    fits = max(3, (width - mark_w + gap) // col_w)
    if width and max_x - min_x + 1 > fits:
        here  = next((p[0] for p, c in cells.items() if c["here"]), min_x)
        first = min(max(here - fits // 2, min_x), max_x - fits + 1)
        last  = first + fits - 1
        cut   = " and ".join(["west"] * (first > min_x) + ["east"] * (last < max_x))

    columns = range((first - min_x) * col_w, (last - min_x) * col_w + cell_w + mark_w)
    lines = ["".join(canvas.get((row, col), " ") for col in columns).rstrip()
             for row in range((max_y - min_y) * 2 + 1)]
    # A long gap between two rows needs only one line
    lines = [line for i, line in enumerate(lines) if "[" in line or i and line != lines[i - 1]]
    while lines and not lines[-1]:      # rows whose rooms were cut off
        lines.pop()
    return lines, cut


class Mapping(Commands):
    map_width: int = 0      # characters a map line may have; 0 = no limit. Set by the frontend.

    @command("map", takes_time=False)
    def _cmd_map(self, verb: str, args: str) -> None:
        """Draw the part of this zone the player has seen."""
        # Blind players cannot read the map.
        if is_blind(self.player, self._current_room()):
            self._out(Tag.SYSTEM, "It is too dark to read the map.")
            return

        here    = self.player.room_id
        zone_id = self.world.zone_for_room(here)
        rooms   = self.world.rooms_of_zone(zone_id) if zone_id else {}
        if here not in rooms:
            self._out(Tag.MAP, "No map data yet. Explore to reveal the world.")
            return

        def sees(exit_val) -> bool:
            cond = exit_val.get("show_if") if isinstance(exit_val, dict) else None
            return not cond or eval_exit_condition(cond, self._ctx)

        visited = self.player.visited_rooms
        data    = build_map_data(rooms, visited, here, sees, self.world.room_name)
        indent  = "  "
        lines, cut = draw(data, max(0, self.map_width - len(indent)))

        zone_name = self.world.content.zones[zone_id].name
        header    = f"── Map: {zone_name} " + "─" * max(0, 30 - len(zone_name))
        self._blank()
        self._out(Tag.MAP, header)
        for line in lines:
            self._out(Tag.MAP, indent + line)
        self._out(Tag.MAP, "─" * len(header))

        # Only what is on this map
        legend = ["[ @ ]=you"]
        if any(c["visited"] and not c["here"] for c in data.cells.values()):
            legend.append("[XYZ]=visited")
        if not all(c["visited"] for c in data.cells.values()):
            legend.append("[ ? ]=unexplored")
        if any(c["up"] or c["down"] for c in data.cells.values()):
            legend.append("^ v=stairs up, down")
        if any(link["drawn"] and link["locked"] for link in data.links):
            legend.append("x=locked")
        self._out(Tag.MAP, indent + "  ".join(legend))
        if cut:
            self._out(Tag.MAP, f"{indent}The map goes on to the {cut}.")

        # Ways out of this room that the map can't show
        drawn = {(ln["from"], ln["direction"]) for ln in data.links if ln["drawn"]}
        drawn |= {(ln["to"], REVERSE_DIR.get(ln["direction"])) for ln in data.links if ln["drawn"]}
        more = []
        for direction, exit_val in rooms[here].get("exits", {}).items():
            dest = exit_dest(exit_val)
            if not dest or (here, direction) in drawn or not sees(exit_val):
                continue
            text = f"{direction} to {self.world.room_name(dest)}" if dest in visited else f"{direction} (unexplored)"
            if isinstance(exit_val, dict) and exit_val.get("locked"):
                text += " [locked]"
            more.append(text)
        if more:
            self._out(Tag.MAP, f"{indent}Also from here: {', '.join(more)}")

        explored = len(visited & rooms.keys())
        self._out(Tag.MAP, f"{indent}Explored: {explored}/{len(rooms)} rooms in {zone_name}")
