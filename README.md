# Delve

A modular, zero-dependency Python 3.10+ MUD engine with TOML-based world data.

---

## Design principles

1. **Everything is data.** Rooms, NPCs, items, quests, dialogue, fighting styles,
   skills, and script logic live in human-readable TOML files. No code changes
   are needed to add or modify content.

2. **Engine and frontend are decoupled.** The engine never calls `print()` or
   reads `stdin`. All output flows through a typed `EventBus` as semantic `Msg`
   objects. The frontend subscribes and renders however it likes.

---

## Quick start

```bash
python launch_cli.py        # CLI frontend
python launch_web.py        # game web frontend (browser)
python launch_wct.py        # World Creation Tool (browser)
```

Requires Python 3.10+. Zero external dependencies.

Type `help` in-game for a full command list.

---

## Directory structure

```
mud/
├── engine/              Core systems — see engine/README.md for full details
├── frontend/            CLI renderer, game web frontend, and configuration
│   ├── cli.py           CLI frontend
│   ├── web_server.py    Game web frontend server (port 7374)
│   ├── game.html        Web frontend HTML
│   └── game.css         Web frontend styles
├── wct/                 World Creation Tool (browser-based world editor)
│   ├── wct_server.py    WCT HTTP server (port 7373)
│   ├── toml_edit.py     Edits TOML files in place, keeping comments and layout
│   ├── refs.py          The one list of where IDs appear (references, rename, delete)
│   ├── backups/         Old versions of files the WCT changed (not in git)
│   └── wct.html         Single-page WCT editor UI
├── data/                All TOML world data — see data/README.md for full details
│   ├── players/         Cross-world player saves
│   └── <world_id>/      World folder (contains config.toml + zone subfolders)
├── tools/               Authoring and maintenance utilities (validate, map, bot, etc.)
├── launch_cli.py        Start CLI frontend
├── launch_web.py        Start game web frontend (new window + browser)
├── launch_wct.py        Start World Creation Tool (new window + browser)
├── config.py            Root-level re-export of frontend/config.py
├── requirements.txt     (empty — zero external dependencies)
├── README.md            This file
├── engine/README.md     Engine architecture and system reference
└── data/README.md       World data organisation and authoring guide
```

---

## Systems

### Combat
Turn-based. Both player and NPC use fighting styles with matchup multipliers,
gear affinity bonuses, and passive abilities (parry, riposte, bleed, dodge,
counter, etc.) that unlock at proficiency thresholds.

### Fighting styles
Each style has matchup multipliers against enemy tags, optional gear affinity
bonuses, and passive abilities that unlock at proficiency thresholds. Proficiency
grows through combat against appropriate targets. New styles are learned from
trainer NPCs.

### Dialogue
Branching TOML trees with conditions (flags, quests, items, skills, prestige),
script execution on response, and substitution tokens. Falls back to a plain
string, then to auto-generated brush-off lines.

### Quests
Multi-step, tracked per-character. Quest flags, script ops, and dialogue
conditions interact to gate content and reward completion.

### Script engine
53 ops embedded in dialogue responses, NPC kill scripts, round scripts,
`give_accepts` handlers, item `on_get`/`on_drop` arrays, room `on_enter`,
`on_sleep`, `on_wake` arrays, and door event arrays. Covers output, player
state, inventory, quests, styles, world state, skills, status effects,
prestige, companions, bank, light, player attributes, conditionals, and flow
control. See `wct/WORLD_MANUAL.md` Appendix C for the full op reference.

### Skills
Skills are world-configurable — defined per-world in `data/<world_id>/config.toml`
under `[skills]`. Each 0–100, growing through use. Bonus = `skill ÷ 10` on a d20 vs DC.
`first_world` ships with seven: `stealth` · `survival` · `perception` · `athletics` ·
`social` · `arcana` · `mining`.

### Prestige
Signed integer (−999…+999) representing reputation. Moves through story events.
Affects merchant prices, NPC hostility, and faction access.

### Death and respawn
However you fall, you wake at your bind point (the last town room you entered) with
full HP and zero gold, and keep playing. Your things lie where you fell for 10 minutes;
25% XP debt blocks new XP until repaid. Worlds can change this with `[defeat]`.

### Crafting commissions
NPCs accept materials and produce quality-tiered items after a turn-based delay.
Four tiers: poor / standard / exceptional / masterwork.

### Bank
Global account with deposit/withdraw/upgrade. Slots expand through gold or
quests. Multiple bankers in the world share one account per character.

### Companions
Three tiers: narrative (story only), utility (exploration abilities), combat
(attacks once per round alongside the player). One active at a time.

### Light mechanic
Rooms have a `light` level (0–10, default 10). Items can add or subtract from
effective light via `light_add`. Players have a `vision_threshold` (default 3,
script-modifiable). When `effective_light < vision_threshold` the player is blind:
room descriptions are replaced, the map can't be read, and combat accuracy drops 20%.

### Status effects
Worlds define named conditions in `config.toml` via `[[status_effect]]` blocks:
id, label, messages, combat_atk/def modifiers, and damage_per_move. The engine
ships built-in defaults (poisoned, blinded, weakened, slowed, protected) used by
any world that does not define its own blocks. Sleeping clears all active effects.

### Sleep and rest
`sleep` heals the player and ticks crafting progress. At an inn (innkeeper NPC or
`sleep` room flag): full HP restored, 20 crafting ticks. Camping (elsewhere, unless
`no_camp` flag is set): heals half max HP, 10 crafting ticks. Room `on_sleep` and
`on_wake` script arrays provide flavour hooks. All status effects are cleared on rest.

### Mining
Ore nodes are scenery items with `on_get` scripts. Requires a `pickaxe`-tagged
item and a mining skill check. Both pass and fail paths grow the skill.

### Spar system
NPCs tagged `spar` yield at 1 HP rather than dying. Useful for quest fights
where the antagonist must be defeated but not permanently removed.

### Doors and keys
Exits can be plain or locked. Items with a matching `key_tag` unlock a door.
Doors can be one-way or two-way. Multiple keys can open the same door.

### Auto-attack
Frontend loop that continues attacking a target family until all die, the player
drops below a configurable HP threshold, or a safe room is entered.

### Alias system
Per-character shorthand commands. Startup aliases (diagonals, named exits)
are defined in `frontend/config.py`. Character aliases take priority on conflict.

Aliases support **command chaining** with `;` — run multiple commands from a single word:

```
alias combo equip sword; style slashing
alias rush go north; go north; attack guard
```

You can also type `;`-separated commands directly without defining an alias.

### Logging
Structured debug logger writing to `delve.log`. Per-category control:
`combat` · `autoattack` · `dialogue` · `script` · `world` · `player` · `command`.

---

## In-game commands

| Category | Command | Description |
|---|---|---|
| **Navigation** | `north`/`n`, `south`, `east`, `west`, `up`, `down` | Move |
| | `ne`, `nw`, `se`, `sw` | Diagonal move |
| | `climb`, `enter`, `cross`, `swim`, … | Named exits |
| | `look` / `l` | Describe current room |
| | `look at <target>` | Examine item or NPC |
| **Character** | `inventory` / `i` / `status` | Stats, gear, carry weight |
| | `skills` | Skill levels and tiers |
| | `get <item>` | Pick up item |
| | `drop <item>` | Drop item |
| | `equip <item>` / `unequip <item>` | Wear / remove gear |
| | `use` / `drink <item>` | Use a consumable |
| **Combat** | `attack <npc>` / `kill <npc>` | Attack an NPC |
| | `autoattack` / `aa` / `auto` | Toggle auto-attack loop |
| | `style` | Show active style and proficiencies |
| | `style <n>` | Switch fighting style |
| | `learn <style>` | Learn from a trainer NPC |
| **Doors** | `unlock <dir>` / `lock <dir>` | Unlock / relock a door |
| **Commerce** | `list` / `buy <item>` / `sell <item>` | Shop |
| | `sleep` / `rest` | Rest at inn |
| | `commission <npc>` | List crafting commissions |
| | `commissions` | Active jobs with material status |
| | `give <item> <npc>` | Submit materials or quest items |
| | `collect <npc>` | Pick up finished commission |
| **Bank** | `deposit <item>` / `deposit gold <N>` | Store |
| | `withdraw <item>` / `withdraw gold <N>` | Retrieve |
| | `bank` | Balance view |
| | `upgrade [confirm]` | Expand slot capacity |
| **Quests** | `journal` / `j` | Quest log with commission status |
| | `talk <npc>` | Branching dialogue |
| **World** | `map` | Map of the zone as far as you know it, with stairs and locked doors |
| | `alias <n> <cmd>` / `unalias` / `aliases` | Shorthand commands; use `;` to chain: `alias combo cmd1; cmd2` |
| | `save` / `quit` | Save and exit |

---

## Tools

```bash
# Normal play
python launch_cli.py
python launch_cli.py --admin

# Game web frontend
python launch_web.py                         # → http://localhost:7374

# Data integrity — run after every data change
python tools/validate.py

# World Creation Tool — browser-based TOML editor
# Includes interactive map (pan/zoom, NPC/item counts, exit labels),
# in-browser dialogue tree and quest flow graphs, DOT export for all three,
# and integrated world validator
python launch_wct.py                         # → http://localhost:7373 (new window + browser)
python wct/wct_server.py                     # direct (no browser auto-open)

# ASCII map (terminal)
python tools/map.py                          # all zones
python tools/map.py --zone <zone_id>         # single zone
python tools/map.py --full                   # with NPC/item counts
python tools/map.py --world <name>           # select world

# AI playtester (requires ANTHROPIC_API_KEY)
python tools/ai_player.py --goal "Complete the quest" --verbose

# Offline deterministic playtester (no API key needed)
python tools/offline_bot.py
python tools/offline_bot.py --world first_world --quest ashwood_contract

# Maintenance
python tools/clean.py                        # interactive reset menu
python tools/clean.py --all                  # full reset
python tools/clean.py --cache / --state / --players
python tools/clean.py --world awoke --all    # reset one world only (its characters and their state)
```

---

## Configuration

All tunables live in `frontend/config.py`:

| Setting | Default | Description |
|---------|---------|-------------|
| `WRAP_WIDTH` | 100 | Terminal word-wrap column |
| `AUTO_ATTACK` | `True` | Enable auto-attack loop |
| `AUTO_ATTACK_STOP_HP_PCT` | 15 | Stop auto-attack below this HP% |
| `COLOR_OVERRIDES` | `{}` | Override ANSI colours per tag |
| `STARTUP_ALIASES` | see file | Diagonal and named-exit shorthands |
| `LOG_ENABLED` | `True` | Master logging switch |
| `LOG_FILE` | `"delve.log"` | Log output path |
| `LOG_LEVEL` | `"DEBUG"` | `DEBUG` / `INFO` / `WARN` |
| `LOG_CATEGORIES` | see file | Active log categories |
