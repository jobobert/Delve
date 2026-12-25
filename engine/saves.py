"""
saves.py — Where characters and their worlds are stored.

This is the only module that touches save files. Everything else hands over plain
dicts and gets plain dicts back, so the storage can be replaced without changing the
rest of the engine:

    import engine.saves as saves
    saves.use(MyStore())        # anything with FileStore's public methods

What is stored for each character
─────────────────────────────────
  character   the Player as one dict (player.toml)
  state       named dicts describing the world as this character left it:
                <zone_id>    creatures, items, locks and light in that zone
                _processes   world process timers
                _kept_gear   belongings left where the character fell

Nothing is written between saves. CommandProcessor.save_game() writes everything
together, so the character and the world always match.
"""

from __future__ import annotations

import copy
import json
import os
import shutil
import time
from pathlib import Path

import engine.log as log
from engine.toml_io import dump as toml_dump, load as toml_load

PLAYERS_DIR = Path(__file__).parent.parent / "data" / "players"

_BAD_NAME_CHARS = set('/\\:*?"<>|')
_RESERVED_NAMES = ({"con", "prn", "aux", "nul"}
                   | {f"{dev}{n}" for dev in ("com", "lpt") for n in range(1, 10)})
MAX_NAME_LENGTH = 40


class SaveError(Exception):
    """A save can't be read or used. The message is written for the player."""


def name_problem(name: str) -> str:
    """Why this can't be a character name, or "" if it can.

    A name becomes a folder name, so it must not be able to point anywhere else.
    """
    if not name.strip():
        return "Enter a character name."
    if len(name) > MAX_NAME_LENGTH:
        return f"That name is too long (at most {MAX_NAME_LENGTH} characters)."
    if any(c in _BAD_NAME_CHARS or ord(c) < 32 for c in name):
        return 'A name can\'t contain / \\ : * ? " < > or |.'
    if name[0] in ". " or name[-1] in ". ":
        return "A name can't start or end with a dot or a space."
    if name.lower().split(".")[0] in _RESERVED_NAMES:
        return f"'{name}' is reserved by Windows. Choose another name."
    return ""


# ── Slim records ──────────────────────────────────────────────────────────────

def slim(obj: dict, templates: dict, skip: tuple = ()) -> dict:
    """Return {id, ...fields that differ from the world's template}.

    An object with no template (a commissioned item) is returned whole, so nothing
    is lost.
    """
    tmpl = templates.get(obj.get("id", ""))
    if not tmpl:
        if set(obj) == {"id", "name"} and obj["name"] == obj["id"]:
            return {"id": obj["id"]}      # the placeholder name from expand()
        return {k: v for k, v in obj.items() if k not in skip}
    out = {"id": obj["id"]}
    for k, v in obj.items():
        if k != "id" and k not in skip and tmpl.get(k) != v:
            out[k] = v
    return out


def expand(record: dict, templates: dict) -> dict:
    """Turn a slim record back into a full object, using the world's template."""
    out = copy.deepcopy(templates.get(record.get("id", ""), {}))
    out.update(copy.deepcopy(record))
    # The template was deleted from the world: keep the object, but give it a name.
    out.setdefault("name", out.get("id", "something"))
    return out


# ── File storage ──────────────────────────────────────────────────────────────

def _write_whole(path: Path, write) -> None:
    """Write beside the target, then swap it in, so a crash never leaves half a file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    write(tmp)
    for attempt in range(5):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:       # Windows: a virus scanner may hold the file briefly
            if attempt == 4:
                raise
            time.sleep(0.05)


class FileStore:
    """Saves as files: <root>/<name>/player.toml and <root>/<name>/zone_state/*.json"""

    def __init__(self, root: Path = PLAYERS_DIR):
        self._root = Path(root)
        self._problems: list[str] = []

    # ── Paths ─────────────────────────────────────────────────────────────────

    def _folder(self, name: str) -> Path:
        problem = name_problem(name)
        if problem:
            raise SaveError(problem)
        return self._root / name.lower()

    def _character_path(self, name: str) -> Path:
        path = self._folder(name) / "player.toml"
        flat = self._root / f"{name.lower()}.toml"
        if not path.exists() and flat.exists():      # older layout: one flat file
            path.parent.mkdir(parents=True, exist_ok=True)
            flat.rename(path)
        return path

    def _state_path(self, name: str, key: str) -> Path:
        return self._folder(name) / "zone_state" / f"{key}.json"

    def _slot_folder(self, name: str, slot: str) -> Path:
        if name_problem(slot):
            raise SaveError("A slot name can't contain dots at the ends, slashes or symbols.")
        return self._folder(name) / "saves" / slot

    # ── Characters ────────────────────────────────────────────────────────────

    def names(self) -> list[str]:
        """Every saved character, as folder names."""
        if not self._root.is_dir():
            return []
        return sorted(p.name for p in self._root.iterdir() if (p / "player.toml").exists())

    def exists(self, name: str) -> bool:
        return not name_problem(name) and self._character_path(name).exists()

    def read_character(self, name: str) -> dict | None:
        """The saved character, or None if there isn't one."""
        path = self._character_path(name)
        if not path.exists():
            return None
        try:
            data = toml_load(path)
        except Exception as e:
            data = {}
            log.warn("saves", f"unreadable character file: {e}", path=str(path))
        if not data.get("name"):
            raise SaveError(f"The save file for '{name}' is damaged and can't be read: {path}")
        return data

    def write_character(self, name: str, data: dict) -> None:
        _write_whole(self._character_path(name), lambda tmp: toml_dump(tmp, data))

    # ── World state ───────────────────────────────────────────────────────────

    def read_state(self, name: str, key: str) -> dict:
        """A saved state dict, or {} if there is none.

        A damaged file is set aside and reported through take_problems(), and that
        part of the world starts fresh, instead of the game refusing to run.
        """
        path = self._state_path(name, key)
        if not path.exists():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if not isinstance(data, dict):
                raise ValueError("not a table")
            return data
        except (ValueError, OSError) as e:
            aside = path.with_name(f"{key}.damaged.json")
            log.warn("saves", f"damaged state file: {e}", path=str(path))
            try:
                os.replace(path, aside)
            except OSError:
                pass
            self._problems.append(
                f"Part of your save ({key}) was damaged and has been reset. "
                f"The old file was kept as {aside.name}.")
            return {}

    def write_state(self, name: str, key: str, data: dict) -> None:
        """Store a state dict. An empty one removes it."""
        path = self._state_path(name, key)
        if data:
            text = json.dumps(data, indent=2)
            _write_whole(path, lambda tmp: tmp.write_text(text, encoding="utf-8"))
        else:
            path.unlink(missing_ok=True)

    def take_problems(self) -> list[str]:
        """Messages for the player about damaged saves, cleared once read."""
        out, self._problems = self._problems, []
        return out

    # ── Slots (copies of a whole save) ────────────────────────────────────────

    def slots(self, name: str) -> list[str]:
        root = self._folder(name) / "saves"
        return sorted(d.name for d in root.iterdir() if d.is_dir()) if root.is_dir() else []

    def copy_to_slot(self, name: str, slot: str) -> None:
        folder, dest = self._folder(name), self._slot_folder(name, slot)
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True)
        shutil.copy2(folder / "player.toml", dest / "player.toml")
        if (folder / "zone_state").is_dir():
            shutil.copytree(folder / "zone_state", dest / "zone_state")

    def copy_from_slot(self, name: str, slot: str) -> bool:
        """Replace the live save with a slot. False if there is no such slot."""
        folder, source = self._folder(name), self._slot_folder(name, slot)
        if not (source / "player.toml").exists():
            return False
        shutil.copy2(source / "player.toml", folder / "player.toml")
        shutil.rmtree(folder / "zone_state", ignore_errors=True)
        if (source / "zone_state").is_dir():
            shutil.copytree(source / "zone_state", folder / "zone_state")
        return True


# ── The store in use ──────────────────────────────────────────────────────────

store = FileStore()


def use(new_store) -> None:
    """Swap the storage. Call before loading a character."""
    global store
    store = new_store
