"""help, aliases, save and quit."""

from __future__ import annotations
import engine.world_config as _wc
from engine.msg import Tag
from engine.commands.base import command, Commands


class System(Commands):
    @command("help", takes_time=False)
    def _cmd_help(self, verb: str, args: str) -> None:
        """help [topic]  — topics: move, combat, gear, commerce, crafting, bank, world, system"""
        topic = args.strip().lower()
        sections = {
            "move": [
                "── Movement ──────────────────────────────────────────",
                "  n/s/e/w/u/d                    — Move in a direction",
                "  north/south/east/west/up/down   — Full direction names",
                "  go <direction>                  — Same",
                "  look / l                        — Describe your surroundings",
                "  look at <item|npc|direction>    — Examine something",
                "  examine <item|npc>              — Same as look at",
                "  map                             — Show your explored map",
            ],
            "combat": [
                "── Combat ────────────────────────────────────────────",
                "  attack <npc>      — Attack an NPC (also: kill)",
                "  style             — Show your active fighting style",
                "  style list        — List all known styles",
                "  style set <n>     — Switch to a known style",
                "  learn <style>     — Learn a style from a trainer NPC",
                "  skills            — Show adventuring skill levels",
            ],
            "gear": [
                "── Gear & Inventory ──────────────────────────────────",
                "  inventory / i / stats   — Character sheet",
                "  get <item>              — Pick up an item",
                "  drop <item>             — Drop an item",
                "  equip <item>            — Equip a weapon or armor",
                "  unequip <slot>          — Unequip from a slot",
                "  use / drink <item>      — Use a consumable",
                "  unlock <dir>            — Unlock a door (need key)",
                "  lock <dir>              — Lock a door",
            ],
            "commerce": [
                "── Commerce ──────────────────────────────────────────",
                "  list / wares / shop     — Show nearby shop wares",
                "  buy <item>              — Buy from a merchant",
                "  sell <item>             — Sell to a merchant",
                f"  sleep / rest            — Rest at an inn (costs {_wc.CURRENCY_NAME})",
            ],
            "crafting": [
                "── Crafting Commissions ──────────────────────────────",
                "  commission              — Browse a crafter commission menu",
                "  commissions             — List your active commissions",
                "  give <item> to <npc>    — Hand a material to a crafter",
                "  collect                 — Collect a finished item",
                "  (commissions also appear in your journal: j)",
            ],
            "bank": [
                "── Banking ───────────────────────────────────────────",
                "  balance / bank          — Check your account (at a bank)",
                "  deposit <item>          — Store an item in the bank",
                "  withdraw <item>         — Retrieve a stored item",
            ],
            "world": [
                "── World & Quests ─────────────────────────────────────",
                "  journal / quests / j    — Quest log, commissions, companion",
                "  talk <npc>              — Talk to an NPC",
                "  attempt / try           — Retry a skill check in this room",
                "  loot                    — Recover items from your corpse",
            ],
            "companion": [
                "── Companions ────────────────────────────────────────",
                "  companion               — Show companion status and HP",
                "  dismiss                 — Part ways with your companion",
                "  recall                  — Recall a waiting companion",
                "  (Companions are acquired through quests and dialogue.)",
                "  Companion types:",
                "    narrative  — Guide or lore companion (flag-based, no HP)",
                "    utility    — Pack animal or porter (+carry capacity)",
                "    combat     — Fights alongside you (has own HP, can be downed)",
            ],
            "system": [
                "── System ────────────────────────────────────────────",
                "  save                    — Save your character",
                "  quit / exit             — Save and quit",
                "  alias <word> <cmd>      — Create a command shortcut",
                "  alias                   — List your aliases",
                "  unalias <word>          — Remove an alias",
                "── Bank ──────────────────────────────────────────────",
                f"  bank / balance          — View stored items, {_wc.CURRENCY_NAME}, and capacity",
                "  deposit <item>          — Store item (uses a slot)",
                f"  deposit {_wc.CURRENCY_NAME} <N>  — Store {_wc.CURRENCY_NAME} with the banker",
                f"  deposit all {_wc.CURRENCY_NAME}  — Store all {_wc.CURRENCY_NAME} on hand",
                "  withdraw <item>         — Retrieve item",
                f"  withdraw {_wc.CURRENCY_NAME} <N> — Retrieve stored {_wc.CURRENCY_NAME}",
                f"  upgrade [confirm]       — Expand account capacity for {_wc.CURRENCY_NAME}",
            ],
            "gear": [
                "── Gear & Inventory ──────────────────────────────────",
                "  inventory / i           — Show carried items",
                "  equip <item>            — Wear/wield an item",
                "  unequip <item/slot>     — Remove equipped item",
                "  drop <item>             — Drop item in room",
                "  get <item>              — Pick up item from room",
                "── Equipment Slots ───────────────────────────────────",
                "  weapon                  — Main weapon",
                "  head                    — Helmet / headgear",
                "  chest                   — Chest armour",
                "  legs                    — Leg armour",
                "  arms                    — Arm/hand armour",
                "  armor                   — Full-body armour (legacy slot)",
                "  shield                  — Off-hand shield",
                "  pack                    — Backpack (increases carry weight)",
                "  ring                    — Ring",
                "  cape                    — Cape / cloak",
            ],
        }
        if not _wc.USE_CURRENCY:
            # Drop lines that only make sense with money; keep the rest as-is.
            money = _wc.CURRENCY_NAME
            sections["commerce"] = [
                "── Rest ──────────────────────────────────────────────",
                "  sleep / rest            — Rest and recover",
            ]
            sections["system"] = [
                line.replace(f"stored items, {money}, and capacity",
                             "stored items and capacity")
                for line in sections["system"]
                if f" {money} " not in line and f"for {money}" not in line
            ]
        if topic in sections:
            self._blank()
            for line in sections[topic]:
                self._out(Tag.SYSTEM, line)
            self._blank()
        else:
            self._blank()
            self._out(Tag.SYSTEM, "── Help ──────────────────────────────────────────────")
            self._out(Tag.SYSTEM, "  Type \'help <topic>\' for full command list.")
            self._blank()
            self._out(Tag.SYSTEM, "  Topics:")
            self._out(Tag.SYSTEM, "    move       — Movement and exploration")
            self._out(Tag.SYSTEM, "    combat     — Fighting, styles, skills")
            self._out(Tag.SYSTEM, "    gear       — Inventory, equip, use items")
            self._out(Tag.SYSTEM, "    commerce   — Shops and inns")
            self._out(Tag.SYSTEM, "    crafting   — Commissions from crafters")
            self._out(Tag.SYSTEM, "    bank       — Deposit and withdraw items")
            self._out(Tag.SYSTEM, "    world      — Quests and dialogue")
            self._out(Tag.SYSTEM, "    companion  — Companion status and commands")
            self._out(Tag.SYSTEM, "    system     — Save, quit, aliases")
            self._blank()
            self._out(Tag.SYSTEM, "  Quick reference:")
            self._out(Tag.SYSTEM, "    n/s/e/w      — Move        look / l   — Look around")
            self._out(Tag.SYSTEM, "    i / stats    — Inventory   j          — Journal")
            self._out(Tag.SYSTEM, "    attack <npc> — Fight       talk <npc> — Talk to NPC")
            self._out(Tag.SYSTEM, "    alias        — Command shortcuts")
            self._blank()

    @command("alias", "aliases", takes_time=False)
    def _cmd_alias(self, verb: str, args: str) -> None:
        """alias [word [expansion]]  — View or set command aliases.

        alias               — list all current aliases
        alias atk attack    — make 'atk' expand to 'attack'
        alias gs attack goblin scout  — multi-word expansion works too
        """
        args = args.strip()
        if not args:
            # List all aliases
            self._blank()
            self._out(Tag.SYSTEM, "── Your aliases ──────────────────────────")
            if not self.player.aliases:
                self._out(Tag.SYSTEM, "  No aliases set.")
                self._out(Tag.SYSTEM, "  Use: alias <word> <expansion>")
            else:
                for word, expansion in sorted(self.player.aliases.items()):
                    self._out(Tag.SYSTEM, f"  {word:<12} → {expansion}")
            self._out(Tag.SYSTEM, "──────────────────────────────────────────")
            self._blank()
            return

        parts = args.split(None, 1)
        word = parts[0].lower()
        if len(parts) == 1:
            # Show single alias
            exp = self.player.aliases.get(word)
            if exp:
                self._out(Tag.SYSTEM, f"  '{word}' → '{exp}'")
            else:
                self._out(Tag.SYSTEM, f"  No alias '{word}' set.")
            return

        expansion = parts[1].strip()
        # Guard against aliasing built-in commands that would cause confusion
        _PROTECTED = {"alias", "unalias", "quit", "exit", "save"}
        if word in _PROTECTED:
            self._out(Tag.ERROR, f"Cannot alias '{word}' — it's a protected command.")
            return

        self.player.aliases[word] = expansion
        self._out(Tag.SYSTEM, f"  Alias set: '{word}' → '{expansion}'")
        self._out(Tag.SYSTEM, "  (saved with your character)")
        self.save_game()

    @command("unalias", takes_time=False)
    def _cmd_unalias(self, verb: str, args: str) -> None:
        """unalias <word>  — Remove an alias."""
        word = args.strip().lower()
        if not word:
            self._out(Tag.ERROR, "Unalias what? (e.g. 'unalias atk')")
            return
        if word in self.player.aliases:
            del self.player.aliases[word]
            self._out(Tag.SYSTEM, f"  Alias '{word}' removed.")
            self.save_game()
        else:
            self._out(Tag.ERROR, f"No alias '{word}' found.")

    @command("save", takes_time=False)
    def _cmd_save(self, verb: str, args: str) -> None:
        self.save_game()
        self._out(Tag.SYSTEM, "Character saved.")

    @command("quit", "exit", takes_time=False)
    def _cmd_quit(self, verb: str, args: str) -> None:
        self.save_game()
        self._out(Tag.SYSTEM, "Farewell. Your progress has been saved.")
        self._quit_requested = True
