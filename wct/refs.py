"""
refs.py — The one list of places in a world's TOML where an ID can appear.

Used by the WCT for the references panel, the warning before a delete, and
renaming. When a new script op, condition or field refers to another object by
ID, add its key here and all three follow.
"""

from __future__ import annotations
from typing import Any, Iterator

# Keys that always hold an ID of one type, wherever they appear.
KEY_TYPES: dict[str, tuple[str, ...]] = {
    # script ops and record fields
    "item_id":        ("item",),
    "npc_id":         ("npc",),
    "room_id":        ("room",),
    "to_room":        ("room",),
    "from_room":      ("room",),
    "quest_id":       ("quest",),
    "style_id":       ("style",),
    "companion_id":   ("companion",),
    "process_id":     ("process",),
    "result_item":    ("item",),
    "learned_from":   ("npc",),
    "route_npc":      ("npc",),
    "start_room":     ("room",),
    "default_style":  ("style",),
    "style":          ("style",),
    "giver":          ("npc", "companion"),
    # dialogue conditions
    "item":           ("item",),
    "has_item":       ("item",),
    "quest":          ("quest",),
    "not_quest":      ("quest",),
    "quest_complete": ("quest",),
}

# Keys that hold a list of IDs, or of { id = "..." } tables.
LIST_TYPES: dict[str, str] = {
    "spawns":    "npc",
    "items":     "item",
    "materials": "item",
}

# Keys that hold a player flag.
FLAG_KEYS = ("flag", "not_flag", "has_flag", "completion_flag", "hidden_until")


def walk(node: Any, where: str = "", op: str = "") -> Iterator[tuple]:
    """Yield (types, container, key, value, where) for every reference under `node`.

    container[key] is where the ID is stored, so a caller can replace it. types is a
    tuple of object types, ("flag",) for a flag, or ("tag",) for a door's lock_tag.
    """
    if isinstance(node, list):
        for v in node:
            yield from walk(v, where, op)
        return
    if not isinstance(node, dict):
        return
    if isinstance(node.get("op"), str):
        op = node["op"]
    label = f"{where} \u2192 {op}" if op else where

    for k, v in node.items():
        if k.startswith("_"):
            continue
        if k == "exits" and isinstance(v, dict):
            for direction, dest in v.items():
                here = f"exit ({direction})"
                if isinstance(dest, str):
                    yield ("room",), v, direction, dest, here
                elif isinstance(dest, dict):
                    if isinstance(dest.get("to"), str):
                        yield ("room",), dest, "to", dest["to"], here
                    if isinstance(dest.get("lock_tag"), str) and dest["lock_tag"]:
                        yield ("tag",), dest, "lock_tag", dest["lock_tag"], f"{here} lock"
                    if isinstance(dest.get("show_if"), str):
                        kind, _, flag = dest["show_if"].rpartition(":")
                        if kind.strip() in ("", "has_flag", "not_flag") and flag.strip():
                            yield ("flag",), None, None, flag.strip(), f"{here} show_if"
                    yield from walk({x: y for x, y in dest.items() if x != "to"}, here)
            continue
        if k in KEY_TYPES or k in FLAG_KEYS:
            types = KEY_TYPES.get(k, ("flag",))
            if isinstance(v, str):
                if v:
                    yield types, node, k, v, label or k
                continue
            if isinstance(v, list) and all(isinstance(x, str) for x in v):
                for i, x in enumerate(v):           # several values, one picked at spawn
                    yield types, v, i, x, label or k
                continue
        if k in LIST_TYPES and isinstance(v, list):
            for i, x in enumerate(v):
                if isinstance(x, str) and x:
                    yield (LIST_TYPES[k],), v, i, x, label or k
                elif isinstance(x, dict) and isinstance(x.get("id"), str):
                    yield (LIST_TYPES[k],), x, "id", x["id"], label or k
        if isinstance(v, (dict, list)):
            yield from walk(v, where or k, op)


def sources(kind: str, data: dict) -> Iterator[tuple[str, str, dict]]:
    """Split one file into (type, id, record) for the objects the WCT lists.

    kind is "main", "quest", "dialogue", "crafting", "companion", "zone" or "config".
    `id` is "" where it comes from the file name.
    """
    if kind == "main":
        for t in ("room", "npc", "item", "style", "process"):
            for rec in data.get(t) or []:
                if isinstance(rec, dict):
                    yield t, str(rec.get("id", "")), rec
        rest = {k: v for k, v in data.items() if k not in ("room", "npc", "item", "style", "process")}
        if rest:
            yield "file", "", rest
    elif kind == "dialogue":
        for node in data.get("node") or []:
            if isinstance(node, dict):
                yield kind, "", {f'"{node.get("id", "?")}"': [node]}
        for resp in data.get("response") or []:
            if isinstance(resp, dict):
                yield kind, "", {f'reply in "{resp.get("node", "?")}"': [resp]}
    else:
        yield kind, "", data


def rename(kind: str, data: dict, type_: str, old: str, new: str) -> bool:
    """Replace every reference to `old` (an object of type_) in one file's data. True if any."""
    hits = [(box, key) for _, _, rec in sources(kind, data)
            for types, box, key, value, _ in walk(rec)
            if type_ in types and value == old and box is not None]
    for box, key in hits:
        box[key] = new
    return bool(hits)
