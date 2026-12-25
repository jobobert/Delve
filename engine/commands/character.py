"""The player's own sheet: inventory and stats, skills, styles, rest and the journal."""

from __future__ import annotations
import engine.prestige as prestige_mod
import engine.skills as skills_mod
import engine.styles as styles_mod
import engine.world_config as _wc
from engine.msg import Tag
from engine.world import _short
from engine.commands.base import command, Commands


class Character(Commands):
    @command("inventory", "i", "stats", "score", "status", takes_time=False)
    def _cmd_status(self, verb: str, args: str) -> None:
        """Combined character sheet: stats + equipped + inventory in one view."""
        p     = self.player
        W     = 32   # column width
        ruler = "─" * W

        # ── Header ───────────────────────────────────────────────────
        self._blank()
        self._out(Tag.STATS, ruler)
        self._out(Tag.STATS, f"  {p.name:<14} Level {p.level}")
        self._out(Tag.STATS, ruler)

        # ── Vitals ───────────────────────────────────────────────────
        hp_bar_len = 16
        filled = int(hp_bar_len * p.hp / max(p.effective_max_hp, 1))
        bar    = "█" * filled + "░" * (hp_bar_len - filled)
        self._out(Tag.STATS, f"  HP  [{bar}] {p.hp}/{p.effective_max_hp}")
        currency = f"   {_wc.CURRENCY_NAME.title()}: {p.gold}" if _wc.USE_CURRENCY else ""
        self._out(Tag.STATS, f"  XP  {p.xp}/{p.xp_next}{currency}")

        # ── Combat stats ─────────────────────────────────────────────
        self._out(Tag.STATS, ruler)
        self._out(Tag.STATS,
                  f"  ATK {p.effective_attack:>3}  (base {p.attack})"
                  f"   DEF {p.effective_defense:>3}  (base {p.defense})")

        # ── Fighting style ───────────────────────────────────────────
        style      = styles_mod.get(p.active_style)
        style_name = style["name"] if style else p.active_style
        prof       = p.style_proficiency()
        passives   = styles_mod.unlocked_passives(style, prof) if style else []
        self._out(Tag.STATS,  ruler)
        self._out(Tag.STYLE,  f"  Style: {style_name}  ({prof:.0f}/100)")
        if passives:
            self._out(Tag.STYLE,
                      f"  Abilities: {', '.join(p.replace('_',' ').title() for p in passives)}")
        if len(p.known_styles) > 1:
            others = [s for s in p.known_styles if s != p.active_style]
            other_names = [styles_mod.get(s)["name"] if styles_mod.get(s) else s for s in others]
            self._out(Tag.STYLE, f"  Also known: {', '.join(other_names)}")

        # ── Carry weight ─────────────────────────────────────────────
        self._out(Tag.STATS, ruler)
        wt  = p.current_weight
        cap = p.carry_capacity
        wt_filled = int(12 * wt / max(cap, 1))
        wt_bar    = "█" * wt_filled + "░" * (12 - wt_filled)
        self._out(Tag.STATS, f"  Carry [{wt_bar}] {wt}/{cap} stones")

        # ── Prestige ─────────────────────────────────────────────────
        self._out(Tag.STATS, ruler)
        self._out(Tag.STATS, prestige_mod.prestige_line(p))

        # ── World-defined attributes ──────────────────────────────────
        shown_attrs = [a for a in _wc.PLAYER_ATTRS if _wc.attr_visible(a, p.flags)]
        if shown_attrs and p.world_attrs:
            self._out(Tag.STATS, ruler)
            BAR_W = 16
            for attr_def in shown_attrs:
                aid     = attr_def.get("id", "")
                label   = aid.replace("_", " ").title()
                val     = p.world_attrs.get(aid, int(attr_def.get("default", 0)))
                lo      = int(attr_def.get("min", 0))
                hi      = int(attr_def.get("max", 100))
                display = attr_def.get("display", "number")
                if display == "bar":
                    span   = max(hi - lo, 1)
                    filled = int(BAR_W * (val - lo) / span)
                    bar    = "#" * filled + "." * (BAR_W - filled)
                    self._out(Tag.STATS, f"  {label:<14} [{bar}] {val}/{hi}")
                else:
                    self._out(Tag.STATS, f"  {label:<14} {val}")

        # ── Equipment ────────────────────────────────────────────────
        self._out(Tag.STATS, ruler)
        self._out(Tag.STATS, "  Equipment:")
        for slot in _wc.EQUIPMENT_SLOTS:
            label = slot.replace("_", " ").title().ljust(7)
            eq    = p.equipped.get(slot)
            if eq:
                self._out(Tag.ITEM_EQUIP,
                          f"  {label}< {eq['name']} — {_short(eq)}")
            else:
                self._out(Tag.SYSTEM, f"  {label}  (empty)")

        # ── Inventory ────────────────────────────────────────────────
        self._out(Tag.STATS, ruler)
        # Equipped items are on your body — exclude them from the carry list
        equipped_objs = {id(eq) for eq in p.equipped.values() if eq}
        carried = [item for item in p.inventory if id(item) not in equipped_objs]
        if not carried:
            self._out(Tag.SYSTEM, "  Carrying: nothing")
        else:
            self._out(Tag.SYSTEM, "  Carrying:")
            for item in carried:
                self._out(Tag.ITEM,
                          f"    • {item['name']} — {_short(item)}")
        self._out(Tag.STATS, ruler)

    @command("skills", "skill", takes_time=False)
    def _cmd_skills(self, verb: str, args: str) -> None:
        """Display player skill levels."""
        p = self.player
        self._blank()
        self._out(Tag.STATS, "── Adventuring Skills ─────────────────")
        for skill_id in skills_mod.SKILLS:
            val   = p.skills.get(skill_id, 0.0)
            bonus = skills_mod.skill_bonus(val)
            tier  = skills_mod.tier_name(val)
            bar_len = 20
            filled  = int(bar_len * val / 100)
            bar     = "█" * filled + "░" * (bar_len - filled)
            name    = skills_mod.SKILL_NAMES[skill_id]
            self._out(Tag.STATS,
                      f"  {name:<12} [{bar}] {int(val):>3}/100  +{bonus}  {tier}")
        # Show active status effects if any
        if p.status_effects:
            self._blank()
            self._out(Tag.STATS, "── Status Effects ─────────────────────")
            for eff, turns in p.status_effects.items():
                dur = "permanent" if turns == -1 else f"{turns} turns"
                self._out(Tag.STATS, f"  {eff.capitalize():<14} ({dur})")
        self._blank()

    @command("style")
    def _cmd_style(self, verb: str, args: str) -> None:
        """style / style list / style set <name>"""
        sub = args.strip().lower()
        all_styles = styles_mod.get_all()

        if sub == "list":
            self._blank()
            known_ids = self.player.known_styles
            if not known_ids:
                self._out(Tag.STYLE, "You have not yet learned any fighting styles.")
                return
            self._out(Tag.STYLE, "Known fighting styles:")
            for sid in known_ids:
                sdata = all_styles.get(sid)
                if not sdata:
                    continue
                prof   = self.player.style_proficiency(sid)
                active = " ◄ active" if sid == self.player.active_style else ""
                self._out(Tag.STYLE,  f"  {sdata['name']:<18} {prof:.0f}/100{active}")
                self._out(Tag.SYSTEM, f"  {'':18} {sdata['desc_short']}")
                self._out(Tag.SYSTEM, f"  {'':18} Strong vs: {', '.join(sdata.get('strong_vs',[]))}"
                                      f"  |  Weak vs: {', '.join(sdata.get('weak_vs',[]))}")
            # Hint that more exist without spoiling them
            unknown_count = len(all_styles) - len(known_ids)
            if unknown_count > 0:
                self._out(Tag.SYSTEM,
                          f"\n  ({unknown_count} other style{'s' if unknown_count>1 else ''} "
                          f"exist — seek out trainers and explore to discover them.)")
            return

        if sub.startswith("set "):
            target = sub[4:].strip()
            # Find matching known style
            matches = [sid for sid in self.player.known_styles
                       if target in sid.lower() or
                          target in all_styles.get(sid, {}).get("name", "").lower()]
            if not matches:
                self._out(Tag.ERROR, f"You don't know a style matching '{target}'.")
                self._out(Tag.SYSTEM, "Use 'style list' to see available styles.")
                return
            if len(matches) > 1:
                names = ", ".join(all_styles[m]["name"] for m in matches)
                self._out(Tag.AMBIGUOUS, f"Did you mean: {names}?")
                return
            chosen = matches[0]
            self.player.active_style = chosen
            sdata = all_styles[chosen]
            prof  = self.player.style_proficiency(chosen)
            self._out(Tag.STYLE, f"You adopt {sdata['name']} stance. (proficiency {prof:.0f}/100)")
            self._out(Tag.STYLE, f"  Strong vs: {', '.join(sdata.get('strong_vs',[]))}")
            self._out(Tag.STYLE, f"  Weak vs:   {', '.join(sdata.get('weak_vs',[]))}")
            return

        # Default: show active style details
        sid   = self.player.active_style
        sdata = all_styles.get(sid)
        if not sdata:
            self._out(Tag.ERROR, f"Unknown style '{sid}'. This is a bug.")
            return
        prof     = self.player.style_proficiency()
        passives = styles_mod.unlocked_passives(sdata, prof)
        self._blank()
        self._out(Tag.STYLE, f"Active style: {sdata['name']}  ({prof:.0f}/100)")
        self._out(Tag.STYLE, f"  {sdata['desc_short']}")
        self._out(Tag.STYLE, f"  Strong vs: {', '.join(sdata.get('strong_vs',[]))}")
        self._out(Tag.STYLE, f"  Weak vs:   {', '.join(sdata.get('weak_vs',[]))}")
        atk = sdata.get("attack_bonus", 0)
        dfn = sdata.get("defense_bonus", 0)
        if atk or dfn:
            self._out(Tag.STYLE,
                      f"  Bonuses:   attack {atk:+d}  defense {dfn:+d}")
        if passives:
            self._out(Tag.STYLE,
                      f"  Passives:  {', '.join(p.replace('_',' ').title() for p in passives)}")
        else:
            # Show next unlock hint
            next_p = next(
                (p for p in sdata.get("passives", []) if p["threshold"] > prof),
                None
            )
            if next_p:
                self._out(Tag.SYSTEM,
                          f"  Next ability at proficiency {next_p['threshold']}: "
                          f"{next_p['ability'].replace('_',' ').title()}")

    @command("learn")
    def _cmd_learn(self, verb: str, args: str) -> None:
        """learn <style> — learn a style, optionally from a trainer NPC nearby."""
        if not args:
            self._out(Tag.ERROR, "Learn what? ('style list' to see options)")
            return

        target     = args.strip().lower()
        all_styles = styles_mod.get_all()

        # Find matching style
        matches = [
            (sid, sdata) for sid, sdata in all_styles.items()
            if target in sid.lower() or target in sdata.get("name","").lower()
        ]
        if not matches:
            self._out(Tag.ERROR, f"No style matching '{args}'. Try 'style list'.")
            return
        if len(matches) > 1:
            names = ", ".join(sd["name"] for _, sd in matches)
            self._out(Tag.AMBIGUOUS, f"Did you mean: {names}?")
            return

        sid, sdata = matches[0]

        if sid in self.player.known_styles:
            self._out(Tag.STYLE, f"You already know {sdata['name']}.")
            return

        # Check for required trainer in the room
        teacher_id = sdata.get("learned_from", "")
        teacher_npc_id = None
        if teacher_id:
            room  = self._current_room()
            alive = [n for n in room.get("_npcs", []) if n.get("hp", 1) > 0]
            match = next((n for n in alive if n.get("id") == teacher_id), None)
            if not match:
                self._out(Tag.ERROR,
                          f"{sdata['name']} requires a trainer. "
                          f"Find the right teacher and ask them.")
                return
            teacher_npc_id = teacher_id

        ok, reason = styles_mod.can_learn(sdata, self.player.level, teacher_npc_id)
        if not ok:
            self._out(Tag.ERROR, reason)
            return

        self.player.learn_style(sid)
        self.player.active_style = sid
        self._out(Tag.STYLE, f"You learn {sdata['name']}!")
        self._out(Tag.STYLE, f"  {sdata['desc_short']}")
        self._out(Tag.STYLE, f"  Strong vs: {', '.join(sdata.get('strong_vs', []))}")
        self._out(Tag.STYLE, f"  Weak vs:   {', '.join(sdata.get('weak_vs',   []))}")
        self._out(Tag.STYLE, f"  Style set to {sdata['name']}.")

    @command("sleep", "rest")
    def _cmd_sleep(self, verb: str, args: str) -> None:
        room = self._current_room()
        if not room:
            return
        flags = room.get("flags", [])
        # Check for innkeeper NPC with rest_cost
        innkeeper = next(
            (n for n in room.get("_npcs", [])
             if n.get("hp", 1) > 0 and "rest_cost" in n),
            None
        )
        is_inn = innkeeper or "sleep" in flags

        # no_camp flag: this room explicitly blocks all resting
        if not is_inn and "no_camp" in flags:
            self._out(Tag.SYSTEM,
                      "There's nowhere to sleep here. Find an inn.")
            return

        # Handle innkeeper payment
        if innkeeper and _wc.USE_CURRENCY:
            cost = int(innkeeper.get("rest_cost", 5))
            cur  = _wc.CURRENCY_NAME
            if self.player.gold < cost:
                self._out(Tag.ERROR,
                          f"{innkeeper['name']} says: 'That'll be {cost} {cur} for a bed.'")
                self._out(Tag.DIALOGUE,
                          "  'Come back when you've got the coin.'")
                return
            self.player.gold -= cost
            self._out(Tag.DIALOGUE,
                      f"{innkeeper['name']} takes {cost} {cur} and hands you a key.")

        # Run on_sleep room script before resting (flavor, custom conditions)
        on_sleep = room.get("on_sleep", [])
        if on_sleep:
            self._run_script(on_sleep)

        # Heal and report
        if is_inn:
            self.player.heal_fully()
            self._out(Tag.SYSTEM, "You find a comfortable bed and sleep deeply.")
        else:
            # Camping: partial heal — restore up to half max HP
            self.player.heal(self.player.effective_max_hp // 2)
            self._out(Tag.SYSTEM,
                      "You make camp and rest through the night.")

        # A full night's rest clears all status effects and any timed stat buffs
        self.player.status_effects.clear()
        self.player.temp_stats.clear()
        if self.player.hp > self.player.effective_max_hp:
            self.player.hp = self.player.effective_max_hp

        # Run on_wake room script after resting (morning flavor, random events)
        on_wake = room.get("on_wake", [])
        if on_wake:
            self._run_script(on_wake)

        if is_inn:
            self._out(Tag.SYSTEM,
                      f"You wake rested and restored. "
                      f"({self.player.hp}/{self.player.effective_max_hp} HP)")
        else:
            self._out(Tag.SYSTEM,
                      f"You wake stiff but somewhat rested. "
                      f"({self.player.hp}/{self.player.effective_max_hp} HP)")

        # Companion recovery
        self._companion_rest_recovery()
        # Inn rest = 20 turns of crafting progress; camping = 10
        self._tick_commissions(20 if is_inn else 10)

    @command("journal", "quests", "j", takes_time=False)
    def _cmd_journal(self, verb: str, args: str) -> None:
        """Show quest journal — journal entries, quests, commissions, and companion."""
        self._blank()
        if self.player.journal:
            self._out(Tag.SYSTEM, "── Journal Entries " + "─" * 43)
            for entry in self.player.journal:
                self._out(Tag.JOURNAL, f"  {entry['title']}")
                self._out(Tag.ROOM_DESC, f"    {entry['text']}")
            self._blank()
        for tag, text in self._quests.journal_lines():
            self._out(tag, text)
        self._commissions_journal_section()
        self._companion_journal_section()
        self._blank()

    def _companion_journal_section(self) -> None:
        """Append companion status to journal if player has one."""
        comp = self.player.companion
        if not comp:
            return
        cdef   = comp.get("_def", {})
        cname  = comp.get("name", "?")
        ctype  = cdef.get("type", "narrative")
        status = comp.get("status", "unknown")
        self._blank()
        self._out(Tag.NPC, "── Companion ──────────────────────────────────")
        status_str = {
            "active":    "travelling with you",
            "waiting":   f"waiting at {comp.get('waiting_room', '?')}",
            "downed":    "downed — needs rest at an inn",
            "dismissed": "dismissed",
        }.get(status, status)
        self._out(Tag.SYSTEM, f"  {cname}  [{ctype}]  — {status_str}")
        if ctype == "combat":
            chp  = comp.get("hp", 0)
            cmhp = cdef.get("max_hp", chp)
            bar_len = 12
            filled  = int(bar_len * chp / max(cmhp, 1))
            bar     = "█" * filled + "░" * (bar_len - filled)
            self._out(Tag.STATS, f"  HP  [{bar}] {chp}/{cmhp}")
        if ctype in ("utility", "combat"):
            carry = int(cdef.get("carry_bonus", 0))
            if carry:
                self._out(Tag.STATS, f"  Carry bonus: +{carry} stones")
