# Delve — Developer Tools

All scripts run from the **project root** unless noted otherwise.
None require external packages except where marked.

---

## Quick reference

| Script | What it does | External dep |
|--------|-------------|-------------|
| `validate.py` | Check all world TOML for errors | — |
| `clean.py` | Delete caches, zone state, player saves | — |
| `map.py` | ASCII map in terminal (WCT has richer HTML map) | — |
| `dialogue_graph.py` | Graphviz DOT graph of an NPC's dialogue tree (also built into WCT) | graphviz CLI (for `--render`) |
| `quest_graph.py` | Graphviz DOT graph of a quest's step flow (also built into WCT) | graphviz CLI |
| `ai_player.py` | Autonomous AI playtester via Anthropic API | `ANTHROPIC_API_KEY` |
| `offline_bot.py` | Deterministic offline playtester (no API key needed) | — |
| `critical_path.py` | Static dependency analyser — traces the critical path and flags blocking issues | — |
| `world2html.py` | Export a full world to a self-contained HTML review document | graphviz CLI (optional, for dialogue graphs) |
| `run_script.py` | Run a world script file against a named player from the CLI | — |
| `md2html.py` | Convert a Markdown file to a self-contained HTML page | — |

---

## validate.py

Scans every zone folder and checks:

- All room exit targets are known room IDs
- All room item and spawn references are known IDs
- All NPC and item records have required fields
- Duplicate IDs across zones (warns — first definition wins)
- NPC shop items exist
- Fighting styles referenced by NPCs exist
- Exactly one room is marked `start = true`
- Every `.toml` is valid TOML
- Dialogue trees: all nodes reachable from root, all `next=` references valid
  (covers `dialogues/` and any shared tree an NPC names with `dialogue_file`)

### Silent-failure checks

The engine is permissive at runtime — `ScriptRunner` ignores ops it does not
recognise and attributes it does not read, and dialogue ignores unknown response
keys. Good for forward compatibility, bad for authoring: a typo costs nothing at
load time and simply never happens in play. So the validator treats **"parses
fine, does nothing"** as an error:

| Check | Catches |
|-------|---------|
| Unknown script op | `temp_stat_boost`, `if_has_item`, `if_light_at_least` — lines that do nothing |
| Room `coord` | Not two whole numbers, or the same place as another room in the zone |
| Missing script file | A `run_script_file` path that is not in the world folder |
| Unknown attribute on a known op | `apply_status status=` (reads `effect`), `adjust_attr attr=` (reads `name`), `prestige delta=` (reads `amount`) |
| `show_if` on a `[[response]]` | Responses are filtered on `condition`; a "gated" response is always visible |
| Item command verb collision | A verb that shadows a built-in can never fire (built-ins always win) |
| Style passive schema | Unreachable `trigger`, `script` instead of `on_activate`, percentage `chance` |
| Commission `materials` shape | Tables instead of item-id strings — the commission can never start |

The lists of ops and verbs are the engine's own (`engine/ops`, `engine/commands`), so a new
op is understood as soon as it is written.

Mistakes in a file are listed with their line number: a bracket or quote that is never
closed, text without quotes, a key given twice in one block (often a missing `[[room]]`
above it). The game skips the same things and says so when it starts.

```
python tools/validate.py
python tools/validate.py --world awoke     # one world only
```

Exit code `0` = passed (warnings are OK).
Exit code `1` = one or more errors found.

---

## clean.py

Resets the project to a clean runtime state.

```
python tools/clean.py              # interactive — prompts before deleting players
python tools/clean.py --cache      # __pycache__ only
python tools/clean.py --state      # each player's zone_state/ only (NPC/item live state)
python tools/clean.py --players    # data/players/ only (character saves)
python tools/clean.py --all        # everything, no prompt

# One world only: add --world to any of these
python tools/clean.py --world awoke            # zone state; asks before deleting players
python tools/clean.py --world awoke --all      # its players, zone state and AI output, no prompt
python tools/clean.py --world awoke --state    # keep the characters, reset the world around them
```

`--world` touches only characters whose save belongs to that world. A save that names no world is
listed and left alone. World data is never touched. `--world <id> --all` skips `__pycache__` and the bot's
shared `stats.jsonl`. An unknown world or option stops the script before anything is deleted.

---

## map.py

Renders the world map as an ASCII diagram in the terminal.

```
python tools/map.py                          # ASCII map, all zones
python tools/map.py --zone ashwood           # ASCII map, one zone
python tools/map.py --full                   # ASCII map with item/NPC counts per room
python tools/map.py --world <name>           # select world by folder name
python tools/map.py --dot                    # export Graphviz .dot file
```

Rooms are labelled with the first letters of their ID, without the prefix the zone's IDs share.
With `--zone` the zone is laid out on its own, as on the game's map.
Auto-placed rooms appear with a `~` marker.  An optional `coord = [x, y]`
field (east = +x, north = +y) in the room TOML can pin a room's position.

> **The WCT map view is the recommended map tool.** It renders an interactive
> SVG map with pan/zoom, room detail panel, NPC/item count badges, exit-direction
> labels, per-zone colour coding, and one-click navigation to the editor.
> Use `map.py` when you need a quick terminal view or a headless `.dot` export.

---

## dialogue_graph.py

Generates a Graphviz DOT file visualising one NPC's complete dialogue tree.
Every node, every response path, every condition and script op is shown.

> **Also available in the WCT.** Open any dialogue in the WCT editor and click
> **Graph** for an interactive in-browser SVG view, or **Export DOT** to download
> the `.dot` file without leaving the browser.

**Requires:** the `dot` command from [Graphviz](https://graphviz.org/) on your PATH
(only needed for `--render`; you can also render the `.dot` file manually).

```
# All NPCs -> output/dialogue/dialogue_<npc_id>.dot
python tools/dialogue_graph.py

# Single NPC, auto-render to SVG
python tools/dialogue_graph.py --npc garrison_ghost --render svg

# All NPCs in one zone
python tools/dialogue_graph.py --zone ashwood

# Select a specific world (default: first world found)
python tools/dialogue_graph.py --world sixfold_realms

# Custom output file
python tools/dialogue_graph.py --npc elder_mira --out elder.dot

# Render manually
dot -Tsvg output/dialogue/dialogue_garrison_ghost.dot -o ghost.svg
dot -Tpdf output/dialogue/dialogue_garrison_ghost.dot -o ghost.pdf
```

### Reading the output

**Node header color** shows what the node *does*:

| Color | Meaning |
|-------|---------|
| Light gray | Pure narrative — no script ops |
| Pale yellow | Sets a flag |
| Pale orange | Gives item / gold / xp |
| Amber | Advances or starts a quest |
| Green | Completes a quest |
| Pink-red | Damage or `fail` op |

**Node border:**

| Border | Meaning |
|--------|---------|
| Solid | Normal reachable node |
| Dashed blue | Node has an entry condition (may be skipped entirely) |
| Gray | Unreachable from `root` (orphaned) |

**Edge color:**

| Color | Meaning |
|-------|---------|
| Black | Unconditional response |
| Blue | Response gated by a condition (condition shown on the label) |
| Gray dashed | `next = ""` — ends the conversation |

Each node label shows: node ID, full dialogue text, and any script ops fired on
entry.  Each edge label shows: the response text, its condition (if any), and
any response-level script ops.

---

## quest_graph.py

Generates a Graphviz DOT file showing a quest's full step chain.  Scans all
dialogue files to find which NPC / dialogue node triggers each step transition
and annotates every edge with the source NPC, required flags, and flags set.

**The primary authoring value is hole detection:** any step with no dialogue
trigger found is highlighted with a dashed red "⚠ no advance_quest trigger
found" edge, telling you that nothing in any dialogue file currently drives
the quest to that step.

> **Also available in the WCT.** Open any quest in the WCT editor and click
> **Graph** for an interactive in-browser SVG view, or **Export DOT** to download
> the `.dot` file without leaving the browser.

**Requires:** `dot` from Graphviz (only for `--render`).

```
# All quests -> output/quest/quest_<id>.dot
python tools/quest_graph.py

# Single quest, auto-render to SVG
python tools/quest_graph.py --quest ashwood_contract --render svg

# Select a specific world (default: first world found)
python tools/quest_graph.py --world sixfold_realms

# Custom output file
python tools/quest_graph.py --quest ashwood_contract --out ashwood.dot

# Render manually
dot -Tsvg output/quest/quest_ashwood_contract.dot -o ashwood.svg
dot -Tpdf output/quest/quest_ashwood_contract.dot -o ashwood.pdf
```

### Reading the output

- **START (green oval)** — labeled with the `giver` NPC from the quest TOML.
- **Step boxes** — show the step index, objective text, hint, and
  `completion_flag` (if set).
- **COMPLETE (green oval)** — lists all rewards (gold, xp, items).
- **Blue edges** — normal transitions, labeled with NPC / node, flags required,
  and flags set.
- **Green edge** — the final `complete_quest` transition.
- **Dashed red edges** — no trigger found for this transition anywhere
  (dialogue, kill_script, on_enter, on_get). The quest step is unimplemented.

Trigger scanning covers **dialogue files**, NPC `kill_script`, room `on_enter`,
and item `on_get` — so warning edges only appear for steps with no trigger anywhere.

---

## ai_player.py

An autonomous AI playtester.  Drives the game through the same
`CommandProcessor` used by a human player, using Claude to decide what to do
next.  Useful for finding dead-ends, untested combat paths, and narrative gaps
at scale.

**Requires:** `ANTHROPIC_API_KEY` environment variable.

```
python tools/ai_player.py play
python tools/ai_player.py play --name Scout --turns 500
python tools/ai_player.py play --goal "complete the ashwood_contract quest"
python tools/ai_player.py play --model claude-opus-4-6 --verbose
python tools/ai_player.py play --out logs/
```

| Flag | Default | Description |
|------|---------|-------------|
| `--name` | `AI_Tester` | Character name |
| `--turns` | `1000` | Max commands before stopping |
| `--goal` | `"explore and fight"` | High-level directive for the AI |
| `--model` | `claude-haiku-4-5-20251001` | Claude model to use |
| `--out` | `tools/ai_sessions/` | Directory for session logs |
| `--verbose` | off | Also print AI reasoning to stdout |

Session logs (JSON) are written to `tools/ai_sessions/` and are git-ignored.

---

## offline_bot.py

A deterministic offline playtester — no AI, no API key. Reads zone TOML data
directly to make decisions (explore rooms, fight enemies, pick up items, talk
to NPCs). Useful for smoke-testing engine changes and data integrity without
any external services.

```
python tools/offline_bot.py
python tools/offline_bot.py --world first_world --turns 500 --name BotName
python tools/offline_bot.py --world first_world --quest ashwood_contract
python tools/offline_bot.py --world first_world --zone ashwood --verbose
```

| Flag | Default | Description |
|------|---------|-------------|
| `--world` | first found | World folder name |
| `--turns` | `200` | Max commands to run |
| `--name` | `Bot` | Character name |
| `--quest` | — | Focus exploration toward completing this quest |
| `--zone` | — | Restrict exploration to a single zone |
| `--verbose` | off | Print command-by-command trace to stdout |

Outputs an HTML session log to `tools/ai_sessions/ai_<world>_<timestamp>.html`
and appends stats to `tools/ai_sessions/stats.jsonl`.

---

## critical_path.py

Statically analyses a world's TOML data and reports whether the critical path
to completion is achievable — assuming the player wins every fight, picks up
every reachable item, and uses every scenery interactable.  No engine is
started; no saves are created.

The analyser detects:

- Locked exits whose key item has no obtainable source (blocking)
- Locked exits whose key is only reachable by crossing the lock itself
  (circular — blocking)
- Quest steps with no `advance_quest` or `complete_quest` trigger anywhere
  in the world data (dialogue, `on_enter`, `on_get`, `on_use`, `kill_script`,
  and the script files they run)
- Flags consumed by conditions that are never produced by any script
- Rooms unreachable from the start room given the item/flag/lock logic

```
python tools/critical_path.py --world first_world
python tools/critical_path.py --world awoke --out report.txt
python tools/critical_path.py --world awoke --quest awoke_weapons --verbose
```

| Flag | Default | Description |
|------|---------|-------------|
| `--world` | first found | World folder name |
| `--quest` | — | Focus Section 1 on a single quest (all other sections still shown) |
| `--out` | — | Write report to a file instead of stdout |
| `--verbose` | off | Print per-iteration simulation details |

### Report sections

**Section 1 — Quest Critical Path**  
For every quest (or the focused quest), lists each step, its trigger source
(`room on_enter`, `item on_get/on_use`, `npc kill_script`, `dialogue node`),
and any flag/item prerequisites for that trigger.  Steps with no trigger found
are marked `[NO TRIGGER]`.

**Section 2 — Lock / Key Chains**  
Every locked exit and its analysis: key item ID, all sources for that item,
and whether the source is reachable without crossing the lock.  Status is
`[OK]`, `[NO KEY]`, or `[CIRCULAR]`.

**Section 3 — Flag Analysis**  
Flags that appear in `if_flag` / `show_if` conditions but are never set by
any script op in the world data.  These are usually either orphaned design
artefacts or expected to be set by engine code (logged as `[WARN]`).

**Section 4 — Unreachable Rooms**  
Rooms the forward simulation never reaches, with the reason (locked exit,
unsatisfied `show_if`, or simply unconnected).

**Section 5 — Issues**  
Summary of all blocking problems and warnings.

### How the simulation works

The tool runs a monotonic fixed-point BFS: flags, items, and reachable rooms
are only ever added, never removed.  Each iteration expands state by:

1. Firing `on_enter` scripts for all reachable rooms
2. Expanding exits whose `show_if` condition is now met and whose lock key is
   now in inventory
3. Collecting floor items and firing their `on_get` scripts
4. Firing `on_use` scripts on scenery items in reachable rooms (optimistic —
   assumes the player will interact with everything)
5. Firing `on_use` scripts on all carried items (optimistic)
6. Killing all hostile NPCs and firing `kill_script`
7. Walking NPC dialogue trees whose conditions are satisfied
8. Firing `give_accepts` when the required item is in inventory

Iteration stops when no new rooms, flags, or items are added.

> **Limitation:** The commission / crafting system (Replicator) is not
> modelled.  Quests that require a commissioned item will show as incomplete
> in simulation even when the data is correctly wired.  Verify those quests
> manually against `la_replicator.toml` (or equivalent).

---

## world2html.py

Exports a full world to a single self-contained HTML file for content review
and flow checking — suitable for printing or reading in a browser.

```
python tools/world2html.py                           # first world found
python tools/world2html.py --world first_world
python tools/world2html.py --world first_world --output review.html
python tools/world2html.py --world first_world --zone ashwood
```

| Flag | Default | Description |
|------|---------|-------------|
| `--world` | first found | World folder name |
| `--zone` | — | Limit output to one zone |
| `--output` | `tools/world_review.html` | Output file path |

**Sections per zone:**

- **Map** — static SVG room layout with exit lines, item/NPC counts, locked-exit markers
- **Rooms** — table of ID, name, description, flags, exits, items, spawns, `on_enter` scripts
- **NPCs** — table of ID, name, stats, style, hostile flag, tags, `kill_script`
- **Items** — table of ID, name, slot, weight, scenery flag, tags, `on_get`/`on_use` scripts
- **Quests** — per-quest steps with objectives, triggers, and inline scripts
- **Dialogues** — graphviz SVG graph per NPC (requires `dot` on PATH); falls back to a
  collapsible HTML tree if graphviz is not installed
- **Styles** — fighting styles defined in the zone

**World-level sections:**

- **Flag Index** — every flag across the world, with each usage tagged as `set`, `clear`,
  `check`, or `show_if`, linked to the entity that uses it

Output is a single `.html` file with all CSS inlined (no external dependencies).
A `@media print` stylesheet expands all collapsible sections for clean printing.

---

## Internal / supporting files

| File | Role |
|------|------|
| `graph_common.py` | Shared library for `dialogue_graph.py` and `quest_graph.py` |
| `md2html.py` | Markdown → self-contained HTML converter |
| `ai_sessions/` | AI playtester logs — not committed |

> **WCT (World Creation Tool)** has moved to `wct/`. Start it with `python launch_wct.py`.
> See `wct/WORLD_MANUAL.md`, Appendix I, for the full feature reference.

---

## Output directories

Both graph tools write to `output/` in the project root, which is git-ignored.

```
output/
  dialogue/   dialogue_<npc_id>.dot  (and .svg / .pdf if rendered)
  quest/      quest_<quest_id>.dot   (and .svg / .pdf if rendered)
```
