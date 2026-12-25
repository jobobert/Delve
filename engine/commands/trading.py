"""Shops and banks."""

from __future__ import annotations
import copy
import re

import engine.prestige as prestige_mod
import engine.world_config as _wc
from engine.msg import Tag
from engine.player import item_weight
from engine.world import _short
from engine.commands.base import command, Commands


class Trading(Commands):
    def _shop_npc(self) -> "dict | None":
        """Return a live shop NPC in the current room, or None."""
        room = self._current_room()
        if not room:
            return None
        for npc in room.get("_npcs", []):
            if npc.get("hp", 1) > 0 and npc.get("shop"):
                return npc
        return None

    def _shop_price(self, base_price: int) -> "tuple[int, str]":
        """What this player pays, and a note when their reputation changed it."""
        mod  = prestige_mod.shop_modifier(self.player.prestige)
        note = " (prestige discount)" if mod < 1.0 else " (prestige surcharge)" if mod > 1.0 else ""
        return max(1, int(base_price * mod)), note

    @command("list", "wares", "shop", takes_time=False)
    def _cmd_list(self, verb: str, args: str) -> None:
        npc = self._shop_npc()
        if not npc:
            self._out(Tag.ERROR, "There's no one here to trade with.")
            return
        self._blank()
        abbrev = _wc.CURRENCY_ABBREV
        self._out(Tag.SHOP, f"{npc['name']} offers:")
        self._out(Tag.SHOP, f"  {'Item':<22} {'Price':>6}  Description")
        self._out(Tag.SHOP, f"  {'─'*22} {'─'*6}  {'─'*24}")
        for entry in npc.get("shop", []):
            item_id = entry.get("item_id", "")
            price, _ = self._shop_price(entry.get("price", 0))
            tmpl    = self.world.items.get(item_id)
            if tmpl:
                w = item_weight(tmpl)
                w_str = f" {w}st" if w else ""
                self._out(Tag.SHOP,
                          f"  {tmpl['name']:<22} {price:>5}{abbrev}  {_short(tmpl)}{w_str}")
        self._out(Tag.SHOP, f"  (You have {self.player.gold} {_wc.CURRENCY_NAME})")

    @command("buy")
    def _cmd_buy(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Buy what? ('list' to see wares)")
            return
        npc = self._shop_npc()
        if not npc:
            self._out(Tag.ERROR, "There's no one here to buy from.")
            return
        target = args.lower()
        entries = {e.get("item_id", ""): e for e in npc.get("shop", [])}
        tmpl    = self._match_items([self.world.items[i] for i in entries if i in self.world.items],
                                    target)
        if tmpl is self._ALREADY_HANDLED:
            return
        if tmpl is None:
            self._out(Tag.ERROR, f"'{args}' isn't sold here.")
            return
        price, price_note = self._shop_price(entries[tmpl["id"]].get("price", 0))
        cur = _wc.CURRENCY_NAME
        if self.player.gold < price:
            self._out(Tag.ERROR,
                      f"You can't afford {tmpl['name']}. "
                      f"({price} {cur} needed{price_note}, you have {self.player.gold} {cur})")
            return
        if not self.player.can_carry(tmpl):
            w    = item_weight(tmpl)
            cap  = self.player.carry_capacity
            cw   = self.player.current_weight
            self._out(Tag.ERROR,
                      f"You can't carry {tmpl['name']} ({w} stones). "
                      f"Already carrying {cw}/{cap}.")
            return
        self.player.gold -= price
        self.player.add_item(copy.deepcopy(tmpl))
        self._out(Tag.SHOP,
                  f"You buy {tmpl['name']} for {price} {cur}{price_note}. "
                  f"({self.player.gold} {cur} remaining)")

    @command("sell")
    def _cmd_sell(self, verb: str, args: str) -> None:
        if not args:
            self._out(Tag.ERROR, "Sell what?")
            return
        npc = self._shop_npc()
        if not npc:
            self._out(Tag.ERROR, "There's no one here to sell to.")
            return
        item = self._resolve_item_inv(args.lower())
        if item is self._ALREADY_HANDLED:
            return
        if not item:
            self._out(Tag.ERROR, f"You aren't carrying '{args}'.")
            return
        if item.get("no_drop"):
            self._out(Tag.ERROR, f"You'd better hold on to {item['name']}.")
            return
        # Sell price = half of buy price, rounded down
        buy_price = next(
            (e["price"] for e in npc.get("shop", [])
             if e.get("item_id") == item.get("id")),
            None
        )
        if buy_price is None:
            buy_price = 0   # not something this shop sells: it pays 1
        sell_price = max(1, buy_price // 2)
        self.player.remove_item(item)
        self.player.gold += sell_price
        cur = _wc.CURRENCY_NAME
        self._out(Tag.SHOP,
                  f"You sell {item['name']} for {sell_price} {cur}. "
                  f"({self.player.gold} {cur} total)")

    def _banker_npc(self) -> "dict | None":
        """Return the live banker NPC in the current room, or None."""
        room = self._current_room()
        if not room:
            return None
        for npc in room.get("_npcs") or []:
            if npc.get("hp", 1) > 0 and "banker" in npc.get("tags", []):
                return npc
        return None

    @command("bank", "balance", takes_time=False)
    def _cmd_bank(self, verb: str, args: str) -> None:
        """Show bank account contents. Requires a banker NPC in the room."""
        if not self._banker_npc():
            self._out(Tag.ERROR, "There is no bank here.")
            return
        self._blank()
        self._out(Tag.SYSTEM, "── Bank Account ──────────────────────────")
        if not self.player.bank:
            self._out(Tag.SYSTEM, "  Your account is empty.")
        else:
            for i, item in enumerate(self.player.bank, 1):
                self._out(Tag.ITEM,
                          f"  {i:2}. {item.get('name','?')}"
                          f"  — {item.get('desc_short','')}")
        used = len(self.player.bank)
        cap  = self.player.bank_slots
        bg   = getattr(self.player, "banked_gold", 0)
        cur  = _wc.CURRENCY_NAME
        self._out(Tag.SYSTEM, f"  Slots: {used}/{cap}  ·  Banked {cur}: {bg}  ·  On hand: {self.player.gold} {cur}")
        if used >= cap:
            self._out(Tag.SYSTEM, "  (Account full — ask the banker about expansion)")
        self._out(Tag.SYSTEM, "──────────────────────────────────────────")
        self._blank()

    # Bank expansion tiers: slots → gold cost
    _BANK_TIERS = [
        (10,  0),     # base (free)
        (20,  150),   # tier 1
        (40,  500),   # tier 2
        (80,  2000),  # tier 3
    ]

    @command("upgrade", "expand")
    def _cmd_bank_upgrade(self, verb: str, args: str) -> None:
        """upgrade / expand  — Pay to increase bank account capacity."""
        if not self._banker_npc():
            self._out(Tag.ERROR, "There is no bank here.")
            return
        current = self.player.bank_slots
        tiers   = self._BANK_TIERS
        # Find next tier
        next_tier = next(
            ((slots, cost) for slots, cost in tiers if slots > current),
            None
        )
        if not next_tier:
            self._out(Tag.SYSTEM,
                      f"Your account is already at maximum capacity ({current} slots).")
            return
        next_slots, cost = next_tier
        cur = _wc.CURRENCY_NAME
        if args.strip().lower() in ("confirm", "yes", "y"):
            if self.player.gold < cost:
                self._out(Tag.ERROR,
                          f"You need {cost} {cur} to expand to {next_slots} slots. "
                          f"(You have {self.player.gold} {cur})")
                return
            self.player.gold      -= cost
            self.player.bank_slots = next_slots
            self._out(Tag.REWARD_GOLD,
                      f"Account expanded to {next_slots} slots. (-{cost} {cur})")
        else:
            self._out(Tag.SYSTEM,
                      f"Expand your account from {current} to {next_slots} slots for {cost} {cur}?")
            self._out(Tag.SYSTEM,  "  Type 'upgrade confirm' to proceed.")
            # Show all tiers
            self._out(Tag.SYSTEM, "  Expansion tiers:")
            for slots, c in tiers:
                label = " <- current" if slots == current else (" <- next" if slots == next_slots else "")
                self._out(Tag.SYSTEM, f"    {slots:3} slots  —  {c} {cur}{label}")

    def _currency_amount(self, args: str, available: int) -> "int | None":
        """The amount in 'gold 50', 'gold', 'gold all' or 'all gold'; None if args isn't
        about money, such as 'golden idol'. "gold" works whatever the world's currency."""
        money = "|".join({"gold", re.escape(_wc.CURRENCY_NAME.lower())})
        text  = args.strip().lower()
        if re.fullmatch(rf"all (?:{money})", text):
            return available
        m = re.fullmatch(rf"(?:{money})(?:\s+(all|-?\d+))?", text)
        if not m:
            return None
        return available if m.group(1) in (None, "all") else int(m.group(1))

    @command("deposit")
    def _cmd_deposit(self, verb: str, args: str) -> None:
        """deposit <item>  — Move an item from inventory to your bank account.
        deposit gold <N>   — Store gold in your account.
        deposit all gold   — Store all gold."""
        if not self._banker_npc():
            self._out(Tag.ERROR, "There is no bank here.")
            return
        if not args.strip():
            cur = _wc.CURRENCY_NAME
            self._out(Tag.ERROR, f"Deposit what? (e.g. 'deposit sword' or 'deposit {cur} 50')")
            return
        # ── Gold deposit ───────────────────────────────────────────────────────
        cur    = _wc.CURRENCY_NAME
        amount = self._currency_amount(args, self.player.gold)
        if amount is not None:
            if amount <= 0:
                self._out(Tag.ERROR, "Specify a positive amount to deposit.")
                return
            if amount > self.player.gold:
                self._out(Tag.ERROR,
                          f"You only have {self.player.gold} {cur}. Cannot deposit {amount} {cur}.")
                return
            self.player.gold         -= amount
            self.player.banked_gold  = getattr(self.player, "banked_gold", 0) + amount
            self._out(Tag.REWARD_GOLD,
                      f"You deposit {amount} {cur} with the banker. "
                      f"(Banked: {self.player.banked_gold} {cur} | On hand: {self.player.gold} {cur})")
            return
        item = self._resolve_item_inv(args)
        if item is None:
            self._out(Tag.ERROR, f"You're not carrying anything matching '{args}'.")
            return
        if item is self._ALREADY_HANDLED:
            return  # ambiguous — message already emitted
        max_slots = self.player.bank_slots
        if len(self.player.bank) >= max_slots:
            self._out(Tag.ERROR,
                      f"Your account is full ({max_slots} slots). "
                      f"Ask the banker about expanding your account.")
            return
        if self.player.is_equipped(item):
            self._out(Tag.SYSTEM, f"You unequip {item['name']} first.")
        self.player.remove_item(item)
        self.player.bank.append(item)
        self._out(Tag.SYSTEM,
                  f"You deposit {item['name']} with the banker. "
                  f"({len(self.player.bank)}/{max_slots} slots used)")

    @command("withdraw")
    def _cmd_withdraw(self, verb: str, args: str) -> None:
        """withdraw <item>  — Move an item from your bank account to inventory.
        withdraw gold <N>   — Retrieve stored gold."""
        if not self._banker_npc():
            self._out(Tag.ERROR, "There is no bank here.")
            return
        if not args.strip():
            cur = _wc.CURRENCY_NAME
            self._out(Tag.ERROR, f"Withdraw what? (e.g. 'withdraw sword' or 'withdraw {cur} 50')")
            return
        # ── Gold withdrawal ────────────────────────────────────────────────────
        cur    = _wc.CURRENCY_NAME
        amount = self._currency_amount(args, getattr(self.player, "banked_gold", 0))
        if amount is not None:
            banked = getattr(self.player, "banked_gold", 0)
            if amount <= 0:
                self._out(Tag.ERROR, "Specify a positive amount.")
                return
            if amount > banked:
                self._out(Tag.ERROR,
                          f"You only have {banked} {cur} banked. Cannot withdraw {amount} {cur}.")
                return
            self.player.banked_gold -= amount
            self.player.gold        += amount
            self._out(Tag.REWARD_GOLD,
                      f"You withdraw {amount} {cur}. "
                      f"(Banked: {self.player.banked_gold} {cur} | On hand: {self.player.gold} {cur})")
            return
        item = self._resolve_item_bank(args)
        if item is None:
            self._out(Tag.ERROR, f"Your bank account has nothing matching '{args}'.")
            return
        if item is self._ALREADY_HANDLED:
            return  # ambiguous — message already emitted
        if not self.player.can_carry(item):
            self._out(Tag.ERROR,
                      f"You can't carry {item['name']} — too heavy. "
                      f"({self.player.current_weight}/{self.player.carry_capacity} stones)")
            return
        self.player.bank = [i for i in self.player.bank if i is not item]
        self.player.inventory.append(item)
        self._out(Tag.SYSTEM,
                  f"You withdraw {item['name']} from the bank. "
                  f"({len(self.player.bank)} items remaining)")
