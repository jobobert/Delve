#!/usr/bin/env python3
"""
tools/clean.py — Reset Delve to a clean state.

Usage:
  python tools/clean.py              # interactive (asks before deleting players)
  python tools/clean.py --all        # delete everything including players and AI output, no prompt
  python tools/clean.py --cache      # __pycache__ only
  python tools/clean.py --state      # zone state only
  python tools/clean.py --players    # player saves only
  python tools/clean.py --ai         # AI session output only (tools/ai_sessions/)
  python tools/clean.py --help       # this message

One world only (add --world to any of the above):
  python tools/clean.py --world awoke            # zone state; asks before deleting players
  python tools/clean.py --world awoke --all      # players, zone state and AI output, no prompt
  python tools/clean.py --world awoke --state    # zone state only
  python tools/clean.py --world awoke --players  # player saves only

What gets cleaned
-----------------
  __pycache__     Compiled .pyc bytecode in engine/, frontend/, tools/, root
  zone_state      data/players/<name>/zone_state/*.json  (live NPC HP / item state)
  players         data/players/<name>/   (entire player folder) -- requires --all or
                  --players flag, OR confirmation prompt in interactive mode
  ai              tools/ai_sessions/*.html and *.jsonl  (offline_bot.py output)
                  Also triggered by --all. Player saves created by the bot are
                  ordinary player folders -- remove them with --players.

With --world, only characters whose save belongs to that world are touched (the
world_id in player.toml). A save that names no world, or can't be read, is listed
and left alone. World data itself is never touched. __pycache__ and the bot's
stats.jsonl are shared by all worlds: --world --all leaves both alone.
"""

import argparse
import re
import sys
import shutil
from pathlib import Path

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))
sys.dont_write_bytecode = True   # don't recreate the caches we are here to delete


# ── Worlds ────────────────────────────────────────────────────────────────────

def _player_folders() -> list[Path]:
    players_dir = ROOT / "data" / "players"
    if not players_dir.exists():
        return []
    return sorted(p for p in players_dir.iterdir() if p.is_dir())

def _player_world(folder: Path) -> str:
    """Return the world id a player folder belongs to, or "" if it can't be told."""
    from engine.toml_io import load
    try:
        world = str(load(folder / "player.toml").get("world_id", "") or "")
    except Exception:   # missing or damaged save: never guess, the caller leaves it alone
        return ""
    # The parser is lenient, so a damaged line can come back as text no folder could be named
    return "" if set(world) & set('"=/\\') else world

def _world_ids() -> list[str]:
    """Every world folder, plus any world that only survives in a player's save."""
    from engine.world_config import list_worlds
    ids = {p.name for p in list_worlds(ROOT / "data")}
    ids.update(_player_world(p) for p in _player_folders())
    return sorted(ids - {""})

def _folders_for(world: str | None) -> list[Path]:
    """Player folders for one world, or all of them when world is None."""
    folders = _player_folders()
    if world is None:
        return folders
    return [p for p in folders if _player_world(p) == world]


# ── Target definitions ────────────────────────────────────────────────────────

def _cache_dirs() -> list[Path]:
    return list(ROOT.rglob("__pycache__"))

def _zone_state_files(world: str | None = None) -> list[Path]:
    """Return zone state JSON files across the player folders (one world, or all)."""
    return [f for folder in _folders_for(world)
            for f in sorted(folder.glob("zone_state/*.json"))]

def _player_files(world: str | None = None) -> list[Path]:
    """Return the player.toml path for every player folder (one world, or all)."""
    return [p / "player.toml" for p in _folders_for(world)
            if (p / "player.toml").exists()]

def _ai_session_files(world: str | None = None) -> list[Path]:
    """Return HTML and JSONL files produced by offline_bot.py.

    For one world, only its ai_<world>_<timestamp>.html pages: the JSONL files are shared.
    """
    sessions_dir = ROOT / "tools" / "ai_sessions"
    if not sessions_dir.exists():
        return []
    files = sorted(
        f for f in sessions_dir.iterdir()
        if f.is_file() and f.suffix in {".html", ".jsonl"}
    )
    if world is None:
        return files
    page = re.compile(rf"ai_{re.escape(world)}_\d[\d_-]*\.html")
    return [f for f in files if page.fullmatch(f.name)]


# ── Clean actions ─────────────────────────────────────────────────────────────

def clean_cache(verbose: bool = True) -> int:
    dirs = _cache_dirs()
    for d in dirs:
        shutil.rmtree(d, ignore_errors=True)
        if verbose:
            print(f"  removed  {d.relative_to(ROOT)}")
    return len(dirs)

def clean_zone_state(world: str | None = None, verbose: bool = True) -> int:
    files = _zone_state_files(world)
    for f in files:
        f.unlink()
        if verbose:
            print(f"  removed  {f.relative_to(ROOT)}")
    return len(files)

def clean_players(world: str | None = None, verbose: bool = True) -> int:
    """Remove player folders (player.toml + zone_state/) for one world, or all."""
    folders = _folders_for(world)
    for folder in folders:
        shutil.rmtree(folder, ignore_errors=True)
        if verbose:
            print(f"  removed  {folder.relative_to(ROOT)}/")
    return len(folders)

def clean_ai(world: str | None = None, verbose: bool = True) -> int:
    """Remove offline_bot.py session output files from tools/ai_sessions/."""
    files = _ai_session_files(world)
    for f in files:
        f.unlink()
        if verbose:
            print(f"  removed  {f.relative_to(ROOT)}")
    return len(files)


# ── Summary helpers ───────────────────────────────────────────────────────────

def _summarise(world: str | None = None) -> None:
    state   = _zone_state_files(world)
    players = _player_files(world)
    ai      = _ai_session_files(world)
    if world is None:
        print(f"  __pycache__ dirs : {len(_cache_dirs())}")
    else:
        print(f"  world            : {world}")
    print(f"  zone state files : {len(state)}")
    player_names = ", ".join(f.parent.name for f in players) if players else ""
    print(f"  player saves     : {len(players)}"
          + (f"  ({player_names})" if player_names else ""))
    print(f"  AI session files : {len(ai)}"
          + (f"  (tools/ai_sessions/)" if ai else ""))
    if world is not None:
        unknown = [p.name for p in _player_folders() if not _player_world(p)]
        if unknown:
            print(f"  left alone       : {', '.join(unknown)}  (save names no world)")


# ── Main ──────────────────────────────────────────────────────────────────────

def _parse_args() -> argparse.Namespace:
    # Unknown or misspelled options must stop the script: ignoring a mistyped
    # --world would clean every world instead of one.
    ap = argparse.ArgumentParser(add_help=False, allow_abbrev=False)
    ap.add_argument("--help", "-h", action="store_true")
    ap.add_argument("--world")
    for name in ("all", "cache", "state", "players", "ai"):
        ap.add_argument(f"--{name}", action="store_true")
    return ap.parse_args()


def main() -> None:
    args = _parse_args()

    if args.help:
        print(__doc__)
        return

    world = args.world
    if world is not None and world not in _world_ids():
        print(f"World '{world}' not found.  Available: {', '.join(_world_ids())}",
              file=sys.stderr)
        sys.exit(1)

    # Determine what to clean from flags
    nothing_chosen = not (args.all or args.cache or args.state or args.players or args.ai)
    do_cache   = args.cache   or (world is None and (args.all or nothing_chosen))
    do_state   = args.state   or args.all or nothing_chosen
    do_players = args.players or args.all
    do_ai      = args.ai      or args.all

    print("Delve Clean Tool")
    print("=" * 40)
    _summarise(world)
    print()

    # Ask about players if they were not explicitly chosen
    if nothing_chosen or (do_cache and not do_players):
        player_files = _player_files(world)
        if player_files:
            names = ", ".join(f.parent.name for f in player_files)
            answer = input(f"Also delete player saves ({names})? [y/N] ").strip().lower()
            if answer == "y":
                do_players = True

    total = 0
    if do_cache:
        print("Clearing __pycache__...")
        n = clean_cache()
        print(f"  -> {n} director{'y' if n == 1 else 'ies'} removed")
        total += n

    if do_state:
        print("Clearing zone state...")
        n = clean_zone_state(world)
        print(f"  -> {n} file{'s' if n != 1 else ''} removed")
        total += n

    if do_players:
        print("Clearing player saves...")
        n = clean_players(world)
        print(f"  -> {n} save{'s' if n != 1 else ''} removed")
        total += n

    if do_ai:
        print("Clearing AI session output...")
        n = clean_ai(world)
        print(f"  -> {n} file{'s' if n != 1 else ''} removed")
        total += n

    print()
    if total:
        print(f"Done. {total} item{'s' if total != 1 else ''} removed.")
    else:
        print("Already clean — nothing to remove.")


if __name__ == "__main__":
    main()




