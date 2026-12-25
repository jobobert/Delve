#!/usr/bin/env python3
"""
wct/wct_server.py — Delve World Creation Tool (WCT) server.

A lightweight local HTTP server that serves the WCT frontend and exposes a
JSON API for reading and writing TOML data files.

Usage:
    python wct/wct_server.py            # starts on http://localhost:7373
    python wct/wct_server.py --port 8080
    python launch_wct.py                # recommended: opens server + browser

The WCT does NOT open a browser automatically. Navigate to the URL shown on startup,
or use --browser to open it automatically.

Game web frontend is served separately — see launch_web.py / frontend/web_server.py.
"""

from __future__ import annotations
import argparse
import copy
import json
import os
import re
import shutil
import sys
import webbrowser
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from urllib.parse import urlparse, parse_qs
import threading
import time
from socketserver import ThreadingMixIn

ROOT         = Path(__file__).parent.parent
DATA_DIR     = ROOT / "data"
TOOLS_DIR    = Path(__file__).parent
BACKUP_DIR   = TOOLS_DIR / "backups"      # the version of each file before a save (not in git)
KEEP_BACKUPS = 20                         # per file

_ZONE_COMMENT_TEMPLATE_PATH = TOOLS_DIR / "zone_comment_template.md"
def _zone_comment_template() -> str:
    try:
        return _ZONE_COMMENT_TEMPLATE_PATH.read_text(encoding="utf-8")
    except Exception:
        return "## Story Driver ##\n"

sys.path.insert(0, str(ROOT))
from engine.toml_io import load as toml_load
from engine import content as world_content
import engine.world_config as wc
import refs
import toml_edit


# ── Threading HTTP server ─────────────────────────────────────────────────────

class ThreadingHTTPServer(ThreadingMixIn, HTTPServer):
    """HTTP server that handles each connection in a dedicated thread."""
    daemon_threads = True


# ── Errors and paths ──────────────────────────────────────────────────────────

class WctError(Exception):
    """A request that cannot be done. The message is shown to the user."""


NOT_ZONES = {"zone_state", "players", "__pycache__"}
RECORDS   = ("room", "npc", "item", "style", "process")            # [[type]] blocks in a file
FOLDERS   = {"quest": "quests", "dialogue": "dialogues",           # one file per object
             "crafting": "crafting", "companion": "companions"}


def _name(value, what: str) -> str:
    """A world, zone or object ID that is safe to use as a file name."""
    value = str(value or "").strip()
    if not value:
        raise WctError(f"{what} is required")
    if not re.fullmatch(r"[A-Za-z0-9_\-]+", value):
        raise WctError(f"{what} '{value}' can only use letters, digits, _ and -")
    return value


def _world_dir(world_id) -> Path:
    path = DATA_DIR / _name(world_id, "World ID")
    if path.name in NOT_ZONES or not path.is_dir():
        raise WctError(f"World '{path.name}' not found")
    return path


def _zone_dir(world_id, zone_id, shared_ok: bool = False) -> Path:
    path = _world_dir(world_id) / _name(zone_id, "Zone ID")
    if path.name == "shared" and not shared_ok:
        raise WctError("'shared' only holds conversations. Pick a zone.")
    if path.name in NOT_ZONES or not (path.is_dir() or path.name == "shared"):
        raise WctError(f"Zone '{path.name}' not found")
    return path


def _data_file(file_rel) -> Path:
    """An existing TOML file inside a world folder. Nothing outside data/ can be reached."""
    path = (ROOT / str(file_rel or "")).resolve()
    try:
        parts = path.relative_to(DATA_DIR.resolve()).parts
    except ValueError:
        parts = ()
    if len(parts) < 2 or path.suffix != ".toml" or NOT_ZONES & set(parts):
        raise WctError(f"Not a world file: {file_rel}")
    if not path.is_file():
        raise WctError(f"File not found: {file_rel}")
    return DATA_DIR.joinpath(*parts)


def _rel(path: Path) -> str:
    return str(path.relative_to(ROOT))


# ── Writing files ─────────────────────────────────────────────────────────────

_WRITE_LOCK = threading.RLock()


class Edit:
    """A set of file changes that all happen, or none do.

        edit = Edit()
        data = edit.load(path)      # change this dict in place
        note = edit.commit()

    Only the text that changed is rewritten, so comments and layout survive. Before
    anything is replaced, every new file is read back with the game's own parser and
    must mean exactly what was asked for. Old versions are copied to wct/backups/.
    """

    def __init__(self) -> None:
        self._files: dict[Path, dict] = {}      # path -> {raw, text, crlf, old, new, blocks, mistakes}
        self._moves: list[tuple[Path, Path]] = []
        self._done: list[tuple[Path, bytes | None]] = []

    def load(self, path: Path) -> dict:
        if path not in self._files:
            raw = path.read_bytes() if path.exists() else None
            text = (raw or b"").decode("utf-8")
            mistakes: list[str] = []
            old = toml_load(path, mistakes) if raw is not None else {}
            self._files[path] = {"raw": raw, "crlf": "\r\n" in text, "text": text.replace("\r\n", "\n"),
                                 "old": old, "new": copy.deepcopy(old), "blocks": [],
                                 "mistakes": mistakes}
        return self._files[path]["new"]

    def add_block(self, path: Path, type_: str, record: dict, text: str) -> None:
        """Append a record using its own text from another file."""
        self.load(path)
        self._files[path]["blocks"].append((type_, record, text))

    def move(self, src: Path, dst: Path) -> None:
        if dst.exists():
            raise WctError(f"{_rel(dst)} already exists")
        self._moves.append((src, dst))

    def _render(self, path: Path, f: dict) -> tuple[str, str]:
        """Return (text, note) for one file, checked by reading it back."""
        want = copy.deepcopy(f["new"])
        for type_, record, _ in f["blocks"]:
            want.setdefault(type_, []).append(record)
        tmp = path.with_name(path.name + ".wct-tmp")
        got: dict = {}

        def attempt(text: str) -> str | None:
            nonlocal got
            tmp.write_bytes((text.replace("\n", "\r\n") if f["crlf"] else text).encode("utf-8"))
            got = toml_load(tmp, [])
            return text if toml_edit.same(got, want) else None

        path.parent.mkdir(parents=True, exist_ok=True)
        try:
            try:
                doc = toml_edit.Document(f["text"])
                doc.update(f["old"], f["new"])
                for _, _, block in f["blocks"]:
                    doc.add_text(block)
                text = attempt(doc.render())
            except toml_edit.TomlEditError:
                text = None
            if text is not None:
                return text, ""
            if f["mistakes"]:
                # Rewriting the file would lose what couldn't be read.
                raise WctError(f"Not saved: first correct {_rel(path)} in a text editor, "
                               + "; ".join(f["mistakes"]))
            opening = re.match(r"(?:[ \t]*(?:#[^\n]*)?\n)*", f["text"]).group()
            text = attempt(toml_edit.whole_file(want, opening))
            if text is not None:
                return text, f"{path.name} had to be rewritten, so its comments were lost. The old file is in wct/backups."
        except toml_edit.TomlEditError as e:
            raise WctError(str(e)) from None
        finally:
            tmp.unlink(missing_ok=True)
        raise WctError(f"Not saved: the game would misread this text: {_first_difference(want, got)!r}.")

    def commit(self) -> str:
        """Write everything. Returns a note for the user, usually ""."""
        out: list[tuple[Path, bytes, bytes | None]] = []
        notes = []
        for path, f in self._files.items():
            if f["raw"] is not None and not f["blocks"] and toml_edit.same(f["old"], f["new"]):
                continue
            text, note = self._render(path, f)
            if note:
                notes.append(note)
            out.append((path, (text.replace("\n", "\r\n") if f["crlf"] else text).encode("utf-8"), f["raw"]))
        try:
            for path, _, raw in out:
                if raw is not None:
                    _backup(path)
            for path, content, raw in out:
                _replace(path, content)
                self._done.append((path, raw))
            for src, dst in self._moves:
                dst.parent.mkdir(parents=True, exist_ok=True)
                raw = src.read_bytes()
                _replace(dst, raw)
                self._done.append((dst, None))
                src.unlink()
                self._done.append((src, raw))
        except OSError as e:
            self.rollback()
            raise WctError(f"Nothing was changed: {e}") from None
        return " ".join(notes)

    def rollback(self) -> None:
        for path, raw in reversed(self._done):
            if raw is None:
                path.unlink(missing_ok=True)
            else:
                _replace(path, raw)
        self._done.clear()


def _replace(path: Path, content: bytes) -> None:
    """Write a file in one step, so a crash cannot leave half of it."""
    path.parent.mkdir(parents=True, exist_ok=True)
    _parsed.pop(path, None)
    tmp = path.with_name(path.name + ".wct-tmp")
    try:
        tmp.write_bytes(content)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _backup(path: Path) -> None:
    """Copy a file into wct/backups/<world>/... and drop the oldest copies."""
    folder = BACKUP_DIR / path.relative_to(DATA_DIR).parent
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y-%m-%d_%H-%M-%S") + f"-{time.time_ns() // 1_000_000 % 1000:03d}"
    shutil.copy2(path, folder / f"{path.stem}.{stamp}{path.suffix}")
    copies = sorted(p for p in folder.iterdir()
                    if re.fullmatch(re.escape(path.stem) + r"\.\d{4}(-\d\d){2}_\d\d(-\d\d){2}-\d{3}"
                                    + re.escape(path.suffix), p.name))
    for old in copies[:-KEEP_BACKUPS]:
        old.unlink(missing_ok=True)


def _first_difference(a, b):
    """The first piece of `a` that is not the same in `b`, for an error message."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k, v in a.items():
            if not toml_edit.same(v, b.get(k)):
                return _first_difference(v, b.get(k))
    if isinstance(a, list) and isinstance(b, list) and len(a) == len(b):
        for x, y in zip(a, b):
            if not toml_edit.same(x, y):
                return _first_difference(x, y)
    return a


# ── Reading worlds ────────────────────────────────────────────────────────────

_parsed: dict[Path, tuple] = {}


def _read(path: Path) -> dict:
    """toml_load(), but quick for a file that has not changed since the last call.

    The result is shared: only add keys that start with _ to it. Edit has its own copies.
    """
    stat = path.stat()
    version = (stat.st_mtime_ns, stat.st_size)
    hit = _parsed.get(path)
    if hit is None or hit[0] != version:
        hit = _parsed[path] = (version, toml_load(path, []))
    return hit[1]


def _world_files(world_dir: Path):
    """Yield (kind, zone_id, path) for every TOML file in a world. See refs.sources()."""
    if (world_dir / "config.toml").exists():
        yield "config", "", world_dir / "config.toml"
    by_folder = {folder: kind for kind, folder in FOLDERS.items()}
    for zone in sorted(world_dir.iterdir()):
        if not zone.is_dir() or zone.name in NOT_ZONES:
            continue
        for path in sorted(zone.rglob("*.toml")):
            parts = path.relative_to(zone).parts
            if zone.name == "shared":
                kind = "dialogue"
            elif parts == ("zone.toml",):
                kind = "zone"
            else:
                kind = by_folder.get(parts[0], "main") if len(parts) == 2 else "main"
            yield kind, zone.name, path


def _find_ids(world_dir: Path, type_: str, id_: str) -> list[tuple[Path, int]]:
    """Everywhere an object with this type and ID is defined: (file, position in the file)."""
    if type_ in FOLDERS:
        return [(p, 0) for kind, _, p in _world_files(world_dir) if kind == type_ and p.stem == id_]
    hits = []
    for kind, _, path in _world_files(world_dir):
        if kind == "main":
            for i, rec in enumerate(_read(path).get(type_) or []):
                if isinstance(rec, dict) and rec.get("id") == id_:
                    hits.append((path, i))
    return hits


def _check_free(world_dir: Path, type_: str, id_: str) -> None:
    hits = _find_ids(world_dir, type_, id_)
    if hits:
        raise WctError(f"Another {type_} already has the ID '{id_}' ({_rel(hits[0][0])})")


def _record(data: dict, type_: str, id_: str, idx=None) -> int:
    """Position of a record in its file. idx is where the browser last saw it."""
    recs = data.get(type_) or []
    if isinstance(idx, int) and 0 <= idx < len(recs) and recs[idx].get("id") == id_:
        return idx
    hits = [i for i, r in enumerate(recs) if r.get("id") == id_]
    if len(hits) == 1:
        return hits[0]
    raise WctError(f"{type_} '{id_}' was not found in the file. Press Reload and try again." if not hits
                   else f"The file has {len(hits)} {type_}s with the ID '{id_}'. Press Reload and try again.")


def _collect_refs(world_dir: Path, world: dict) -> None:
    """Fill world["refs"] and world["flags"]: everything that points at an object or uses a flag."""
    names = {(t, r.get("id")): r.get("name") for z in world["zones"].values()
             for t in RECORDS for r in z.get("processes" if t == "process" else t + "s", [])}
    out, flags = [], []
    for kind, zone_id, path in _world_files(world_dir):
        try:
            data = _read(path)
        except Exception:
            continue
        stem = path.stem
        for type_, id_, rec in refs.sources(kind, data):
            if type_ == "zone":
                id_, name = zone_id, data.get("name") or zone_id
            elif type_ == "config":
                id_, name = "config", "World config"
            elif type_ == "file":
                id_ = name = _rel(path)
            elif type_ == "quest":
                id_, name = stem, data.get("title") or stem
            elif type_ in FOLDERS:
                id_, name = stem, names.get(("npc", stem)) or data.get("name") or stem
            else:
                name = rec.get("name") or id_
            src = {"type": type_, "zone_id": zone_id, "id": id_, "name": name}
            for types, _, _, value, where in refs.walk(rec):
                if types == ("flag",):
                    flags.append({**src, "target": value, "context": where})
                else:
                    out.extend({**src, "target_type": t, "target": value, "context": where} for t in types)
            if type_ == "npc" and str(rec.get("dialogue_file", "")).startswith("shared/"):
                out.append({**src, "target_type": "dialogue", "context": "dialogue_file",
                            "target": Path(rec["dialogue_file"]).stem})
        if kind in ("dialogue", "crafting") and zone_id != "shared":
            out.append({"type": kind, "zone_id": zone_id, "id": stem, "name": names.get(("npc", stem)) or stem,
                        "target_type": "npc", "target": stem,
                        "context": "conversation" if kind == "dialogue" else "commissions"})
    world["refs"], world["flags"] = out, flags


def _load_world(world_id: str) -> dict:
    """Load a world's zones into a JSON-serialisable structure."""
    try:
        world_base = _world_dir(world_id)
    except WctError as e:
        return {"error": str(e), "zones": {}, "refs": [], "flags": []}
    world = {
        "zones":  {},   # zone_id → {rooms, items, npcs, quests, dialogues, companions, crafting}
    }
    skip = {"zone_state", "players", "__pycache__", "shared", "scripts"}
    for zone_dir in sorted(world_base.iterdir()):
        if not zone_dir.is_dir() or zone_dir.name in skip:
            continue
        # Skip non-zone dirs (config.py is a file, not a dir)
        zid = zone_dir.name
        zone: dict = {
            "id":         zid,
            "rooms":      [],
            "items":      [],
            "npcs":       [],
            "quests":     [],
            "dialogues":  [],
            "companions": [],
            "crafting":   [],
            "styles":     [],
            "processes":  [],
            "files":      [],   # all .toml files found
        }

        # Main TOML files (rooms, items, npcs, etc.)
        for path in sorted(zone_dir.glob("*.toml")):
            try:
                data = _read(path)
            except Exception as e:
                data = {"_error": str(e)}
            if path.name == "zone.toml":
                zone["meta"] = {
                    "id":            data.get("id", zid),
                    "name":          data.get("name", zid),
                    "description":   data.get("description", ""),
                    "admin_comment": data.get("admin_comment", _zone_comment_template()),
                    "prefix":        data.get("prefix", ""),
                    "_file":         str(path.relative_to(ROOT)),
                }
                continue
            zone["files"].append(str(path.relative_to(ROOT)))
            for i, room in enumerate(data.get("room", [])):
                room["_file"], room["_idx"] = _rel(path), i
                zone["rooms"].append(room)
            for i, item in enumerate(data.get("item", [])):
                item["_file"], item["_idx"] = _rel(path), i
                zone["items"].append(item)
            for i, npc in enumerate(data.get("npc", [])):
                npc["_file"], npc["_idx"] = _rel(path), i
                zone["npcs"].append(npc)

        # Quests
        quest_dir = zone_dir / "quests"
        if quest_dir.exists():
            for path in sorted(quest_dir.glob("*.toml")):
                try:
                    data = _read(path)
                    data["_file"] = str(path.relative_to(ROOT))
                    data["_id"]   = path.stem
                    zone["quests"].append(data)
                except Exception:
                    pass

        # Dialogues
        dlg_dir = zone_dir / "dialogues"
        if dlg_dir.exists():
            for path in sorted(dlg_dir.glob("*.toml")):
                try:
                    data = _read(path)
                    data["_file"]   = str(path.relative_to(ROOT))
                    data["_npc_id"] = path.stem
                    zone["dialogues"].append(data)
                except Exception:
                    pass

        # Companions
        comp_dir = zone_dir / "companions"
        if comp_dir.exists():
            for path in sorted(comp_dir.glob("*.toml")):
                try:
                    data = _read(path)
                    data["_file"] = str(path.relative_to(ROOT))
                    zone["companions"].append(data)
                except Exception:
                    pass

        # Crafting
        craft_dir = zone_dir / "crafting"
        if craft_dir.exists():
            for path in sorted(craft_dir.glob("*.toml")):
                try:
                    data = _read(path)
                    data["_file"]   = str(path.relative_to(ROOT))
                    data["_npc_id"] = path.stem
                    zone["crafting"].append(data)
                except Exception:
                    pass

        # Styles
        styles_dir = zone_dir / "styles"
        if styles_dir.exists():
            for path in sorted(styles_dir.glob("*.toml")):
                try:
                    data = _read(path)
                    for i, style in enumerate(data.get("style", [])):
                        style["_file"], style["_idx"] = _rel(path), i
                        zone["styles"].append(style)
                except Exception:
                    pass

        # Processes
        proc_file = zone_dir / "processes.toml"
        if proc_file.exists():
            try:
                data = _read(proc_file)
                for i, proc in enumerate(data.get("process", [])):
                    proc["_file"], proc["_idx"] = _rel(proc_file), i
                    zone["processes"].append(proc)
            except Exception:
                pass

        world["zones"][zid] = zone

    # Shared dialogues — data/<world_id>/shared/*.toml
    # Scanned separately so they don't appear as a game zone, but are
    # accessible via the NPC editor "Open/Create Shared Dialogue" button.
    shared_dir = world_base / "shared"
    if shared_dir.exists():
        shared_dlgs = []
        for path in sorted(shared_dir.glob("*.toml")):
            try:
                data = _read(path)
                data["_file"]   = str(path.relative_to(ROOT))
                data["_npc_id"] = path.stem
                shared_dlgs.append(data)
            except Exception:
                pass
        if shared_dlgs:
            world["zones"]["shared"] = {
                "id":         "shared",
                "_is_shared": True,
                "rooms":      [], "items":    [], "npcs":      [],
                "quests":     [], "crafting": [], "companions":[], "styles": [],
                "processes":  [], "files":    [],
                "dialogues":  shared_dlgs,
            }

    _collect_refs(world_base, world)
    return world


# ── Changing worlds ───────────────────────────────────────────────────────────
# One function per POST endpoint. Each returns the reply, or raises WctError.

def _public(record: dict) -> dict:
    """A record from the browser, without its _file, _idx and other private keys."""
    return {k: v for k, v in record.items() if not k.startswith("_") and v is not None}


def _save_records(b: dict) -> dict:
    """Save some [[type]] records. Every other record is left as it is on disk.

    saves: [{file, type, records}], all written or none. In records, {id, idx, data}
    replaces a record and {id, idx, set} changes only the given fields (null removes one).
    """
    edit = Edit()
    for save in b.get("saves", []):
        path, type_ = _data_file(save.get("file")), save.get("type")
        if type_ not in RECORDS:
            raise WctError(f"Unsupported type '{type_}'")
        data = edit.load(path)
        for rec in save.get("records", []):
            i = _record(data, type_, rec.get("id", ""), rec.get("idx"))
            old = data[type_][i]
            if "set" in rec:
                new = {k: v for k, v in {**old, **rec["set"]}.items() if v is not None}
            else:
                new = toml_edit.merged(old, _public(rec["data"]))
            if new.get("id") != old.get("id"):
                world_dir = DATA_DIR / path.relative_to(DATA_DIR).parts[0]
                _check_free(world_dir, type_, _name(new.get("id"), "ID"))
            data[type_][i] = new
    return {"ok": True, "note": edit.commit()}


def _write_file(b: dict) -> dict:
    """Save a file that holds one object: a quest, conversation or commission list."""
    path = _data_file(b.get("file"))
    if path.parent.name not in FOLDERS.values() and path.parent.name != "shared":
        raise WctError(f"Use save_records for {path.name}")
    edit = Edit()
    data = edit.load(path)
    new = toml_edit.merged(data, _public(b.get("data") or {}))
    data.clear()
    data.update(new)
    return {"ok": True, "note": edit.commit()}


CONFIG_KEYS = ("world_name", "new_char_hp", "currency_name", "currency_abbrev", "use_currency", "default_style",
               "vision_threshold", "equipment_slots", "skills", "defeat", "player_attrs", "status_effect")


def _config_in_use() -> dict:
    """The world's settings as the game sees them, under their config.toml names."""
    return {
        "world_name": wc.WORLD_NAME, "new_char_hp": wc.NEW_CHAR_HP, "currency_name": wc.CURRENCY_NAME,
        "currency_abbrev": wc.CURRENCY_ABBREV, "use_currency": wc.USE_CURRENCY, "default_style": wc.DEFAULT_STYLE,
        "vision_threshold": wc.VISION_THRESHOLD, "equipment_slots": list(wc.EQUIPMENT_SLOTS),
        "skills": wc.SKILLS, "defeat": wc.DEFEAT, "player_attrs": wc.PLAYER_ATTRS,
        "status_effect": wc.STATUS_EFFECTS,
    }


def _write_config(b: dict) -> dict:
    """Save world settings. Only settings that differ from what is in use are written."""
    world_dir = _world_dir(b.get("world_id"))
    cfg = b.get("config") or {}
    path = world_dir / "config.toml"
    wc.init(world_dir)
    using = copy.deepcopy(_config_in_use()) if path.exists() else {}
    edit = Edit()
    data = edit.load(path)
    for key in CONFIG_KEYS:
        new, now = cfg.get(key), using.get(key)
        if toml_edit.same(new, now) or new in (None, "", [], {}) and now in (None, "", [], {}):
            continue
        if key == "currency_abbrev" and not new and "currency_abbrev" not in data:
            continue
        if new in (None, "", [], {}):
            data.pop(key, None)
        elif isinstance(new, dict) and isinstance(now, dict) and key == "defeat":
            block = data.setdefault(key, {})
            for k in set(new) | set(now):
                if new.get(k) is None:
                    block.pop(k, None)
                elif not toml_edit.same(new[k], now.get(k)):
                    block[k] = new[k]
        else:
            data[key] = new
    note = edit.commit()
    wc.init(world_dir)
    return {"ok": True, "note": note}


def _target_file(zone_dir: Path, type_: str, id_: str) -> Path:
    """Where a new object of this type is stored."""
    if type_ in FOLDERS:
        return (zone_dir if zone_dir.name == "shared" else zone_dir / FOLDERS[type_]) / f"{id_}.toml"
    if type_ == "style":
        return zone_dir / "styles" / "styles.toml"
    return zone_dir / ("processes.toml" if type_ == "process" else f"{type_}s.toml")


def _create(b: dict, type_: str, id_: str, record: dict) -> dict:
    zone_dir = _zone_dir(b.get("world_id"), b.get("zone_id"), shared_ok=type_ == "dialogue")
    id_ = _name(id_, "ID")
    path = _target_file(zone_dir, type_, id_)
    if type_ in ("dialogue", "crafting"):           # named after their NPC, so checked per folder
        if path.exists():
            raise WctError(f"{_rel(path)} already exists")
    else:
        _check_free(zone_dir.parent, type_, id_)
    edit = Edit()
    data = edit.load(path)
    if type_ in FOLDERS:
        data.update(record)
    else:
        data.setdefault(type_, []).append(record)
    return {"ok": True, "note": edit.commit(), "file": _rel(path), "new_id": id_}


def _create_record(type_: str):
    def create(b: dict) -> dict:
        record = _public(b.get(type_) or {})
        return _create(b, type_, record.get("id"), record)
    return create


def _create_dialogue(b: dict) -> dict:
    return _create(b, "dialogue", b.get("npc_id"),
                   {"node": [{"id": "root", "line": "Hello, traveller."}], "response": []})


def _create_crafting(b: dict) -> dict:
    return _create(b, "crafting", b.get("npc_id"), {"commission": []})


def _clone(b: dict, src_world, src_zone, dest_world, dest_zone) -> dict:
    """Copy an object under a new ID, in the same zone or to another world."""
    type_, src_id = b.get("type"), _name(b.get("source_id"), "ID")
    if type_ in RECORDS:
        data = toml_load(_data_file(b.get("file")))
        record = copy.deepcopy(data[type_][_record(data, type_, src_id, b.get("idx"))])
    elif type_ in FOLDERS:
        path = _target_file(_zone_dir(src_world, src_zone, shared_ok=type_ == "dialogue"), type_, src_id)
        if not path.is_file():
            raise WctError(f"{_rel(path)} not found")
        record = toml_load(path)
    else:
        raise WctError(f"Unsupported type '{type_}'")
    new_id = _name(b.get("new_id"), "New ID")
    if type_ in RECORDS or type_ in ("quest", "companion"):
        record["id"] = new_id
    for commission in record.get("commission", []) if type_ == "crafting" else []:
        if "npc_id" in commission:
            commission["npc_id"] = new_id
    return _create({"world_id": dest_world, "zone_id": dest_zone}, type_, new_id, record)


def _clone_object(b: dict) -> dict:
    return _clone(b, b.get("world_id"), b.get("zone_id"), b.get("world_id"), b.get("zone_id"))


def _copy_to_world(b: dict) -> dict:
    return _clone(b, b.get("source_world_id"), b.get("source_zone_id"),
                  b.get("target_world_id"), b.get("target_zone_id"))


def _delete_object(b: dict) -> dict:
    type_, id_ = b.get("type"), b.get("id", "")
    if type_ in RECORDS:
        edit = Edit()
        data = edit.load(_data_file(b.get("file")))
        data[type_].pop(_record(data, type_, id_, b.get("idx")))
        if not data[type_]:
            del data[type_]
        return {"ok": True, "note": edit.commit()}
    if type_ not in FOLDERS:
        raise WctError(f"Unsupported type '{type_}'")
    path = _target_file(_zone_dir(b.get("world_id"), b.get("zone_id"), shared_ok=type_ == "dialogue"),
                        type_, _name(id_, "ID"))
    if not path.is_file():
        raise WctError(f"{_rel(path)} not found")
    _backup(path)
    path.unlink()
    return {"ok": True}


def _rename_id(b: dict) -> dict:
    """Rename an object everywhere in its world: its record, every reference, and files named after it."""
    world_dir, type_ = _world_dir(b.get("world_id")), b.get("type")
    old, new = str(b.get("old_id") or ""), _name(b.get("new_id"), "New ID")
    if type_ not in RECORDS and type_ != "quest":
        raise WctError(f"A {type_} cannot be renamed here")
    if old == new:
        return {"ok": True, "changed": []}
    _check_free(world_dir, type_, new)
    home = _find_ids(world_dir, type_, old)
    if len(home) != 1:
        raise WctError(f"{type_} '{old}' was not found. Press Reload and try again." if not home
                       else f"{len(home)} {type_}s use the ID '{old}'. Give one of them a new ID with 'Save ID only'.")

    edit, changed = Edit(), []
    for kind, zone_id, path in _world_files(world_dir):
        data = edit.load(path)
        hit = refs.rename(kind, data, type_, old, new)
        if path == home[0][0]:
            if type_ == "quest":
                if "id" in data:
                    data["id"] = new
            else:
                data[type_][home[0][1]]["id"] = new
            hit = True
        if type_ == "npc" and kind == "main":
            for npc in data.get("npc") or []:
                if npc.get("dialogue") == old:
                    npc["dialogue"] = hit = new
        if hit:
            changed.append(path)
        # Files named after the object
        if path.stem == old and zone_id != "shared" and (
                type_ == "npc" and kind in ("dialogue", "crafting") or type_ == kind == "quest"):
            edit.move(path, path.with_name(f"{new}.toml"))
            changed.append(path)
    note = edit.commit()
    return {"ok": True, "changed": sorted({_rel(p) for p in changed}), "note": note}


# ── Zones and worlds ──────────────────────────────────────────────────────────

def _create_zone(b: dict) -> dict:
    zone_id = _name(str(b.get("zone_id") or "").strip().lower().replace(" ", "_"), "Zone ID")
    zone_dir = _world_dir(b.get("world_id")) / zone_id
    if zone_id == "shared" or zone_id in NOT_ZONES:
        raise WctError(f"'{zone_id}' is a reserved name")
    if zone_dir.exists():
        raise WctError(f"Zone '{zone_id}' already exists")
    name = str(b.get("name") or "").strip() or zone_id
    zone_dir.mkdir()
    (zone_dir / "zone.toml").write_text(toml_edit.whole_file({"id": zone_id, "name": name}), encoding="utf-8")
    for kind in ("rooms", "items", "npcs"):
        (zone_dir / f"{kind}.toml").write_text(f"# {zone_id} {kind}\n", encoding="utf-8")
    return {"ok": True, "zone_id": zone_id}


def _zone_comment(b: dict) -> dict:
    """Save zone.toml: the zone's name, description, ID prefix and notes."""
    zone_dir = _zone_dir(b.get("world_id"), b.get("zone_id"))
    path = zone_dir / "zone.toml"
    edit = Edit()
    data = edit.load(path)
    if not path.exists():
        data.update({"id": zone_dir.name, "name": zone_dir.name})
    data["admin_comment"] = b.get("admin_comment") or ""
    if b.get("name") is not None:
        data["name"] = b["name"] or zone_dir.name
    for key in ("prefix", "description"):
        if b.get(key):
            data[key] = b[key]
        elif b.get(key) is not None:
            data.pop(key, None)
    return {"ok": True, "note": edit.commit()}


def _zone_contents(world_id, zone_id) -> list[dict]:
    """Everything in a zone that would be lost with it: {key, type, id, name, file, idx}."""
    zone_dir = _zone_dir(world_id, zone_id)
    out = []

    def add(type_, id_, name, path, idx=0):
        out.append({"key": f"{type_}|{path.relative_to(zone_dir).as_posix()}|{idx}", "type": type_,
                    "id": id_, "name": name or "", "file": _rel(path), "idx": idx})

    kinds = {p: k for k, z, p in _world_files(zone_dir.parent) if z == zone_dir.name}
    for path in sorted(p for p in zone_dir.rglob("*") if p.is_file() and "__pycache__" not in p.parts):
        kind = kinds.get(path)
        if kind == "zone":
            continue
        if kind in FOLDERS:
            data = _read(path)
            add(kind, path.stem, data.get("title") or data.get("name"), path)
            continue
        data = _read(path) if kind == "main" else {}
        records = [(t, i, r) for t in RECORDS for i, r in enumerate(data.get(t) or []) if isinstance(r, dict)]
        for t, i, r in records:
            add(t, r.get("id", ""), r.get("name"), path, i)
        extra = [k for k in data if k not in RECORDS]
        if records and extra:
            add("other", ", ".join(extra), f"other settings in {path.name}", path)
        elif not records and (extra or kind is None):
            add("file", path.relative_to(zone_dir).as_posix(), "", path)
    return out


def _delete_zone(b: dict) -> dict:
    """Delete a zone after moving out whatever the user chose to keep.

    choices: {key: "" to delete, or the zone to move to}. It must name everything in the zone.
    """
    zone_dir = _zone_dir(b.get("world_id"), b.get("zone_id"))
    contents, choices = _zone_contents(b.get("world_id"), b.get("zone_id")), b.get("choices") or {}
    if {c["key"] for c in contents} != set(choices):
        raise WctError("The zone's contents have changed. Close this window, press Reload and try again.")
    edit = Edit()
    docs: dict[Path, tuple] = {}
    for c in contents:
        dest = choices[c["key"]]
        if not dest:
            continue
        dest_dir = _zone_dir(b.get("world_id"), dest)
        if dest_dir == zone_dir:
            raise WctError("Pick a different zone to move things to")
        src = ROOT / c["file"]
        if c["type"] == "other":
            raise WctError(f"'{c['id']}' in {src.name} cannot be moved. Copy it by hand first, or choose Delete.")
        if c["type"] not in RECORDS:
            edit.move(src, dest_dir / src.relative_to(zone_dir))
            continue
        if src not in docs:
            data = toml_load(src)
            try:
                docs[src] = data, toml_edit.Document(src.read_text(encoding="utf-8"))
            except toml_edit.TomlEditError:
                docs[src] = data, None
        data, doc = docs[src]
        record = data[c["type"]][c["idx"]]
        text = doc.record_text(c["type"], c["idx"]) if doc else toml_edit.encode_block(f"[[{c['type']}]]", record)
        edit.add_block(_target_file(dest_dir, c["type"], c["id"]), c["type"], record, text)

    # The whole zone goes to the backups first, so moving files out of it loses nothing.
    kept = BACKUP_DIR / zone_dir.parent.name / f"{zone_dir.name}.deleted-{time.strftime('%Y-%m-%d_%H-%M-%S')}"
    shutil.copytree(zone_dir, kept)
    note = edit.commit()
    try:
        shutil.rmtree(zone_dir)
    except OSError as e:
        shutil.copytree(kept, zone_dir, dirs_exist_ok=True)
        edit.rollback()
        raise WctError(f"Nothing was changed: {e}") from None
    return {"ok": True, "note": note, "backup": _rel(kept)}


def _create_world(b: dict) -> dict:
    world_id = _name(str(b.get("world_id") or "").strip().lower().replace(" ", "_"), "World ID")
    name = str(b.get("world_name") or "").strip()
    if not name:
        raise WctError("World name is required")
    world_dir = DATA_DIR / world_id
    if world_dir.exists() or world_id in NOT_ZONES:
        raise WctError(f"World '{world_id}' already exists")
    world_dir.mkdir(parents=True)
    (world_dir / "config.toml").write_text(toml_edit.whole_file({
        "world_name": name, "currency_name": str(b.get("currency_name") or "").strip() or "gold",
        "default_style": "brawling", "new_char_hp": 100, "vision_threshold": 3,
    }), encoding="utf-8")
    _create_zone({"world_id": world_id, "zone_id": f"{world_id}_start"})
    return {"ok": True, "world_id": world_id}


def _write_world_md(b: dict) -> dict:
    path = _world_dir(b.get("world_id")) / "world.md"
    if path.exists():
        _backup(path)
    _replace(path, str(b.get("content") or "").encode("utf-8"))
    return {"ok": True}


# ── Markdown → HTML renderer (for /manual endpoint) ──────────────────────────

def _slugify(text: str) -> str:
    """Convert heading text to a stable, URL-safe anchor ID."""
    text = text.lower()
    text = re.sub(r'[^\w\s-]', '', text)
    text = re.sub(r'[\s_]+', '-', text)
    text = re.sub(r'-+', '-', text)
    return text.strip('-')


def _render_manual_html(md_text: str, title: str = "Manual") -> str:
    """
    Convert a subset of Markdown to a full HTML page.
    Handles: fenced code blocks, tables, ATX headings, horizontal rules,
    unordered/ordered lists, blockquotes, and inline bold/italic/code/links.
    Returns a complete HTML string with embedded CSS and a generated TOC.
    """

    # ── inline processor ─────────────────────────────────────────────────────
    def _inline(text: str) -> str:
        # Escape HTML entities first
        text = text.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
        # Inline code (restore angle brackets inside)
        text = re.sub(r'`([^`]+)`',
                      lambda m: f'<code>{m.group(1)}</code>', text)
        # Bold
        text = re.sub(r'\*\*(.+?)\*\*', r'<strong>\1</strong>', text)
        # Italic
        text = re.sub(r'\*(.+?)\*', r'<em>\1</em>', text)
        # Links [text](url)
        text = re.sub(r'\[([^\]]+)\]\(([^)]+)\)',
                      r'<a href="\2">\1</a>', text)
        return text

    # ── slug tracker (handles duplicates) ────────────────────────────────────
    seen_slugs: dict[str, int] = {}
    def _unique_slug(text: str) -> str:
        base = _slugify(text)
        if base not in seen_slugs:
            seen_slugs[base] = 0
            return base
        seen_slugs[base] += 1
        return f"{base}-{seen_slugs[base]}"

    # ── line-by-line state machine ────────────────────────────────────────────
    lines      = md_text.split('\n')
    body_parts: list[str] = []
    toc_items:  list[tuple[int, str, str]] = []  # (level, text, slug)

    state  = 'normal'   # 'normal' | 'code' | 'table' | 'ul' | 'ol' | 'bq' | 'para'
    buf:   list[str] = []

    def flush_buf() -> None:
        if not buf:
            return
        if state == 'para':
            body_parts.append(f'<p>{_inline(" ".join(buf))}</p>')
        elif state == 'ul':
            items = '\n'.join(f'  <li>{_inline(l)}</li>' for l in buf)
            body_parts.append(f'<ul>\n{items}\n</ul>')
        elif state == 'ol':
            items = '\n'.join(f'  <li>{_inline(l)}</li>' for l in buf)
            body_parts.append(f'<ol>\n{items}\n</ol>')
        elif state == 'bq':
            inner = _inline(' '.join(buf))
            body_parts.append(f'<blockquote><p>{inner}</p></blockquote>')
        elif state == 'table':
            rows_html = []
            header_done = False
            for row in buf:
                cells = [c.strip() for c in row.strip('|').split('|')]
                if all(re.match(r'^[-: ]+$', c) for c in cells if c):
                    if not header_done:
                        header_done = True  # separator row consumed
                    continue
                tag = 'th' if not header_done else 'td'
                row_html = ''.join(f'<{tag}>{_inline(c)}</{tag}>' for c in cells)
                rows_html.append(f'<tr>{row_html}</tr>')
            body_parts.append('<table>\n' + '\n'.join(rows_html) + '\n</table>')
        buf.clear()

    def set_state(new_state: str) -> None:
        nonlocal state
        if state != new_state:
            flush_buf()
            state = new_state

    for line in lines:
        # ── code block ───────────────────────────────────────────────────────
        if state == 'code':
            if re.match(r'^\s*```', line):
                body_parts.append('</code></pre>')
                state = 'normal'
            else:
                escaped = line.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')
                body_parts.append(escaped)
            continue

        if re.match(r'^\s*```', line):
            flush_buf(); state = 'normal'
            lang = line.strip()[3:].strip()
            cls  = f' class="language-{lang}"' if lang else ''
            body_parts.append(f'<pre><code{cls}>')
            state = 'code'
            continue

        # ── headings ─────────────────────────────────────────────────────────
        m = re.match(r'^(#{1,6})\s+(.+)$', line)
        if m:
            flush_buf(); state = 'normal'
            level = len(m.group(1))
            text  = m.group(2).strip()
            slug  = _unique_slug(text)
            if level <= 3:
                toc_items.append((level, text, slug))
            body_parts.append(
                f'<h{level} id="{slug}">'
                f'<a class="anchor" href="#{slug}">#</a> {_inline(text)}'
                f'</h{level}>')
            continue

        # ── horizontal rule ──────────────────────────────────────────────────
        if re.match(r'^-{3,}\s*$', line) or re.match(r'^\*{3,}\s*$', line):
            flush_buf(); state = 'normal'
            body_parts.append('<hr>')
            continue

        # ── blank line ───────────────────────────────────────────────────────
        if not line.strip():
            flush_buf(); state = 'normal'
            continue

        # ── table row ────────────────────────────────────────────────────────
        if line.lstrip().startswith('|') and '|' in line:
            if state != 'table':
                flush_buf(); state = 'table'
            buf.append(line)
            continue
        else:
            if state == 'table':
                flush_buf(); state = 'normal'

        # ── unordered list ───────────────────────────────────────────────────
        m = re.match(r'^[ \t]*[-*+]\s+(.+)$', line)
        if m:
            if state != 'ul':
                flush_buf(); state = 'ul'
            buf.append(m.group(1))
            continue

        # ── ordered list ─────────────────────────────────────────────────────
        m = re.match(r'^[ \t]*\d+\.\s+(.+)$', line)
        if m:
            if state != 'ol':
                flush_buf(); state = 'ol'
            buf.append(m.group(1))
            continue

        # ── blockquote ───────────────────────────────────────────────────────
        m = re.match(r'^>\s*(.*)', line)
        if m:
            if state != 'bq':
                flush_buf(); state = 'bq'
            buf.append(m.group(1))
            continue

        # ── paragraph text ───────────────────────────────────────────────────
        if state != 'para':
            flush_buf(); state = 'para'
        buf.append(line)

    flush_buf()

    # ── build TOC HTML ───────────────────────────────────────────────────────
    toc_html_parts = ['<nav id="toc"><div id="toc-inner">',
                      f'<div class="toc-title">{title}</div><ul>']
    for level, text, slug in toc_items:
        indent = 'toc-h3' if level == 3 else ''
        clean  = re.sub(r'<[^>]+>', '', _inline(text))
        toc_html_parts.append(
            f'<li class="{indent}"><a href="#{slug}">{clean}</a></li>')
    toc_html_parts.append('</ul></div></nav>')
    toc_html = '\n'.join(toc_html_parts)

    body_html = '\n'.join(body_parts)

    # ── full page ─────────────────────────────────────────────────────────────
    css = """
:root{--bg:#1a1a1a;--panel:#111;--border:#2a2a2a;--text:#d4d4d4;--dim:#888;
  --amber:#F29E00;--code-bg:#0d0d0d;--table-hdr:#222;}
*{box-sizing:border-box;margin:0;padding:0;}
html{scroll-behavior:smooth;}
body{background:var(--bg);color:var(--text);font-family:system-ui,sans-serif;
  font-size:15px;line-height:1.65;display:flex;min-height:100vh;}
#toc{width:240px;min-width:240px;background:var(--panel);border-right:1px solid var(--border);
  position:sticky;top:0;height:100vh;overflow-y:auto;flex-shrink:0;}
#toc-inner{padding:14px 0;}
.toc-title{color:var(--amber);font-weight:700;font-size:13px;
  padding:0 14px 10px;border-bottom:1px solid var(--border);margin-bottom:8px;}
#toc ul{list-style:none;}
#toc li a{display:block;padding:3px 14px;color:var(--dim);text-decoration:none;font-size:12px;}
#toc li a:hover{color:var(--amber);}
#toc .toc-h3 a{padding-left:26px;font-size:11px;}
#content{flex:1;max-width:860px;padding:40px 50px;overflow-x:hidden;}
h1,h2,h3,h4,h5,h6{color:var(--text);margin:1.8em 0 0.6em;}
h1,h2{color:var(--amber);border-bottom:1px solid var(--border);padding-bottom:4px;}
h3{color:#bbb;}
a.anchor{opacity:0;font-size:0.75em;text-decoration:none;color:var(--dim);margin-right:6px;}
h1:hover a.anchor,h2:hover a.anchor,h3:hover a.anchor,
h4:hover a.anchor,h5:hover a.anchor,h6:hover a.anchor{opacity:1;}
p{margin:0.6em 0;}
a{color:var(--amber);}
a:hover{text-decoration:underline;}
code{background:var(--code-bg);color:var(--amber);padding:1px 5px;border-radius:3px;
  font-family:Consolas,'Courier New',monospace;font-size:0.9em;}
pre{background:var(--code-bg);border:1px solid var(--border);border-radius:5px;
  padding:14px 16px;overflow-x:auto;margin:0.8em 0;}
pre code{background:none;padding:0;color:#c8c8c8;}
table{border-collapse:collapse;width:100%;margin:0.8em 0;font-size:14px;}
th,td{border:1px solid var(--border);padding:6px 12px;text-align:left;}
th{background:var(--table-hdr);color:var(--amber);}
tr:nth-child(even) td{background:rgba(255,255,255,.03);}
ul,ol{margin:0.5em 0 0.5em 1.6em;}
li{margin:0.25em 0;}
blockquote{border-left:3px solid var(--amber);margin:0.8em 0;
  padding:8px 14px;background:rgba(242,158,0,.06);color:var(--dim);}
blockquote p{margin:0;}
hr{border:none;border-top:1px solid var(--border);margin:1.6em 0;}
@media(max-width:700px){
  body{flex-direction:column;}
  #toc{width:100%;height:auto;position:static;border-right:none;border-bottom:1px solid var(--border);}
}
@media print{
  body{background:#fff;color:#000;display:block;}
  #toc{display:none;}
  #content{max-width:100%;padding:0;margin:0;}
  h1,h2{color:#000;border-bottom:1px solid #999;}
  h2{page-break-before:always;}
  h2:first-of-type{page-break-before:avoid;}
  code,pre{background:#f5f5f5;color:#000;border-color:#ccc;}
  th{background:#eee;}
  a{color:#000;}
  a.anchor{display:none;}
}
"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title}</title>
<style>{css}</style>
</head>
<body>
{toc_html}
<main id="content">
{body_html}
</main>
</body>
</html>"""


def _guarded(t: dict, quest_op: dict) -> list:
    """Wrap a quest op in the guard chosen in the trigger wizard."""
    quest_id   = quest_op["quest_id"]
    guard_flag = t.get("guard_flag")
    guard_type = t.get("guard_type", "flag" if guard_flag else "none")
    if guard_type == "flag" and guard_flag:
        return [{"op": "if_not_flag", "flag": guard_flag,
                 "then": [{"op": "set_flag", "flag": guard_flag}, quest_op]}]
    if guard_type == "quest_active":
        step = t.get("guard_step")
        return [{"op": "if_quest", "quest_id": quest_id, "step": 1 if step is None else int(step),
                 "then": [quest_op]}]
    if guard_type == "quest_complete":
        return [{"op": "if_quest_complete", "quest_id": quest_id, "then": [quest_op]}]
    return [quest_op]


def _apply_quest_trigger(edit: Edit, t: dict, world_id: str) -> None:
    """Add one staged trigger to the files in `edit`.

    Trigger dict keys:
      trigger_type  room_enter | item_get | item_use | npc_kill | npc_dialogue | npc_give
      zone_id       zone the entity lives in
      entity_id     id of the room/item/npc
      quest_id      quest this advances
      step          int step number, or None → complete_quest
      guard_type    none | flag | quest_active | quest_complete, with guard_flag / guard_step
      --- dialogue only ---
      node_id           id for the new dialogue node
      node_line         NPC's text for the new node
      parent_node_id    existing node id to attach the response to
      response_text     player's response text
      response_condition  flag name for response condition, or None
      --- npc_give only ---
      item_id         item the player gives
      accept_message  message shown on accept
    """
    ttype, entity_id, quest_id = t.get("trigger_type"), t.get("entity_id"), t.get("quest_id")
    if not all([ttype, t.get("zone_id"), entity_id, quest_id]):
        raise WctError("Missing required fields in trigger")
    zone_dir = _zone_dir(world_id, t["zone_id"])
    step = t.get("step")
    ops = _guarded(t, {"op": "complete_quest", "quest_id": quest_id} if step is None else
                      {"op": "advance_quest", "quest_id": quest_id, "step": int(step)})

    fields = {"room_enter": ("room", "on_enter"), "item_get": ("item", "on_get"), "item_use": ("item", "on_use"),
              "npc_kill": ("npc", "kill_script"), "npc_give": ("npc", "give_accepts")}
    if ttype in fields:
        type_, field = fields[ttype]
        home = _find_ids(zone_dir.parent, type_, entity_id)
        if len(home) != 1:
            raise WctError(f"found {len(home)} {type_}s with this ID")
        if ttype == "npc_give":
            if not t.get("item_id"):
                raise WctError("an item is required")
            ops = [{"item_id": t["item_id"], "message": t.get("accept_message", ""), "script": ops}]
        path, i = home[0]
        record = edit.load(path)[type_][i]
        record[field] = list(record.get(field) or []) + ops

    elif ttype == "npc_dialogue":
        node_id = str(t.get("node_id") or "").strip()
        if not node_id:
            raise WctError("a node ID is required")
        dlg = edit.load(_target_file(zone_dir, "dialogue", _name(entity_id, "NPC ID")))
        if not dlg:
            dlg["node"] = [{"id": "root", "line": "Hello, traveller."}]
        if any(n.get("id") == node_id for n in dlg.get("node", [])):
            raise WctError(f"the conversation already has a node called '{node_id}'")
        dlg.setdefault("node", []).append({"id": node_id, "line": t.get("node_line", ""), "script": ops})
        response = {"node": t.get("parent_node_id") or "root", "text": t.get("response_text", ""), "next": node_id}
        if t.get("response_condition"):
            response["condition"] = {"flag": t["response_condition"]}
        dlg.setdefault("response", []).append(response)
    else:
        raise WctError(f"Unknown trigger type: {ttype}")


def _save_staged_triggers(b: dict) -> dict:
    edit = Edit()
    for trig in b.get("triggers", []):
        try:
            _apply_quest_trigger(edit, trig, b.get("world_id"))
        except WctError as e:
            raise WctError(f"{trig.get('entity_id', '?')}: {e}") from None
    return {"ok": True, "note": edit.commit()}


POST_ROUTES = {
    "/api/save_records":         _save_records,
    "/api/write_file":           _write_file,
    "/api/write_config":         _write_config,
    "/api/create_room":          _create_record("room"),
    "/api/create_npc":           _create_record("npc"),
    "/api/create_item":          _create_record("item"),
    "/api/create_process":       _create_record("process"),
    "/api/create_quest":         _create_record("quest"),
    "/api/create_dialogue":      _create_dialogue,
    "/api/create_crafting":      _create_crafting,
    "/api/create_zone":          _create_zone,
    "/api/create_world":         _create_world,
    "/api/clone_object":         _clone_object,
    "/api/copy_to_world":        _copy_to_world,
    "/api/delete_object":        _delete_object,
    "/api/delete_zone":          _delete_zone,
    "/api/rename_id":            _rename_id,
    "/api/save_staged_triggers": _save_staged_triggers,
    "/api/zone_comment":         _zone_comment,
    "/api/world_md":             _write_world_md,
}


# ── HTTP Handler ──────────────────────────────────────────────────────────────

class WCTHandler(BaseHTTPRequestHandler):

    def log_message(self, fmt, *args):
        # Suppress default request logging; print only errors
        if args and str(args[1]) not in ("200", "304"):
            print(f"[wct] {fmt % args}", file=sys.stderr)

    def _send_json(self, data: dict, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _send_html(self, html: str) -> None:
        body = html.encode()
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", len(body))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        raw = self.rfile.read(length) if length else b""
        return json.loads(raw) if raw else {}

    def _refuse_outsiders(self) -> bool:
        """Refuse requests that did not come from the WCT's own page.

        Any website open in the same browser can send requests to localhost. The Host
        check stops a site that points its own name at this computer; the Origin check
        stops the rest.
        """
        host = self.headers.get("Host", "")
        name = urlparse(f"//{host}").hostname
        origin = self.headers.get("Origin")
        if name in ("localhost", "127.0.0.1", "::1") and origin in (None, f"http://{host}"):
            return False
        self._send_json({"ok": False, "error": "Refused: open the WCT at its own address"}, 403)
        return True

    # ── GET ───────────────────────────────────────────────────────────────────

    def do_GET(self):
        if self._refuse_outsiders():
            return
        parsed = urlparse(self.path)
        path   = parsed.path.rstrip("/") or "/"

        if path == "/" or path == "/index.html":
            html_path = TOOLS_DIR / "wct.html"
            if html_path.exists():
                self._send_html(html_path.read_text(encoding="utf-8"))
            else:
                self._send_json({"error": "wct.html not found"}, 404)

        elif path.startswith("/css/"):
            fname    = Path(path[5:]).name
            css_path = TOOLS_DIR / fname
            if css_path.suffix == ".css" and css_path.exists():
                body = css_path.read_bytes()
                self.send_response(200)
                self.send_header("Content-Type", "text/css; charset=utf-8")
                self.send_header("Content-Length", len(body))
                self.end_headers()
                self.wfile.write(body)
            else:
                self._send_json({"error": "not found"}, 404)

        elif path == "/game/worlds":
            from engine.world_config import list_worlds, peek_world_name
            worlds = [
                {"id": w.name, "name": peek_world_name(w)}
                for w in list_worlds(DATA_DIR)
            ]
            self._send_json({"worlds": worlds})

        elif path == "/api/world":
            qs = parse_qs(parsed.query)
            world_id = (qs.get("world_id") or [""])[0].strip()
            if not world_id:
                self._send_json({"error": "world_id query param required"}, 400)
                return
            self._send_json(_load_world(world_id))

        elif path == "/api/world_md":
            qs       = parse_qs(parsed.query)
            world_id = (qs.get("world_id") or [""])[0].strip()
            if not world_id:
                self._send_json({"error": "world_id required"}, 400)
                return
            try:
                md_path = _world_dir(world_id) / "world.md"
            except WctError as e:
                self._send_json({"error": str(e)}, 404)
                return
            content = md_path.read_text(encoding="utf-8") if md_path.exists() else ""
            self._send_json({"content": content})

        elif path == "/api/world_config":
            qs = parse_qs(parsed.query)
            world_id = (qs.get("world_id") or [""])[0].strip()
            if not world_id:
                self._send_json({"error": "world_id query param required"}, 400)
                return
            try:
                world_path = _world_dir(world_id)
            except WctError as e:
                self._send_json({"error": str(e)}, 404)
                return
            if not ((world_path / "config.toml").exists() or (world_path / "config.py").exists()):
                self._send_json({"error": f"World '{world_id}' not found"}, 404)
                return
            wc.init(world_path)
            styles_list = [
                {"id": sid, "name": s.get("name", sid)}
                for sid, s in sorted(world_content.current.styles.items())
            ]
            self._send_json({
                "world_name":      wc.WORLD_NAME,
                "skills":          wc.SKILLS,
                "new_char_hp":     wc.NEW_CHAR_HP,
                "vision_threshold": wc.VISION_THRESHOLD,
                "currency_name":   wc.CURRENCY_NAME,
                "currency_abbrev": wc.CURRENCY_ABBREV,
                "use_currency":    wc.USE_CURRENCY,
                "defeat":          wc.DEFEAT,
                "default_style":   wc.DEFAULT_STYLE,
                "equipment_slots": list(wc.EQUIPMENT_SLOTS),
                "player_attrs":    wc.PLAYER_ATTRS,
                "status_effects":  wc.STATUS_EFFECTS,
                "styles":          styles_list,
            })

        elif path == "/manual":
            md_path = TOOLS_DIR / "WORLD_MANUAL.md"
            try:
                md_text = md_path.read_text(encoding="utf-8")
                html    = _render_manual_html(md_text, "Delve World Manual")
                body    = html.encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", len(body))
                self.end_headers()
                self.wfile.write(body)
            except Exception as e:
                self._send_json({"error": f"Could not render manual: {e}"}, 500)

        elif path == "/api/list_zones":
            qs = parse_qs(parsed.query)
            world_id = (qs.get("world_id") or [""])[0].strip()
            if not world_id:
                self._send_json({"error": "world_id required"}, 400)
                return
            try:
                world_path = _world_dir(world_id)
            except WctError as e:
                self._send_json({"error": str(e)}, 404)
                return
            skip = {"zone_state", "players", "__pycache__", "scripts"}
            if (qs.get("type") or [""])[0] != "dialogue":
                skip.add("shared")
            zones = []
            for z in sorted(world_path.iterdir()):
                if not z.is_dir() or z.name in skip:
                    continue
                zone_toml = z / "zone.toml"
                name = z.name
                if zone_toml.exists():
                    try:
                        zdata = toml_load(zone_toml, [])
                        name = zdata.get("name", z.name)
                    except Exception:
                        pass
                zones.append({"id": z.name, "name": name})
            self._send_json({"zones": zones})

        elif path == "/api/zone_contents":
            qs = parse_qs(parsed.query)
            try:
                contents = _zone_contents((qs.get("world_id") or [""])[0], (qs.get("zone_id") or [""])[0])
                self._send_json({"ok": True, "contents": contents})
            except WctError as e:
                self._send_json({"ok": False, "error": str(e)})

        elif path == "/api/validate":
            # Run the validator and return its output
            import subprocess
            result = subprocess.run(
                [sys.executable, str(ROOT / "tools" / "validate.py")],
                cwd=str(ROOT),
                capture_output=True, text=True, timeout=30
            )
            self._send_json({
                "stdout": result.stdout,
                "stderr": result.stderr,
                "ok":     result.returncode == 0,
            })

        elif path == "/api/validate_issues":
            # Return structured issue dicts for the WCT error panel.
            # Uses the same engine/validate_world logic as validate.py.
            from engine.validate_world import validate_world as _vw
            qs = parse_qs(parsed.query)
            world_id = qs.get("world_id", [""])[0]
            if not world_id:
                self._send_json({"ok": False, "error": "world_id required", "issues": []})
                return
            try:
                world_path_v = _world_dir(world_id)
                issues = _vw(world_path_v)
                self._send_json({"ok": True, "issues": issues})
            except Exception as exc:
                self._send_json({"ok": False, "error": str(exc), "issues": []})

        else:
            self._send_json({"error": f"Not found: {path}"}, 404)

    # ── POST ──────────────────────────────────────────────────────────────────

    def do_POST(self):
        if self._refuse_outsiders():
            return
        if self.headers.get_content_type() != "application/json":
            self._send_json({"ok": False, "error": "Expected application/json"}, 415)
            return
        path = urlparse(self.path).path.rstrip("/")
        body = self._read_json_body()

        if path == "/shutdown":
            self._send_json({"ok": True})
            threading.Thread(target=self.server.shutdown, daemon=True).start()
            return
        action = POST_ROUTES.get(path)
        if action is None:
            self._send_json({"ok": False, "error": f"Unknown endpoint: {path}"}, 404)
            return
        try:
            with _WRITE_LOCK:
                reply = action(body)
        except WctError as e:
            reply = {"ok": False, "error": str(e)}
        except Exception as e:
            print(f"[wct] {path}: {type(e).__name__}: {e}", file=sys.stderr)
            reply = {"ok": False, "error": f"{type(e).__name__}: {e}"}
        self._send_json(reply)


# ── Main ──────────────────────────────────────────────────────────────────────

def main():
    parser = argparse.ArgumentParser(description="Delve World Creation Tool server")
    parser.add_argument("--port", type=int, default=7373)
    parser.add_argument("--browser", action="store_true", help="Open the WCT in your browser automatically")
    args = parser.parse_args()

    server = ThreadingHTTPServer(("localhost", args.port), WCTHandler)
    url    = f"http://localhost:{args.port}"
    print(f"Delve WCT  →  {url}")
    print("Press Ctrl+C to stop.\n")
    if args.browser:
        webbrowser.open(url)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nServer stopped.")


if __name__ == "__main__":
    main()




