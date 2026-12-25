"""Picking up, dropping, wearing, using and gathering things, and verbs that items add."""

from __future__ import annotations
import engine.world_config as _wc
from engine.msg import Tag
from engine.player import item_on_equip_message, item_on_use_effect, item_weight
from engine.commands.base import command, Commands


class Items(Commands):
    @command("get", "take")
    def _cmd_get(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Get what?")
            return
        room   = self._current_room()
        target = args.lower()
        found_item = self._resolve_item_room(target)
        if found_item is self._ALREADY_HANDLED:
            return
        if found_item is None:
            self._out(Tag.ERROR, f"You don't see '{args}' here.")
            return
        # Scenery items cannot be picked up — but if they have an on_get script
        # (e.g. ore nodes, interactive scenery), run the script first, then stop.
        if found_item.get("scenery", False):
            on_get_scene = found_item.get("on_get", [])
            if on_get_scene:
                self._run_script(on_get_scene)
            else:
                self._out(Tag.ERROR,
                          f"You can't pick up {found_item['name']} — it's not going anywhere.")
            return
        # Weight check
        w = item_weight(found_item)
        if w > 0 and not self.player.can_carry(found_item):
            cap  = self.player.carry_capacity
            curr = self.player.current_weight
            self._out(Tag.ERROR,
                      f"Too heavy! Carrying {curr}/{cap} stones. "
                      f"{found_item['name']} weighs {w}.")
            return
        room["items"] = [i for i in room["items"] if i is not found_item]
        # Auto-convert gold_value items to gold instead of carrying them
        gold_val = found_item.get("gold_value", 0)
        if gold_val:
            self.player.gold += gold_val
            cur = _wc.CURRENCY_NAME
            self._out(Tag.REWARD_GOLD,
                      f"You collect {found_item['name']} ({gold_val} {cur}). ({self.player.gold} {cur} total)")
        else:
            self.player.add_item(found_item)
            self._out(Tag.ITEM, f"You pick up {found_item['name']}.")
        # Track unique (non-respawning) items so they don't come back
        if not found_item.get("respawn", False):
            self.player.record_looted(room["id"], found_item.get("id", ""))
        # Run on_get script if defined (e.g. quest flag triggers)
        on_get = found_item.get("on_get", [])
        if on_get:
            self._run_script(on_get)

    @command("drop")
    def _cmd_drop(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Drop what?")
            return
        target = args.lower()
        item = self._resolve_item_inv(target)
        if item is self._ALREADY_HANDLED:
            return
        if not item:
            self._out(Tag.ERROR, f"You aren't carrying '{args}'.")
            return
        if item.get("no_drop"):
            self._out(Tag.ERROR, f"You'd better hold on to {item['name']}.")
            return
        self.player.remove_item(item)
        self._current_room().setdefault("items", []).append(item)
        self._out(Tag.ITEM, f"You drop {item['name']}.")
        on_drop = item.get("on_drop", [])
        if on_drop:
            self._run_script(on_drop)

    @command("equip")
    def _cmd_equip(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Equip what?")
            return
        target = args.lower()
        item = self._resolve_item_inv(target)
        if item is self._ALREADY_HANDLED:
            return
        if not item:
            self._out(Tag.ERROR, f"You aren't carrying '{args}'.")
            return
        slot = item.get("slot")
        if slot not in _wc.EQUIPMENT_SLOTS:
            self._out(Tag.ERROR, f"{item['name']} cannot be equipped "
                                 f"(no equipment slot; slot='{slot or 'none'}').")
            return
        # Unequip whatever is already in that slot
        old_item = self.player.equipped.get(slot)
        if old_item is item:
            self._out(Tag.ERROR, f"{item['name']} is already equipped.")
            return
        if old_item:
            self._out(Tag.ITEM_EQUIP, f"You remove {old_item['name']}.")
        self.player.equipped[slot] = item
        self.player.hp = min(self.player.hp, self.player.effective_max_hp)
        self._out(Tag.ITEM_EQUIP, f"You equip {item['name']} [{slot}].")
        msg = item_on_equip_message(item)
        if msg:
            self._out(Tag.ITEM, f"  {msg}")
        self._maybe_free_npc_attack("equipping gear")

    @command("unequip")
    def _cmd_unequip(self, verb: str, args: str) -> None:
        target = args.lower()
        for slot in _wc.EQUIPMENT_SLOTS:
            eq = self.player.equipped.get(slot)
            if target in slot or (eq and target in eq.get("name", "").lower()):
                if eq is None:
                    self._out(Tag.ERROR, f"Nothing equipped in {slot} slot.")
                    return
                self.player.unequip(eq)
                self._out(Tag.ITEM_EQUIP, f"You unequip {eq['name']}.")
                self._maybe_free_npc_attack("removing gear")
                return
        self._out(Tag.ERROR, f"Nothing equipped matching '{args}'.")

    @command("use", "drink")
    def _cmd_use(self, verb: str, args: str) -> None:
        """use / drink <item> — consume an item with an on_use effect."""
        if not args:
            self._out(Tag.ERROR, "Use what?")
            return
        target = args.strip().lower()
        item = self._resolve_item_inv(target)
        if item is self._ALREADY_HANDLED:
            return
        if not item:
            self._out(Tag.ERROR, f"You don't have '{args}'.")
            return
        on_use_script = item.get("on_use", [])
        fx = item_on_use_effect(item)
        if not fx and not on_use_script:
            self._out(Tag.ERROR, f"You can't use {item['name']} like that.")
            return

        # Script-based on_use: run ops; only consume if not aborted by 'fail'.
        if on_use_script:
            completed = self._run_script(on_use_script)
            if completed:
                self.player.remove_item(item)
                self._maybe_free_npc_attack("using an item")
            return

        # Effects-based on_use (legacy: heal, clear_status_*).
        all_fx = [f for f in item.get("effects", []) if f.get("type") == "on_use"]
        used = False
        messages = []
        for fx in all_fx:
            heal = int(fx.get("heal", 0))
            if heal:
                healed = self.player.heal(heal)
                if healed:
                    messages.append(f"+{healed} HP ({self.player.hp}/{self.player.effective_max_hp})")
                    used = True
            special = fx.get("special", "")
            if special.startswith("clear_status_"):
                effect_name = special[len("clear_status_"):]
                if effect_name in self.player.status_effects:
                    del self.player.status_effects[effect_name]
                    messages.append(f"{effect_name} cleared")
                    used = True
        if used:
            msg = f"You use the {item['name']}."
            if messages:
                msg += " (" + ", ".join(messages) + ")"
            self._out(Tag.SYSTEM, msg)
            self.player.remove_item(item)
            self._maybe_free_npc_attack("using an item")
        else:
            self._out(Tag.ERROR, f"Nothing happens.")

    @command("mine")
    def _cmd_mine(self, verb: str, args: str) -> None:
        """mine <ore> — Mine an ore deposit (requires a pickaxe in inventory/equipped)."""
        has_pickaxe = any(
            "pickaxe" in (item.get("tags", []) if item else [])
            for item in list(self.player.inventory)
            + [v for v in self.player.equipped.values() if v]
        )
        if not has_pickaxe:
            self._out(Tag.ERROR,
                      "You need a pickaxe to mine. (buy one from a local merchant)")
            return
        if not args:
            self._out(Tag.ERROR, "Mine what? (e.g. 'mine iron vein')")
            return
        self._out(Tag.SYSTEM, "You swing your pickaxe against the rock...")
        self._cmd_get("get", args)

    @command("chop")
    def _cmd_chop(self, verb: str, args: str) -> None:
        """chop <wood> — Chop timber (requires a hatchet or axe)."""
        has_axe = any(
            "axe" in (item.get("tags", []) if item else [])
            for item in list(self.player.inventory)
            + [v for v in self.player.equipped.values() if v]
        )
        if not has_axe:
            self._out(Tag.ERROR,
                      "You need a hatchet or axe to chop wood.")
            return
        if not args:
            self._out(Tag.ERROR, "Chop what? (e.g. 'chop timber')")
            return
        self._out(Tag.SYSTEM, "You raise your axe and swing...")
        self._cmd_get("get", args)

    @command("loot")
    def _cmd_loot_corpse(self, verb: str, args: str) -> None:
        """loot corpse  — Recover items from your corpse in this room."""
        room = self._current_room()
        if not room:
            return
        corpses = self.world.get_corpses(self.player.room_id)
        # Find own corpse first; allow looting any if no personal one
        own = [c for c in corpses if c["owner"] == self.player.name]
        target = own[0] if own else (corpses[0] if corpses else None)
        if not target:
            self._out(Tag.ERROR, "There is no corpse here to loot.")
            return
        items = list(target.get("items", []))
        if not items:
            self._out(Tag.SYSTEM, "The corpse is empty.")
            self.world.remove_corpse(self.player.room_id, target)
            return
        taken, left = [], []
        for item in items:
            if self.player.can_carry(item):
                self.player.inventory.append(item)
                taken.append(item["name"])
            else:
                left.append(item)
        if taken:
            self._out(Tag.ITEM,
                      f"You recover: {', '.join(taken)}.")
        if left:
            self._out(Tag.ERROR,
                      f"Too heavy to carry: {', '.join(i['name'] for i in left)}. "
                      f"({self.player.current_weight}/{self.player.carry_capacity} stones)")
        if not left:
            self.world.remove_corpse(self.player.room_id, target)
        else:
            # Leave remaining items on corpse
            target["items"] = left

    def _item_commands_for(self, item: dict) -> list[dict]:
        """Return the [[commands]] list for an item, or []."""
        return item.get("commands", [])

    def _try_item_command(self, verb: str, args: str) -> bool:
        """Check inventory and room items for a matching [[commands]] entry and
        run its ops.  Returns True if a command was found and executed."""
        room = self._current_room()
        candidates: list[dict] = list(self.player.inventory)
        if room:
            candidates += room.get("items", [])
        for item in candidates:
            for cmd in self._item_commands_for(item):
                if cmd.get("verb", "").lower() == verb:
                    ops = cmd.get("ops", [])
                    if ops:
                        self._run_script(ops)
                    return True
        return False
