"""Commissions: ordering things from a crafter, bringing materials, collecting the result."""

from __future__ import annotations
import engine.crafting as crafting_mod
import engine.world_config as _wc
from engine.msg import Tag
from engine.commands.base import command, Commands


class Crafting(Commands):
    def _crafter_npc(self) -> "dict | None":
        """Return a live crafter NPC in the current room (has commissions defined), or None."""
        room = self._current_room()
        if not room:
            return None
        for npc in room.get("_npcs", []):
            if npc.get("hp", 1) > 0 and crafting_mod.commissions_for_npc(npc.get("id", "")):
                return npc
        return None

    @command("commission", "order")
    def _cmd_commission(self, verb: str, args: str) -> None:
        """commission [npc]  — Browse a crafter's menu and place a commission."""
        npc = self._crafter_npc()
        if not npc:
            self._out(Tag.ERROR, "There is no crafter here.")
            return

        npc_id      = npc.get("id", "")
        npc_name    = npc.get("name", "the crafter")
        commissions = crafting_mod.commissions_for_npc(npc_id)

        # Check if player already has an in-progress commission with this NPC
        if crafting_mod.has_pending_commission(self.player, npc_id):
            # Show status of existing commissions
            self._out(Tag.SYSTEM, "")
            self._out(Tag.SYSTEM, f"── {npc_name} ──────────────────────────────")
            for rec in self.player.commissions:
                if rec.get("npc_id") != npc_id:
                    continue
                status = rec.get("status", "?")
                label  = rec.get("label", "item")
                if status == "waiting_materials":
                    still = crafting_mod.materials_still_needed(rec)
                    self._out(Tag.SYSTEM, f"  {label}: waiting for materials")
                    self._out(Tag.SYSTEM,  "    Still needed:")
                    for mat_id in still:
                        tag, label_str = self._material_tag_and_label(mat_id)
                        self._out(tag, f"      {label_str}")
                elif status == "in_progress":
                    turns = rec.get("turns_remaining", 0)
                    self._out(Tag.SYSTEM,
                              f"  {label}: in progress (~{turns} moves remaining)")
                elif status == "ready":
                    self._out(Tag.SYSTEM,
                              f"  {label}: READY — type 'collect' to pick it up!")
            self._out(Tag.SYSTEM, "")
            return

        # Show commission menu
        self._blank()
        self._out(Tag.DIALOGUE, f"{npc_name} looks you over.")
        self._out(Tag.SYSTEM, "")
        self._out(Tag.SYSTEM, f"── Available Commissions ─────────────────────")
        for i, c in enumerate(commissions, 1):
            mats  = ', '.join(c.get("materials", []))
            turns = c.get("turns_required", 30)
            gold  = c.get("gold_cost", 0)
            self._out(Tag.SYSTEM,
                      f"  [{i}] {c.get('label', '?')}  —  {c.get('desc', '')}")
            cost_parts = [f"materials: {mats}"]
            if gold:
                cost_parts.append(f"{gold} {_wc.CURRENCY_NAME} deposit")
            cost_parts.append(f"~{turns} moves")
            self._out(Tag.SYSTEM, f"       ({', '.join(cost_parts)})")
        self._out(Tag.SYSTEM,
                  "  [0] Never mind")
        self._out(Tag.SYSTEM, "")

        # Get player choice via input_fn (supports AI player injection)
        choices = [(str(i), c.get("label", "?")) for i, c in enumerate(commissions, 1)]
        choices.append(("0", "Never mind"))

        _input = self._input_fn if self._input_fn is not None else \
                 lambda prompt, _c: input(prompt)
        try:
            raw = _input("  > ", choices).strip()
        except (EOFError, KeyboardInterrupt):
            return

        if raw == "0" or raw.lower() in ("n", "no", "q", "quit", "never mind"):
            self._out(Tag.DIALOGUE, f"{npc_name} nods.")
            return

        try:
            choice_idx = int(raw) - 1
            if not (0 <= choice_idx < len(commissions)):
                raise ValueError
        except ValueError:
            self._out(Tag.ERROR, "Pick a number from the list.")
            return

        chosen = commissions[choice_idx]

        # Deduct upfront gold cost
        gold_cost = int(chosen.get("gold_cost", 0))
        if gold_cost and self.player.gold < gold_cost:
            cur = _wc.CURRENCY_NAME
            self._out(Tag.ERROR,
                      f"You need {gold_cost} {cur} for the deposit. "
                      f"(You have {self.player.gold} {cur})")
            return
        if gold_cost:
            self.player.gold -= gold_cost
            self._out(Tag.SYSTEM, f"  You pay {gold_cost} {_wc.CURRENCY_NAME} deposit.")

        rec = crafting_mod.start_commission(self.player, chosen)
        mats = crafting_mod.materials_still_needed(rec)

        self._out(Tag.DIALOGUE,
                  f"{npc_name} says: 'Bring me {', '.join(mats)} and I'll get started.'")
        self._out(Tag.SYSTEM,
                  f"  Commission placed: {chosen.get('label', 'item')}")
        self._out(Tag.SYSTEM,
                  f"  Use 'give <item> to {npc.get('name','crafter').split()[0].lower()}' "
                  f"to hand over materials.")
        self._out(Tag.SYSTEM, "")

    @command("commissions", takes_time=False)
    def _cmd_commissions(self, verb: str, args: str) -> None:
        """commissions  — List all active commissions across all crafters."""
        if not self.player.commissions:
            self._out(Tag.SYSTEM, "You have no active commissions.")
            return
        self._out(Tag.SYSTEM, "")
        self._out(Tag.SYSTEM, "── Active Commissions ────────────────────────")
        for rec in self.player.commissions:
            status = rec.get("status", "?")
            label  = rec.get("label", "item")
            npc_id = rec.get("npc_id", "?")
            if status == "waiting_materials":
                still    = crafting_mod.materials_still_needed(rec)
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.SYSTEM,  f"  {label} ({npc_name}): waiting for materials")
                for mat_id in still:
                    tag, label_str = self._material_tag_and_label(mat_id)
                    self._out(tag, f"      {label_str}")
            elif status == "in_progress":
                turns    = rec.get("turns_remaining", 0)
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.SYSTEM,
                          f"  {label} ({npc_name}): in progress — ~{turns} moves left")
            elif status == "ready":
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.SYSTEM,
                          f"  {label} ({npc_name}): READY — return to crafter and 'collect'")
        self._out(Tag.SYSTEM, "")

    @command("give")
    def _cmd_give(self, verb: str, args: str) -> None:
        """give <item> to <npc>  — Hand a material to a crafter NPC."""
        # Parse "give <item> to <npc>"
        lower = args.lower()
        if " to " not in lower:
            self._out(Tag.ERROR, "Give what to whom? (e.g. 'give iron ore to dorin')")
            return

        idx       = lower.index(" to ")
        item_part = args[:idx].strip()
        npc_part  = args[idx + 4:].strip().lower()

        # Resolve item in inventory
        item = self._resolve_item_inv(item_part)
        if item is None:
            self._out(Tag.ERROR, f"You aren't carrying anything matching '{item_part}'.")
            return
        if item is self._ALREADY_HANDLED:
            return

        # Resolve NPC in room
        room = self._current_room()
        if not room:
            return
        npc = self._resolve_npc(npc_part)
        if not npc:
            self._out(Tag.ERROR, f"There's no '{npc_part}' here.")
            return

        npc_id   = npc.get("id", "")
        npc_name = npc.get("name", "the crafter")
        item_id  = item.get("id", "")

        # Find a pending commission from this NPC that needs this material
        matching = None
        for rec in self.player.commissions:
            if rec.get("npc_id") != npc_id:
                continue
            if rec.get("status") != "waiting_materials":
                continue
            still_needed = crafting_mod.materials_still_needed(rec)
            if item_id in still_needed:
                matching = rec
                break

        # ── Check give_accepts (quest hand-ins and generic gifts) ─────────────
        accepts = npc.get("give_accepts", [])
        for entry in accepts:
            if entry.get("item_id") == item_id:
                self.player.remove_item(item)
                msg = entry.get("message", f"You hand {item.get('name', item_id)} to {npc_name}.")
                self._out(Tag.ITEM, msg)
                script_ops = entry.get("script", [])
                if script_ops:
                    self._run_script(script_ops)
                return

        if not matching:
            self._out(Tag.ERROR,
                      f"{npc_name} has no commission that needs {item.get('name', item_id)}.")
            return

        # Transfer item
        self.player.remove_item(item)
        now_started = crafting_mod.add_material(self.player, matching, item_id)

        self._out(Tag.ITEM,
                  f"You hand {item.get('name', item_id)} to {npc_name}.")

        if now_started:
            turns = matching.get("turns_remaining", 30)
            self._out(Tag.DIALOGUE,
                      f"{npc_name} says: 'Good, I have everything I need. "
                      f"Come back in about {turns} moves.'")
        else:
            still = crafting_mod.materials_still_needed(matching)
            self._out(Tag.DIALOGUE,
                      f"{npc_name} says: 'Thanks. Still need: {', '.join(still)}.'")

    @command("collect")
    def _cmd_collect(self, verb: str, args: str) -> None:
        """collect  — Pick up a finished commissioned item from a crafter."""
        npc = self._crafter_npc()
        if not npc:
            self._out(Tag.ERROR, "There is no crafter here.")
            return

        npc_id   = npc.get("id", "")
        npc_name = npc.get("name", "the crafter")
        rec      = crafting_mod.find_ready_commission(self.player, npc_id)

        if not rec:
            self._out(Tag.ERROR,
                      f"{npc_name} has nothing ready for you yet. "
                      f"('commissions' to check progress)")
            return

        item, quality = crafting_mod.collect_commission(self.player, rec,
                                                        world=self.world)
        tier = quality.get("tier", "standard")

        # Custom craft message for special tiers
        craft_msg = quality.get("craft_message", "")
        if craft_msg:
            self._out(Tag.DIALOGUE, f"{npc_name}: '{craft_msg}'")
        else:
            tier_lines = {
                "poor":        f"{npc_name} hands it over without meeting your eyes.",
                "standard":    f"{npc_name} wipes it clean and hands it over.",
                "exceptional": f"{npc_name} holds it up to the light before giving it to you.",
                "masterwork":  f"{npc_name} takes a long moment before letting go of it.",
            }
            self._out(Tag.DIALOGUE, tier_lines.get(tier, f"{npc_name} hands it over."))

        if not self.player.can_carry(item):
            self._out(Tag.ERROR,
                      f"You can't carry {item['name']} — too heavy! "
                      f"Drop something first, then 'collect' again.")
            # Put it back so they can collect later
            self.player.commissions.append({**rec, "status": "ready"})
            return

        self.player.inventory.append(item)
        xp = rec.get("xp_reward", 0)
        if xp:
            leveled = self.player.gain_xp(xp)
            self._out(Tag.SYSTEM, f"  You gain {xp} XP.")
            if leveled:
                self._out(Tag.SYSTEM,
                          f"  You reached level {self.player.level}!")

        self._out(Tag.ITEM, f"  You receive: {item['name']} [{tier}]")

        # Authored `result_item` pieces carry their own on_get script (quest
        # advances, flags). Procedurally built items have none, so this is a
        # no-op for ordinary commissions.
        on_get = item.get("on_get", [])
        if on_get:
            self._run_script(on_get)

        # Commission-level on_complete: quest integration, prestige, flavour.
        on_complete = rec.get("commission_def", {}).get("on_complete", [])
        if on_complete:
            self._run_script(on_complete)

        self._out(Tag.SYSTEM, "")

    def _tick_commissions(self, turns: int) -> None:
        """Advance all in-progress commissions; announce when items become ready."""
        just_ready = crafting_mod.tick_commissions(self.player, turns)
        for label in just_ready:
            self._out(Tag.SYSTEM,
                      f"  [Commission ready] Your {label} is finished! "
                      f"Return to the crafter and 'collect' it.")

    def _npc_display_name(self, npc_id: str) -> str:
        """Resolve a stored npc_id to the NPC's display name, fallback to id."""
        npc = self.world.npcs.get(npc_id, {})
        return npc.get("name", npc_id)

    def _material_tag_and_label(self, mat_id: str) -> tuple[str, str]:
        """
        Check where a commission material is. Returns (Tag, display_label).
        Priority: inventory > bank > missing.
        Resolves mat_id to item name via world item catalogue.
        """
        world_item = self.world.items.get(mat_id, {})
        name = world_item.get("name", mat_id)
        # Check inventory
        if any(i.get("id") == mat_id for i in self.player.inventory):
            return Tag.ITEM_HAVE, f"✓ {name}"
        # Check bank
        if any(i.get("id") == mat_id for i in self.player.bank):
            return Tag.ITEM_BANK, f"◈ {name} (in bank)"
        # Not found
        return Tag.ITEM_MISSING, f"✗ {name}"

    def _commissions_journal_section(self) -> None:
        """Append active commissions to the journal display, if any."""
        if not self.player.commissions:
            return
        self._out(Tag.SYSTEM, "")
        self._out(Tag.QUEST, "── Crafting Commissions ────────────────")
        for rec in self.player.commissions:
            status = rec.get("status", "?")
            label  = rec.get("label", "item")
            npc_id = rec.get("npc_id", "?")
            slot   = rec.get("slot", "")
            slot_str = f" [{slot}]" if slot else ""

            if status == "waiting_materials":
                still = crafting_mod.materials_still_needed(rec)
                self._out(Tag.QUEST,  f"  {label}{slot_str}  —  waiting for materials")
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.SYSTEM, f"    ► Bring to {npc_name}:")
                for mat_id in still:
                    tag, label_str = self._material_tag_and_label(mat_id)
                    self._out(tag, f"        {label_str}")
                self._out(Tag.SYSTEM, f"      (use 'give <item> to <npc>')")
            elif status == "in_progress":
                turns = rec.get("turns_remaining", 0)
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.QUEST,  f"  {label}{slot_str}  —  being crafted")
                self._out(Tag.SYSTEM, f"    ► Return to {npc_name} in ~{turns} moves")
            elif status == "ready":
                npc_name = self._npc_display_name(npc_id)
                self._out(Tag.QUEST,  f"  {label}{slot_str}  —  READY")
                self._out(Tag.SYSTEM, f"    ► Return to {npc_name} and type 'collect'")
