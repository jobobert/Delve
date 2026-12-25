# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

---

## Common commands

```bash
python launch_cli.py                      # play the game (CLI)
python launch_cli.py --admin              # CLI with admin commands
python launch_wct.py                      # World Creation Tool → http://localhost:7373 (new window + browser)
python launch_web.py                      # game web frontend → http://localhost:7374 (new window + browser)
python tools/validate.py                  # data integrity check — run after every data change
python tools/validate.py --world first_world  # validate one world only
python -m unittest discover tests         # engine tests — run after every engine change
python tools/clean.py --all              # wipe players, zone state, caches
python tools/clean.py --world awoke --all  # same, but only one world's characters
python tools/run_script.py <file> --player <name>  # run a standalone script file
python tools/offline_bot.py --world first_world --turns 500
python tools/critical_path.py --world first_world          # static quest/lock dependency analysis
python tools/critical_path.py --world awoke --out report.txt   # save analysis to file
python tools/world2html.py --world first_world             # export full world to HTML for review
```

No build step. World data is checked by `validate.py` (exit 0 = pass, 1 = errors); the engine by
`python -m unittest discover tests` (a few seconds, throwaway world, touches no saves). Run the
tests after every engine or frontend change, and add a scene to `tests/test_engine.py` for each
bug fixed or feature added.

---

## Architecture

### Two hard rules
1. **Everything is TOML data.** Content (rooms, NPCs, items, quests, dialogue, scripts, fighting styles) lives in `data/`. No engine changes needed to add or modify content.
2. **Engine never calls `print()` or reads `stdin`.** All output is `bus.emit(Event.OUTPUT, Msg(tag, text))`. Frontends subscribe to `Event.OUTPUT`.

### Critical: custom TOML parser
`engine/toml_io.py` is a non-standard TOML parser that supports multi-line inline tables and triple-quoted strings. **Always use `from engine.toml_io import load`** — standard `tomllib` will reject many data files.

### Startup sequence (must follow this order)
```python
import engine.world_config as wc
wc.init(world_path)          # MUST be first — sets WORLD_NAME, SKILLS, CURRENCY_NAME, etc.
world = World(world_path)    # zone-streaming manager
player = Player.load(name)   # or Player.create_new(name); raises saves.SaveError if damaged
world.attach_player(player)  # brings back the player's copy of the world; SaveError if from another world
processor = CommandProcessor(world, player, bus)
```

### Key modules and their roles
| Module | Role |
|--------|------|
| `engine/commands/` | One module per topic (`looking.py`, `moving.py`, `items.py`, `trading.py`, …); see the list in `__init__.py`. `CommandProcessor.process(raw)` in `processor.py` is the main entry point. It holds `GameContext` and wires all subsystems. |
| `engine/world_config.py` | Loads `config.toml`; exposes `WORLD_NAME`, `SKILLS`, `CURRENCY_NAME`, `DEFAULT_STYLE`, `VISION_THRESHOLD`, `EQUIPMENT_SLOTS`, `PLAYER_ATTRS`, `STATUS_EFFECTS`. |
| `engine/world.py` | Zone-streaming: loads zones on demand, evicts non-adjacent ones. `prepare_room(room_id, player)` is the main entry point. Change rooms from scripts/commands through its methods (`move_npc`, `spawn_npc_in_room`, `set_exit_locked`, `set_room_light`) so the change is saved. |
| `engine/script.py` | `ScriptRunner(ctx).run(ops)` runs a script. `fail` and `require_tag` stop all of it. Combat-only ops need `GameContext.combat_ctx`. Also `eval_exit_condition`. |
| `engine/ops/` | The 75 script ops, one function each, by topic. An op's parameters are the attributes it understands; `tools/validate.py` checks TOML against them. |
| `engine/content.py` | The only code that knows how a world folder is laid out and reads it. `content.current` is the world being played: `.items`, `.npcs`, `.quests`, `.styles`, `.dialogue(npc_id)`, … Mistakes in files go to `.problems`, which the player is shown. |
| `engine/combat.py` | `CombatSession(player, npc, bus, room, ctx)`. Call `player_attack()` once per round. `_run_passives()` executes TOML-driven passive abilities. |
| `engine/player.py` | `Player` dataclass; `player.inventory` contains ALL items including equipped ones (filter by `id(item)` to separate). `effective_light(player, room)` and `is_blind(player, room)` are module-level helpers. |
| `engine/saves.py` | The only code that touches save files. `saves.store` can be swapped. Save with `processor.save_game()`, never `player.save()` alone. |
| `engine/harm.py` / `engine/defeat.py` | One damage formula, one defeat. Hurt the player with `player.hurt(n)` only; `_resolve_defeat()` does the rest. |
| `engine/dialogue.py` | `run_inline(npc, player, quests, ctx, bus, input_fn)`. Evaluates conditions, runs scripts on response. |
| `engine/toml_io.py` | Custom TOML parser. Beyond the standard: inline tables over several lines; triple-quoted texts become one line. `load(path)` raises `ValueError` naming the line of a mistake; `load(path, problems)` adds it to the list and returns the rest. **Always use this, never `tomllib`.** |
| `wct/wct_server.py` | Lightweight HTTP server (port 7373) for the WCT browser tool. WCT-only routes; no game routes. |
| `wct/wct.html` + `wct/wct_common.css` | Single-page WCT app; all world editing in the browser. |
| `frontend/web_server.py` | Standalone HTTP server (port 7374) for the game web frontend; hosts `GameSession` + SSE stream. |
| `frontend/game.html` + `frontend/game.css` | Game web frontend; API paths are root-relative (`/login`, `/stream`, etc.). |

### Data layout
```
data/
  players/<name>/
    player.toml          # character save (cross-world; has world_id field)
    zone_state/          # per-player live zone snapshots (gitignored)
  <world_id>/
    config.toml          # world_name, skills, currency, [[player_attrs]], [[status_effect]]
    <zone_id>/
      rooms.toml / items.toml / npcs.toml
      dialogues/<npc_id>.toml
      quests/<quest_id>.toml
      crafting/<npc_id>.toml
      styles/styles.toml
```
Worlds and zones are discovered by folder scan — no registry to update.

### Status effects
`wc.STATUS_EFFECTS` dicts use `"label"` (not `"name"`) for the display name. Use `wc.get_status_effect(id)` to look up by id.

### Adding a new command
Write a method in the module of `engine/commands/` it fits, under `@command("verb", "alias")`. Commands that only show something (`look`, `map`, `stats`) take `takes_time=False`, so poison, hazards and processes don't move on. Add the verb to `help` in `system.py` and to `BUILTIN_VERBS` in `wct/wct.html` (a test compares them).

### Adding a new script op
Write a function under `@op("my_op")` in the module of `engine/ops/` it fits; every parameter needs a default. A condition returns True or False and the runner picks `then` or `else`. Then add it to `OP_SCHEMA` in `wct/wct.html` (a test compares them) and to `wct/WORLD_MANUAL.md`.

### WCT (World Creation Tool)
- Server: `wct/wct_server.py` on port 7373; serves `wct.html`; WCT API only (no game routes)
- Launch with `python launch_wct.py` (starts server in new window + opens browser)
- `wct/toml_edit.py`: edits TOML text in place (comments and layout survive). All writes go through `Edit` in `wct_server.py`, which re-reads the result with the engine's parser and backs up the old file to `wct/backups/` (gitignored)
- `wct/refs.py`: the one list of which fields hold which IDs; drives the references panel, rename and delete warnings. **Add any new ID-holding field or script op argument here**
- In `wct.html`, unsaved edits live only in `SELECTED.data`, `_panels` and `_reverseExits`; never write them into `WORLD_DATA`
- Zone collapse state, tag comments persisted in `localStorage` keyed by world ID
- `FLAG_MAP`: global `{flag_name: [usages]}` built by `buildXRef()` after world load
- `ALL_TAGS` / `rebuildTagPalette()`: collects unique tags from all NPCs/items for the tag palette

### Web frontend
- Server: `frontend/web_server.py` on port 7374; serves `game.html` + `game.css` + live play API
- Launch with `python launch_web.py` (starts server in new window + opens browser)
- `GameSession` runs the engine in a background thread; output flows via SSE at `/stream`
- API routes: `/login`, `/command`, `/quit`, `/stream`, `/status`, `/worlds`, `/players`, `/char_snapshot`

### Windows encoding
Box-drawing chars (U+2500+), ✓/✗, ⚠ crash on cp1252 consoles. Use ASCII equivalents in runtime-printed strings. Em-dash (U+2014) is safe.

### toml file updates
- Always reference wct/WORLD_MANUAL.md when updating toml files to ensure compliance syntax is utilized.

### Quest step wiring — CRITICAL RULE
`advance_quest step N` fires when the player **completes step N-1's objective** — it then shows step N's objective text. The trigger event and the new objective must be different actions.

**The anti-pattern to avoid:**
```
# WRONG — getting the pry bar IS "find something to open the bunk"
step 2 objective = "Find something to open the bunk"
pry_bar on_get → advance_quest step 2   ← player already has it when they read this
```
**Correct pattern:**
```
# RIGHT — getting the pry bar COMPLETES step 2 and shows step 3
step 2 objective = "Find something to open the bunk"
pry_bar on_get → advance_quest step 3   ← now shows "Use it to open the bunk"
```
**Corollary:** If the trigger that *starts* the quest also completes step 1's objective (e.g. entering a room hears the tapping = investigating it), then do not write step 1 as "investigate the tapping" — that's already done. Start at what the player must do *next*.

Full worked example in wct/WORLD_MANUAL.md §9.4.

### After adding/updating/removing features
- Update validate.py - if the change alters how TOML files are written and/or interact with the engine
- Update the World Creation Tool (WCT) - if the change alters how TOML files are written, including scripting changes, new features, etc. 
- Update applicable README files - for the section of the code that was altered
- Update wct/WORLD_MANUAL.md - if the change alters how TOML files are written, including scripting changes, new features, etc.
- Update FRONTEND_MANUAL.md - if change alters how frontends need to be coded to interact with the engine