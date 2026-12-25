"""
Engine checks: plays small scenes in a throwaway world and looks at what happened.

    python -m unittest discover tests            all of them (a few seconds)
    python -m unittest tests.test_engine -k drop  only those with "drop" in the name

Saves are kept in memory, so no character file is read or written. Tests of the file
format use a temporary folder.
"""

import copy
import random
import re
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(ROOT))

import engine.saves as saves
import engine.styles as styles
import engine.world_config as wc
from engine.commands import DIRECTIONS, VERBS, CommandProcessor
from engine.events import Event, EventBus
from engine.ops import ATTRIBUTES
from engine.player import Player
from engine.script import ScriptRunner
from engine.toml_io import dump, load
from engine.world import World

LAB = {
    "config.toml": """
world_name = "Lab"
default_style = "brawl"
[skills]
perception = "Perception"
xenolore = "Alien Lore"
[[status_effect]]
id = "poisoned"
label = "Poison"
damage_per_move = 3
[[status_effect]]
id = "weakened"
label = "Weakened"
combat_atk = -2
""",
    "a/rooms.toml": """
[[room]]
id = "a1"
name = "A1"
start = true
description = "Start."
spawns = ["shopkeep", "taker"]
items = ["herb", "herb", "sword", "sword_fire", "rope", "potion"]
exits = { east = "b1", down = "a4", north = { to = "a2", locked = true, lock_tag = "k", desc = "a door" } }
[[room]]
id = "a2"
name = "A2"
description = "Two."
exits = { south = { to = "a1", locked = true, lock_tag = "k", desc = "a door" }, up = "a3" }
[[room]]
id = "a3"
name = "A3"
description = "Hot."
flags = ["hazard"]
hazard_damage = 7
exits = { down = "a2" }
[[room]]
id = "a4"
name = "A4"
description = "Den."
spawns = ["wolf"]
exits = { up = "a1" }
""",
    "b/rooms.toml": """
[[room]]
id = "b1"
name = "B1"
description = "Between."
flags = ["town"]
exits = { west = "a1", east = "c1" }
""",
    "c/rooms.toml": """
[[room]]
id = "c1"
name = "C1"
description = "Far."
spawns = ["guard", "guard"]
exits = { west = "b1", north = { to = "b1", locked = true, lock_tag = "k", desc = "a gate" } }
[[room]]
id = "c2"
name = "C2"
description = "Farther."
spawns = ["hermit"]
exits = { west = "c1" }
""",
    "a/npcs.toml": """
[[npc]]
id = "shopkeep"
name = "Banker"
desc_short = "keeps shop"
hp = 50
max_hp = 50
attack = 1
defense = 0
tags = ["banker"]
shop = [{ item_id = "sword", price = 100 }, { item_id = "sword_fire", price = 300 }]
[[npc]]
id = "taker"
name = "Taker"
desc_short = "takes things"
hp = 999
max_hp = 999
attack = 1
defense = 0
give_accepts = [{ item_id = "sword", message = "Thanks." }]
[[npc]]
id = "guard"
name = "Guard"
desc_short = "stands"
hp = 30
max_hp = 30
attack = 1
defense = 0
[[npc]]
id = "hermit"
name = "Hermit"
desc_short = "sits"
hp = 10
max_hp = 10
attack = 1
defense = 0
[[npc]]
id = "wolf"
name = "Wolf"
desc_short = "growls"
max_hp = [500, 600]
attack = [900, 950]
defense = 0
hostile = true
""",
    "a/items.toml": """
[[item]]
id = "herb"
name = "Herb"
[[item]]
id = "rope"
name = "Rope"
[[item]]
id = "potion"
name = "Potion"
respawn = true
effects = [{ type = "on_use", heal = 500 }]
[[item]]
id = "sword"
name = "Sword"
slot = "weapon"
effects = [{ type = "stat_bonus", stat = "attack", amount = 7 }]
[[item]]
id = "sword_fire"
name = "Sword of Fire"
slot = "weapon"
effects = [{ type = "stat_bonus", stat = "attack", amount = 20 }]
[[item]]
id = "ring"
name = "Ring"
slot = "ring"
effects = [{ type = "stat_bonus", stat = "max_hp", amount = 50 }]
[[item]]
id = "idol"
name = "Golden Idol"
[[item]]
id = "rock"
name = "Rock"
weight = 6
[[item]]
id = "key"
name = "Key"
tags = ["k"]
[[item]]
id = "charm"
name = "Charm"
no_drop = true
""",
    "a/styles/styles.toml": """
[[style]]
id = "brawl"
name = "Brawl"
desc_short = "Fists."
[[style]]
id = "jab"
name = "Jab"
desc_short = "Weakening."
[[style.passives]]
ability = "sap"
threshold = 0
trigger = "attack"
chance = 1.0
on_activate = [{ op = "apply_status", effect = "weakened", duration = 5, target = "npc" }]
""",
    "a/processes.toml": """
[[process]]
id = "clock"
interval = 100
autostart = true
""",
}


class MemoryStore:
    """A second kind of storage. That the game runs on it shows saves can be swapped."""

    def __init__(self):
        self.characters, self.state = {}, {}

    def names(self):                      return sorted(self.characters)
    def exists(self, name):               return name.lower() in self.characters
    def read_character(self, name):       return copy.deepcopy(self.characters.get(name.lower()))
    def write_character(self, name, d):   self.characters[name.lower()] = copy.deepcopy(d)
    def read_state(self, name, key):      return copy.deepcopy(self.state.get((name.lower(), key), {}))
    def write_state(self, name, key, d):  self.state[name.lower(), key] = copy.deepcopy(d)
    def take_problems(self):              return []


class Game:
    """One sitting at the game. Game(again=g) comes back later to what g saved."""

    def __init__(self, world: Path, again: "Game | None" = None):
        wc.init(world)
        self.world = World(world)
        self.player = Player.load("tess")
        if self.player is None:
            self.player = Player.create_new("tess")
            self.player.room_id = self.world.start_room
            self.player.attack, self.player.defense = 10, 1
        self.world.attach_player(self.player)
        self.lines, self.deaths = [], 0
        bus = EventBus()
        bus.subscribe(Event.OUTPUT, lambda m: self.lines.append(m.text))
        bus.subscribe(Event.PLAYER_DIED, self._died)
        self.proc = CommandProcessor(self.world, self.player, bus, input_fn=lambda *a: "0")

    def _died(self):
        self.deaths += 1

    def do(self, command: str) -> str:
        self.lines.clear()
        self.proc.process(command)
        return "\n".join(self.lines)

    def run(self, *ops) -> str:
        self.lines.clear()
        ScriptRunner(self.proc._ctx).run(list(ops))
        return "\n".join(self.lines)

    def give(self, *ids) -> list:
        items = [self.world.spawn_item(i) for i in ids]
        self.player.inventory += items
        return items

    def room(self, rid: str) -> dict:
        return self.world.prepare_room(rid, self.player)

    def npcs(self, rid: str) -> list:
        return [n["id"] for n in self.room(rid)["_npcs"] if n["hp"] > 0]

    def items(self, rid: str) -> list:
        return [i["name"] for i in self.room(rid)["items"]]


class LabCase(unittest.TestCase):
    def setUp(self):
        random.seed(1)
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.path = Path(self._tmp.name) / "lab"
        for name, text in LAB.items():
            self.write(name, text)
        saves.use(MemoryStore())
        self.addCleanup(saves.use, saves.FileStore())
        self.g = Game(self.path)

    def write(self, name: str, text: str):
        f = self.path / name
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(text, encoding="utf-8")

    def edit(self, name: str, old: str, new: str):
        self.assertIn(old, LAB[name])
        self.write(name, LAB[name].replace(old, new))

    def quit_and_return(self) -> Game:
        self.g.do("quit")
        self.g = Game(self.path)
        return self.g


class SavedWorld(LabCase):
    def test_moved_npc_stays_moved(self):
        self.g.room("c1")
        self.g.run({"op": "move_npc", "npc_id": "guard", "to_room": "a2"})
        g = self.quit_and_return()
        self.assertEqual((g.npcs("a2"), g.npcs("c1")), (["guard"], ["guard"]))

    def test_npc_moves_from_and_to_unloaded_zones(self):
        self.g.do("look")
        self.g.run({"op": "move_npc", "npc_id": "hermit", "to_room": "a2"})
        self.assertEqual((self.g.npcs("a2"), self.g.npcs("c2")), (["hermit"], []))
        self.g.do("east"); self.g.do("east")
        g = self.quit_and_return()
        g.run({"op": "move_npc", "npc_id": "hermit", "to_room": "c1"})
        self.assertEqual((g.npcs("a2"), g.npcs("c1")), ([], ["guard", "guard", "hermit"]))

    def test_npc_already_there_does_not_fetch_a_namesake(self):
        self.g.run({"op": "move_npc", "npc_id": "guard", "to_room": "a2"})
        self.g.do("east"); self.g.do("west")
        self.g.run({"op": "move_npc", "npc_id": "guard", "to_room": "a2"})
        self.assertEqual(self.g.npcs("a2"), ["guard"])

    def test_npc_moved_to_unknown_room_stays_put(self):
        self.g.run({"op": "move_npc", "npc_id": "taker", "to_room": "nope"})
        self.assertIn("taker", self.g.npcs("a1"))

    def test_spawned_npc_is_saved_and_room_keeps_its_own(self):
        self.g.run({"op": "spawn_npc", "npc_id": "guard", "room_id": "a4"})
        self.assertEqual(self.g.npcs("a4"), ["wolf", "guard"])
        self.assertEqual(self.quit_and_return().npcs("a4"), ["wolf", "guard"])

    def test_spawned_npc_has_rolled_stats(self):
        self.g.run({"op": "spawn_npc", "npc_id": "wolf", "room_id": "a2"})
        wolf = self.g.room("a2")["_npcs"][0]
        self.assertIn(wolf["max_hp"], (500, 600))
        self.assertEqual(wolf["hp"], wolf["max_hp"])

    def test_npc_details_survive(self):
        wolf = self.g.room("a4")["_npcs"][0]
        wolf["hp"], wolf["hostile"] = 42, False
        again = self.quit_and_return().room("a4")["_npcs"][0]
        self.assertEqual((again["hp"], again["hostile"], again["max_hp"]), (42, False, wolf["max_hp"]))

    def test_killed_npc_stays_dead_and_twin_lives(self):
        self.g.room("c1")["_npcs"][0]["hp"] = 0
        self.assertEqual(self.quit_and_return().npcs("c1"), ["guard"])
        self.assertEqual(self.quit_and_return().npcs("c1"), ["guard"])

    def test_npc_that_fled_comes_back_fresh(self):
        room = self.g.room("c1")
        room["_npcs"][0]["hp"] = 1
        self.g.world.npc_flees(room, room["_npcs"][0])
        self.assertEqual(self.g.npcs("c1"), ["guard"])
        self.assertEqual([n["hp"] for n in self.quit_and_return().room("c1")["_npcs"]], [30, 30])

    def test_dropped_item_stays_where_it_was_found(self):
        self.g.do("get rope"); self.g.do("drop rope")
        self.assertIn("Rope", self.quit_and_return().items("a1"))

    def test_taken_item_stays_taken(self):
        self.g.do("get rope")
        g = self.quit_and_return()
        self.assertNotIn("Rope", g.items("a1"))
        self.assertEqual([i["name"] for i in g.player.inventory], ["Rope"])

    def test_taking_one_of_two_leaves_one(self):
        self.g.do("get herb")
        self.assertEqual(self.quit_and_return().items("a1").count("Herb"), 1)

    def test_upgraded_and_commissioned_items_survive_on_the_floor(self):
        sword, = self.g.give("sword")
        sword["effects"][0]["amount"] = 50
        self.g.player.inventory.append({"id": "made", "name": "Fine Blade", "slot": "weapon", "effects": []})
        self.g.player.room_id = "a2"
        self.g.do("drop sword"); self.g.do("drop blade")
        items = self.quit_and_return().room("a2")["items"]
        self.assertEqual([i["name"] for i in items], ["Sword", "Fine Blade"])
        self.assertEqual(items[0]["effects"][0]["amount"], 50)

    def test_respawning_item_returns_but_does_not_pile_up(self):
        self.g.do("get potion")
        g = self.quit_and_return()
        self.assertEqual(g.items("a1").count("Potion"), 1)
        g.do("drop potion")
        self.assertEqual(self.quit_and_return().items("a1").count("Potion"), 2)

    def test_unvisited_rooms_keep_their_save_through_another_sitting(self):
        self.g.player.room_id = "a2"
        self.g.give("ring"); self.g.do("drop ring")
        self.g.run({"op": "move_npc", "npc_id": "hermit", "to_room": "a2"})
        g = self.quit_and_return()
        g.player.room_id = "a1"
        g.do("look")
        g = self.quit_and_return()
        self.assertEqual((g.items("a2"), g.npcs("a2")), (["Ring"], ["hermit"]))

    def test_light_and_far_locks_survive(self):
        self.g.run({"op": "set_room_light", "room_id": "c1", "value": 0},
                   {"op": "unlock_exit", "room_id": "c1", "direction": "north"})
        room = self.quit_and_return().room("c1")
        self.assertEqual((room["light"], room["exits"]["north"]["locked"]), (0, False))

    def test_adjust_light_is_temporary(self):
        self.g.run({"op": "adjust_light", "amount": -4})
        self.assertEqual(self.g.room("a1")["light"], 6)
        self.assertEqual(self.quit_and_return().room("a1").get("light", 10), 10)

    def test_world_edits_reach_old_saves(self):
        self.g.room("c1"); self.g.room("a1"); self.g.do("get rope"); self.g.do("save")
        self.edit("c/rooms.toml", 'spawns = ["guard", "guard"]', 'spawns = ["guard", "hermit"]')
        self.edit("a/rooms.toml", '"rope", "potion"]', '"rope", "potion", "idol"]')
        self.g = Game(self.path)
        self.assertEqual(self.g.npcs("c1"), ["guard", "hermit"])
        self.assertEqual(self.g.items("a1").count("Golden Idol"), 1)
        self.assertNotIn("Rope", self.g.items("a1"))

    def test_saves_from_before_this_format(self):
        saves.store.write_state("tess", "a", {"a1": {
            "npcs": [{"id": "shopkeep", "hp": 50}, {"id": "taker", "hp": 5}],
            "item_ids": ["rope"], "exit_locks": {"north": False}}})
        saves.store.write_state("tess", "c", {"c1": {
            "npcs": [{"id": "guard", "hp": 0}, {"id": "guard", "hp": 12}]}})
        self.g = Game(self.path)
        for _ in range(2):
            room = self.g.room("a1")
            self.assertEqual(sorted(self.g.items("a1")), ["Potion", "Rope"])
            self.assertEqual([n["hp"] for n in room["_npcs"]], [50, 5])
            self.assertFalse(room["exits"]["north"]["locked"])
            self.assertEqual([n["hp"] for n in self.g.room("c1")["_npcs"] if n["hp"] > 0], [12])
            self.quit_and_return()

    def test_nothing_is_written_until_the_game_saves(self):
        self.g.do("save")
        before = copy.deepcopy((saves.store.characters, saves.store.state))
        self.g.do("get rope"); self.g.do("east"); self.g.do("east")
        self.assertEqual((saves.store.characters, saves.store.state), before)

    def test_quit_saves_processes(self):
        self.g.do("get rope")
        self.assertEqual(self.quit_and_return().proc._processes._state["clock"]["ticks"], 1)

    def test_character_from_another_world_is_refused(self):
        self.g.player.world_id = "elsewhere"
        with self.assertRaises(saves.SaveError):
            World(self.path).attach_player(self.g.player)


class Dying(LabCase):
    def assertDefeated(self, room):
        g = self.g
        self.assertEqual((g.deaths, g.player.room_id, g.player.hp), (1, "a1", g.player.effective_max_hp))
        self.assertFalse(g.proc.quit_requested)
        self.assertEqual([i["name"] for c in g.world.get_corpses(room) for i in c["items"]], ["Sword"])
        self.assertEqual([i["name"] for i in g.player.inventory], ["Charm"])
        self.assertIsNone(g.player.equipped["weapon"])

    def setUp(self):
        super().setUp()
        self.g.give("sword", "charm")
        self.g.do("equip sword")

    def test_in_a_fight(self):
        self.g.player.room_id = "a4"
        self.g.do("attack wolf")
        self.assertDefeated("a4")

    def test_to_a_first_strike(self):
        self.g.do("down")
        self.assertDefeated("a4")

    def test_while_equipping(self):
        self.g.player.room_id = "a4"
        with mock.patch("random.random", return_value=0.0):
            self.g.do("unequip sword")
        self.assertDefeated("a4")

    def test_to_poison(self):
        self.g.player.hp, self.g.player.status_effects = 2, {"poisoned": 9}
        self.g.do("get nothing")
        self.assertDefeated("a1")

    def test_to_a_hazard(self):
        self.g.player.room_id, self.g.player.hp = "a3", 3
        self.g.do("get nothing")
        self.assertDefeated("a3")

    def test_to_a_script(self):
        self.g.room("b1")["on_enter"] = [{"op": "damage", "amount": 999}]
        self.g.do("east")
        self.g.player.bind_room, room = "", self.g.player.room_id
        self.assertEqual((room, self.g.deaths), ("b1", 1))     # b1 is a town room

    def test_corpse_survives_quitting(self):
        self.g.do("down")
        g = self.quit_and_return()
        g.player.room_id = "a4"
        self.assertIn("Sword", g.do("loot"))
        self.assertEqual(g.world.get_corpses("a4"), [])

    def test_old_corpse_decays(self):
        self.g.do("down")
        with mock.patch("time.time", return_value=9e12):
            self.assertEqual(self.g.world.get_corpses("a4"), [])

    def test_defaults_can_be_overridden(self):
        self.write("config.toml", LAB["config.toml"] + '[defeat]\ntitle = "DARK"\ngear = "carried"\n')
        wc.init(self.path)
        self.assertEqual((wc.DEFEAT["title"], wc.DEFEAT["gear"], wc.DEFEAT["xp_debt_percent"]), ("DARK", "carried", 25))


class Items(LabCase):
    def test_identical_items_on_the_floor(self):
        self.assertIn("pick up Herb", self.g.do("get herb"))

    def test_full_name_beats_longer_name(self):
        self.assertIn("pick up Sword.", self.g.do("get sword"))
        self.g.do("get sword of fire")
        self.assertIn("equip Sword [", self.g.do("equip sword"))
        self.assertIn("+7", self.g.do("look at sword"))

    def test_asks_once_when_unsure(self):
        self.assertEqual(self.g.do("get swo"), "Did you mean: Sword, Sword of Fire?")
        self.g.player.gold = 999
        self.assertIn("You buy Sword for", self.g.do("buy sword"))

    def test_dropping_a_spare_keeps_the_worn_one(self):
        a, b = self.g.give("sword", "sword")
        self.g.player.equipped["weapon"] = a
        self.g.do("drop sword")
        self.assertIs(self.g.player.equipped["weapon"], a)
        self.assertEqual(self.g.player.inventory, [a])

    def test_giving_and_banking_take_the_item_off(self):
        self.g.give("sword"); self.g.do("equip sword"); self.g.do("give sword to taker")
        self.assertEqual((self.g.player.effective_attack, self.g.player.inventory), (10, []))
        self.g.give("sword"); self.g.do("equip sword"); self.g.do("deposit sword")
        self.assertEqual((self.g.player.effective_attack, len(self.g.player.bank)), (10, 1))

    def test_full_bank_leaves_the_item_on(self):
        self.g.player.bank = self.g.give("herb") * 10
        self.g.player.inventory = []
        self.g.give("sword"); self.g.do("equip sword"); self.g.do("deposit sword")
        self.assertIsNotNone(self.g.player.equipped["weapon"])

    def test_max_hp_gear(self):
        self.g.give("ring"); self.g.do("equip ring")
        self.g.player.hp = 10
        self.g.do("sleep")
        self.assertEqual(self.g.player.hp, 85)        # camping restores half of 150
        self.g.do("sleep")
        self.assertEqual(self.g.player.hp, 150)
        self.g.do("unequip ring")
        self.assertEqual(self.g.player.hp, 100)

    def test_looting_too_much_duplicates_nothing(self):
        rocks = [self.g.world.spawn_item("rock") for _ in range(2)]
        self.g.world.drop_corpse("a1", "tess", rocks)
        self.g.do("loot")
        left = self.g.world.get_corpses("a1")[0]["items"]
        self.assertEqual((len(self.g.player.inventory), len(left)), (1, 1))

    def test_bank_money_and_things_named_after_it(self):
        self.g.player.gold = 90
        self.g.give("idol")
        self.assertIn("deposit Golden Idol", self.g.do("deposit golden idol"))
        for command, banked in (("deposit gold 50", 50), ("deposit all gold", 90),
                                ("withdraw gold 30", 60), ("deposit gold -5", 60), ("withdraw gold", 0)):
            self.g.do(command)
            self.assertEqual(self.g.player.banked_gold, banked, command)

    def test_price_shown_is_price_charged(self):
        self.g.player.prestige, self.g.player.gold = -60, 500
        shown = next(l for l in self.g.do("list").splitlines() if l.startswith("  Sword  "))
        self.g.do("buy sword")
        self.assertIn(f" {500 - self.g.player.gold}g", shown)


class Rules(LabCase):
    def test_reading_and_typos_take_no_time(self):
        self.g.player.room_id, self.g.player.status_effects = "a3", {"poisoned": 5}
        for command in ("look", "help", "i", "lokk", "map"):
            self.g.do(command)
        self.assertEqual((self.g.player.hp, self.g.player.status_effects), (100, {"poisoned": 5}))
        self.g.do("get nothing")
        self.assertEqual((self.g.player.hp, self.g.player.status_effects), (90, {"poisoned": 4}))

    def test_big_award_gives_every_level(self):
        self.g.player.gain_xp(1000)
        self.assertEqual((self.g.player.level, self.g.player.xp, self.g.player.xp_next), (5, 188, 505))

    def test_short_direction_unlocks_both_sides(self):
        self.g.give("key")
        self.assertIn("unlock the door", self.g.do("unlock n"))
        self.assertFalse(self.g.room("a2")["exits"]["south"]["locked"])

    def test_only_this_worlds_styles(self):
        self.assertEqual(sorted(styles.get_all()), ["brawl", "jab"])
        self.g.player.active_style = "whirlwind"
        self.assertEqual(self.quit_and_return().player.active_style, "brawl")

    def test_style_can_weaken_an_enemy(self):
        self.g.player.active_style = "jab"
        self.g.do("attack taker")
        taker = self.g.room("a1")["_npcs"][1]
        self.assertEqual(taker["status_effects"], {"weakened": 5})
        self.assertIsNone(self.g.proc._ctx.npc)

    def test_end_combat(self):
        self.g.run({"op": "end_combat"})
        self.g.do("attack taker")
        self.assertFalse(self.g.proc._combat.done)
        self.g.room("a1")["_npcs"][1]["round_script"] = [{"op": "end_combat"}]
        self.g.do("attack taker")
        self.assertTrue(self.g.proc._combat.done and self.g.proc._combat.player_won)


class Scripts(LabCase):
    def test_fail_in_a_script_file_stops_the_script_that_ran_it(self):
        self.write("s.toml", '[[ops]]\nop = "fail"\n')
        self.g.run({"op": "if_not_flag", "flag": "x", "then": [
                       {"op": "run_script_file", "path": "s.toml"}]},
                   {"op": "set_flag", "flag": "went_on"})
        self.assertNotIn("went_on", self.g.player.flags)

    def test_skills_go_by_the_worlds_name_for_them(self):
        self.assertIn("[Alien Lore check:", self.g.run({"op": "skill_check", "skill": "xenolore"}))
        self.assertIn("Alien Lore 3", self.g.run(
            {"op": "skill_grow", "skill": "xenolore", "amount": 5}))

    def test_move_item_from_the_current_room(self):
        self.g.run({"op": "move_item", "item_id": "rope", "to_room": "a2", "from_room": "current"})
        self.assertEqual(self.g.items("a2"), ["Rope"])
        self.assertNotIn("Rope", self.g.items("a1"))

    def test_teleport_is_a_proper_arrival(self):
        self.g.run({"op": "teleport_player", "room_id": "b1"})
        self.assertEqual(self.g.player.bind_room, "b1")
        self.assertIn("Wolf lunges", self.g.run({"op": "teleport_player", "room_id": "a4"}))

    def test_room_that_sends_the_player_on(self):
        self.edit("a/rooms.toml", 'description = "Two."', """description = "Two."
on_enter = [{ op = "teleport_player", room_id = "c2" }]""")
        self.edit("b/rooms.toml", 'west = "a1"',
                  'west = { to = "a2", on_enter = [{ op = "set_flag", flag = "at_a2" }] }')
        self.g = Game(self.path)
        self.g.do("east")
        out = self.g.do("west")
        self.assertEqual(self.g.player.room_id, "c2")
        self.assertIn("Farther.", out)
        self.assertNotIn("at_a2", self.g.player.flags)

    def test_exit_script_that_takes_the_player_elsewhere(self):
        self.edit("a/rooms.toml", 'description = "Start."', """description = "Start."
on_exit = [{ op = "teleport_player", room_id = "c2" }]""")
        self.g = Game(self.path)
        self.g.do("east")
        self.assertEqual(self.g.player.room_id, "c2")


class Commands(LabCase):
    def test_alias_for_several_commands(self):
        self.g.do("alias grab get rope; get herb; get")
        self.g.do("grab potion")
        self.assertEqual([i["name"] for i in self.g.player.inventory], ["Rope", "Herb", "Potion"])

    def test_alias_named_after_a_command(self):
        self.g.do("alias get get rope; get")
        self.g.do("get herb")
        self.assertEqual([i["name"] for i in self.g.player.inventory], ["Rope", "Herb"])

    def test_no_drop_items_stay(self):
        self.g.give("charm")
        for command in ("drop charm", "sell charm"):
            self.assertIn("hold on to Charm", self.g.do(command))
        self.assertEqual([i["name"] for i in self.g.player.inventory], ["Charm"])

    def test_gear_help_has_slots_and_locks(self):
        text = self.g.do("help gear")
        self.assertIn("unlock", text)
        self.assertIn("cape", text)


class BrokenWorldFiles(LabCase):
    def start(self) -> str:
        self.g = Game(self.path)
        self.g.proc.on_session_start()
        return "\n".join(self.g.lines)

    def test_player_is_told_and_the_rest_works(self):
        self.write("a/quests/bad.toml", 'id = "x"\ntitle = Bad')
        self.edit("a/rooms.toml", 'exits = { down = "a2" }', 'exits = { down = "a2"')
        out = self.start()
        self.assertIn("World file a/rooms.toml, line 21: a bracket opened here is never closed", out)
        self.assertIn("Start.", out)
        self.assertEqual(self.g.npcs("a4"), ["wolf"])
        self.assertIn("a/quests/bad.toml, line 2: Bad is not a value", self.g.do("journal"))
        self.assertNotIn("World file", self.g.do("journal"))

    def test_missing_and_failing_scripts(self):
        self.assertEqual(self.g.run({"op": "run_script_file", "path": "no.toml"}), "")
        self.assertIn("World file no.toml is missing", self.g.do("look"))
        self.write("p.py", "def run(ctx):\n    ctx.nonsense()\n")
        self.edit("a/processes.toml", "interval = 100", 'interval = 1\nscript_py = "p.py"')
        self.start()
        self.assertIn("World file p.py failed: AttributeError", self.g.do("get rope"))
        self.assertNotIn("p.py", self.g.do("get herb"))


class Editor(unittest.TestCase):
    """The World Creation Tool keeps its own lists of ops and verbs, for its forms."""

    def setUp(self):
        self.page = (ROOT / "wct" / "wct.html").read_text(encoding="utf-8")

    def test_ops(self):
        block = self.page.split("const OP_SCHEMA = {")[1].split("\n    };")[0]
        forms = {name: set(re.findall(r"(?:key|branch): '(\w+)'", fields)) - {"then", "else"}
                 for name, fields in re.findall(r"^      '?(\w+)'?: \[(.*?)\],?$", block, re.M | re.S)}
        forms["comment"] = {"text"}     # has a form of its own
        self.assertEqual(forms, {name: set(keys) for name, keys in ATTRIBUTES.items()})

    def test_verbs(self):
        block = self.page.split("const BUILTIN_VERBS = new Set([")[1].split("]);")[0]
        self.assertEqual(set(re.findall(r"'(\w+)'", block)), set(VERBS) - set(DIRECTIONS))


    def test_map_directions(self):
        from engine.map_builder import DIR_DELTA, REVERSE_DIR
        block = self.page.split("const MAP_DIR_DELTA = {")[1].split("};")[0]
        self.assertEqual({d: (int(x), int(y)) for d, x, y in re.findall(r"(\w+): \[(-?\d), (-?\d)\]", block)},
                         DIR_DELTA)
        block = self.page.split("const MAP_REVERSE_DIR = {")[1].split("};")[0]
        self.assertEqual(dict(re.findall(r"(\w+): '(\w+)'", block)), REVERSE_DIR)


class Tools(LabCase):
    def test_ai_player_plays(self):
        from tools import ai_player
        commands = ["get rope", "east", "quit"]
        args = mock.Mock(out=self._tmp.name, turns=9, verbose=False, world=None)
        args.name, args.goal, args.model = "tess", "", ""
        with mock.patch("graph_common.pick_world", return_value=self.path), \
             mock.patch.object(ai_player, "call_claude", side_effect=commands), \
             mock.patch.object(ai_player.time, "sleep"), mock.patch("builtins.print"):
            ai_player.run_session(args)
        g = Game(self.path)
        self.assertEqual((g.player.room_id, [i["name"] for i in g.player.inventory]), ("b1", ["Rope"]))

    def test_dialogue_lines_with_conditions_can_be_shown(self):
        from tools.graph_common import line_texts
        self.assertEqual(line_texts({"lines": [{"text": "Hi.", "show_if": {"flag": "met"}}, "Yes?"]}),
                         ["[flag: met] Hi.", "Yes?"])

    def test_run_script_saves_what_the_script_did(self):
        from tools import run_script
        self.write("s.toml", '[[ops]]\nop = "set_flag"\nflag = "done"\n'
                             '[[ops]]\nop = "move_npc"\nnpc_id = "hermit"\nto_room = "a2"\n')
        self.g.player.active_style = "jab"
        self.g.do("save")
        command = ["run_script.py", str(self.path / "s.toml"), "--player", "tess", "--world", "lab"]
        with mock.patch.object(run_script, "_resolve_world", return_value=self.path), \
             mock.patch("sys.argv", command), mock.patch("builtins.print"):
            self.assertEqual(run_script.main(), 0)
        self.g = Game(self.path)
        self.assertIn("done", self.g.player.flags)
        self.assertEqual(self.g.player.active_style, "jab")
        self.assertEqual(self.g.npcs("a2"), ["hermit"])


class Parser(unittest.TestCase):
    def read(self, text: str):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "f.toml"
            path.write_text(text, encoding="utf-8")
            mistakes = []
            return load(path, mistakes), mistakes

    def test_values(self):
        data, mistakes = self.read(
            'a = -1\nb = 1.5\nc = [1, "x, y", { d = true }] # note\n"e f" = \'g"h\'\n'
            'i = {\n  j = 1, # why\n  k = [\n  ],\n}\nl = "# \\"m\\""\n')
        self.assertEqual(mistakes, [])
        self.assertEqual(data, {"a": -1, "b": 1.5, "c": [1, "x, y", {"d": True}], "e f": 'g"h',
                                "i": {"j": 1, "k": []}, "l": '# "m"'})

    def test_long_texts(self):
        data, mistakes = self.read('a = """\n  One "two"\n  three."""\nb = \'\'\'It\'s "so"\n\'\'\'\nc = ?')
        self.assertEqual(data, {"a": 'One "two" three.', "b": 'It\'s "so"'})
        self.assertEqual(mistakes, ["line 6: ? is not a value (text needs quotes)"])

    def test_nested_blocks(self):
        data, _ = self.read('[[i]]\n[[i.c]]\nv = 1\n[[i]]\n[[i.c]]\nv = 2\n[[i.c]]\nv = 3\n[t.u]\nv = 4')
        self.assertEqual(data, {"i": [{"c": [{"v": 1}]}, {"c": [{"v": 2}, {"v": 3}]}], "t": {"u": {"v": 4}}})

    def test_a_mistake_costs_one_line(self):
        for wrong, message in {
            "x = [1, 2": "a bracket opened here is never closed",
            "[[npc": "a bracket opened here is never closed",
            "x = yes": "yes is not a value (text needs quotes)",
            "x =": "there is nothing after the '='",
            "hello": "can't make sense of: hello",
        }.items():
            data, mistakes = self.read(f"[[room]]\na = 1\n{wrong}\n[[room]]\na = 2")
            self.assertEqual((data, mistakes), ({"room": [{"a": 1}, {"a": 2}]}, [f"line 3: {message}"]))

    def test_usable_text_is_kept(self):
        data, mistakes = self.read('a = "Yes," he said. "No."\nb = "Yes," he said.\nc = "x"')
        self.assertEqual(data, {"a": 'Yes," he said. "No.', "b": '"Yes," he said.', "c": "x"})
        self.assertEqual([m[:7] for m in mistakes], ["line 1:", "line 2:"])

    def test_a_missing_header_shows_as_a_repeated_key(self):
        data, mistakes = self.read('[[room]]\nid = "a"\nid = "b"')
        self.assertEqual(data, {"room": [{"id": "b"}]})
        self.assertIn("line 3: 'id' is given twice", mistakes[0])

    def test_saves_must_be_flawless(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "f.toml"
            path.write_text("a = 1\nb = ")
            with self.assertRaisesRegex(ValueError, "line 2"):
                load(path)


class Files(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.store = saves.FileStore(self.root / "players")

    def test_any_text_works_as_a_key(self):
        keys = ["x=", "a.b", "#1", "1", "[a]", "a]", "q'", 'k"q', "é", "{", "a,b", "true", "b\\", "'''", '"""', "npc:node"]
        data = {"name": "t", "aliases": {k: k for k in keys}, "log": [{"m": {k: 1 for k in keys}}], "after": {"x": 1}}
        dump(self.root / "k.toml", data)
        self.assertEqual(load(self.root / "k.toml"), data)

    def test_character_and_state_round_trip(self):
        self.store.write_character("Tess", {"name": "Tess", "hp": 5})
        self.store.write_state("Tess", "a", {"a1": {"items": []}})
        self.assertEqual(self.store.names(), ["tess"])
        self.assertEqual(self.store.read_character("TESS")["hp"], 5)
        self.assertEqual(self.store.read_state("tess", "a"), {"a1": {"items": []}})
        self.store.write_state("Tess", "a", {})
        self.assertFalse((self.root / "players/tess/zone_state/a.json").exists())
        self.assertEqual(list(self.root.rglob("*.tmp")), [])

    def test_crash_while_writing_keeps_the_old_save(self):
        self.store.write_character("t", {"name": "t", "hp": 5})
        with mock.patch("engine.saves.toml_dump", side_effect=lambda p, d: (p.write_text("na"), 1 / 0)):
            with self.assertRaises(ZeroDivisionError):
                self.store.write_character("t", {"name": "t", "hp": 6})
        self.assertEqual(self.store.read_character("t")["hp"], 5)

    def test_damaged_files(self):
        folder = self.root / "players/t/zone_state"
        folder.mkdir(parents=True)
        (folder / "a.json").write_text('{"a1": {"np')
        self.assertEqual(self.store.read_state("t", "a"), {})
        self.assertEqual(len(self.store.take_problems()), 1)
        self.assertEqual([f.name for f in folder.iterdir()], ["a.damaged.json"])
        (folder.parent / "player.toml").write_text("")
        with self.assertRaises(saves.SaveError):
            self.store.read_character("t")

    def test_slots(self):
        self.store.write_character("t", {"name": "t", "hp": 5})
        self.store.write_state("t", "a", {"x": 1})
        self.store.copy_to_slot("t", "one")
        self.store.write_character("t", {"name": "t", "hp": 9})
        self.store.write_state("t", "b", {"y": 1})
        self.assertTrue(self.store.copy_from_slot("t", "one"))
        self.assertEqual((self.store.read_character("t")["hp"], self.store.read_state("t", "b")), (5, {}))
        self.assertEqual((self.store.slots("t"), self.store.copy_from_slot("t", "two")), (["one"], False))

    def test_names_that_are_not_names(self):
        for name in ("", " ", "../x", "a/b", "a\\b", "..", ".x", "x.", "c:", "con", "NUL.txt", "a\nb", "x" * 41):
            self.assertTrue(saves.name_problem(name), repr(name))
            with self.assertRaises(saves.SaveError):
                self.store.write_character(name, {"name": name})
        for name in ("Tess", "Mary Ann", "O'Neil", "Zoë", "x-1_2"):
            self.assertEqual(saves.name_problem(name), "")


class Web(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from frontend.web_server import GameHandler, ThreadingHTTPServer
        cls.server = ThreadingHTTPServer(("localhost", 0), GameHandler)
        cls.port = cls.server.server_address[1]
        threading.Thread(target=cls.server.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.server.server_close()

    def ask(self, path, body=None, **headers) -> tuple:
        request = urllib.request.Request(f"http://localhost:{self.port}{path}", data=body, headers=headers)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        try:
            with opener.open(request, timeout=5) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def test_other_websites_are_refused(self):
        own = f"http://localhost:{self.port}"
        self.assertEqual(self.ask("/status")[0], 200)
        self.assertEqual(self.ask("/quit", b"{}", Origin=own)[0], 200)
        self.assertEqual(self.ask("/shutdown", b"{}", Origin="http://evil.example")[0], 403)
        self.assertEqual(self.ask("/status", Host="evil.example")[0], 403)

    def test_bad_logins_say_why(self):
        for body in (b'{"world_id": "first_world", "player_name": "../../x"}',
                     b'{"world_id": "../data", "player_name": "x"}'):
            status, text = self.ask("/login", body)
            self.assertIn('"ok": false', text)


class Maps(LabCase):
    """What `map` shows, and what it must not."""

    start = BrokenWorldFiles.start

    def see(self, *visited, at="a1") -> str:
        self.g.player.visited_rooms = {at, *visited}
        self.g.player.room_id = at
        return self.g.do("map")

    def picture(self, rooms: dict, width: int = 0) -> str:
        from engine.commands.mapping import draw
        from engine.map_builder import build_map_data
        return "\n".join(draw(build_map_data(rooms, current="a"), width)[0])

    def test_hidden_exits_stay_hidden(self):
        self.edit("a/rooms.toml", 'north = { to = "a2", locked = true, ',
                  'north = { to = "a2", show_if = { op = "has_flag", flag = "found" }, ')
        self.start()
        self.assertEqual(self.see().count("[ ? ]"), 3)      # b1, a4 and the legend
        self.assertNotIn("|", self.see("a2"))               # nor a line to a room known otherwise
        self.g.player.flags.add("found")
        self.assertEqual(self.see().count("[ ? ]"), 4)

    def test_stairs_and_other_zones(self):
        out = self.see()
        self.assertIn("[ @ ]v──[ ? ]", out)                 # stairs down; b1 is in the next zone
        self.assertIn("  x\n", out)                         # the locked door north
        self.assertIn("[ @ ]v──[B1 ]", self.see("b1"))      # its name once visited
        self.edit("b/rooms.toml", 'exits = { west = "a1", east = "c1" }', 'exits = { up = "a1", enter = "c1" }')
        self.start()
        out = self.see("a1", at="b1")
        self.assertIn("[ @ ]^", out)
        self.assertNotIn("[ ? ]", out)
        self.assertIn("Also from here: up to A1, enter (unexplored)", out)

    def test_locks_follow_the_game(self):
        self.assertIn("x=locked", self.see("a2"))
        self.g.world.set_exit_locked("a1", "north", False)
        self.g.world.set_exit_locked("a2", "south", False)
        self.assertNotIn("x=locked", self.see("a2"))

    def test_map_reads_no_files(self):
        self.see()
        with mock.patch.object(self.g.world.content, "read", side_effect=AssertionError("read a file")):
            self.assertIn("[ @ ]", self.see("b1"))

    def test_every_room_has_its_own_place(self):
        from engine.map_builder import layout
        places = layout({
            "a": {"coord": [0, 0], "exits": {"east": "b"}}, "b": {"coord": [0, 0]},     # the same place
            "c": {"coord": ["x", 0]}, "d": {"coord": "here"}, "e": {"coord": [1]},      # not a place
            "f": {"exits": {"enter": "g"}}, "g": {"exits": {"north": "h"}}, "h": {},    # reached by name only
        })
        self.assertEqual(len(set(places.values())), 8)
        self.assertEqual((places["a"], places["b"]), ((0, 0), (1, 0)))
        self.assertEqual(places["h"], (places["g"][0], places["g"][1] + 1))             # still together

    def test_lines(self):
        def room(*coord, **exits):
            return {"name": "Room", "coord": list(coord), "exits": exits}
        self.assertEqual(self.picture({"a": room(0, 0, east="b"), "b": room(2, 0)}), "[ @ ]─────────[ROO]")
        self.assertEqual(self.picture({"a": room(0, 1, southeast="d"), "b": room(1, 1, southwest="c"),
                                       "c": room(0, 0), "d": room(1, 0)}),
                         "[ @ ]  [ROO]\n      X\n[ROO]  [ROO]")
        # A room in the way: no line, rather than one that seems to lead there
        self.assertEqual(self.picture({"a": room(0, 0, east="c"), "b": room(1, 0), "c": room(2, 0)}),
                         "[ @ ]  [ROO]  [ROO]")
        self.assertEqual(self.picture({"a": room(0, 0, up="b"), "b": room(0, 2)}),
                         "[ROO]\n  :\n[ @ ]^")

    def test_wide_maps_show_the_part_around_you(self):
        from engine.commands.mapping import draw
        from engine.map_builder import build_map_data
        rooms = {f"r{i}": {"name": f"R{i}", "coord": [i, 0], "exits": {"east": f"r{i + 1}"}} for i in range(30)}
        for at, sides in ((0, "east"), (15, "west and east"), (29, "west")):
            lines, cut = draw(build_map_data(rooms, current=f"r{at}"), 60)
            self.assertLessEqual(len(lines[0]), 60)
            self.assertIn("[ @ ]", lines[0])
            self.assertEqual(cut, sides)
        self.assertEqual(draw(build_map_data(rooms), 0)[1], "")


class WebSession(LabCase):
    def test_the_map_never_answers_a_conversation(self):
        from frontend.web_server import GameSession
        session, seen = GameSession(self.path, "Webby"), []

        def until(kind, text=""):
            while True:
                event = session.output_queue.get(timeout=5)
                seen.append(event)
                if event["type"] == kind and text in str(event):
                    return event

        self.assertIn("[ @ ]", "".join(until("map")["lines"]))
        self.assertFalse([e for e in seen if e.get("tag") == "map"])   # not among the game's text
        session.send("look")
        session.send("map")
        until("msg", "[ @ ]")                       # a map the player types is
        session.send("east")
        self.assertIn("[ @ ]", "".join(until("map")["lines"]))
        self.assertIs(session.last_map, seen[-1])   # for a page that is refreshed
        session.quit()
        until("quit")

    def test_quit_in_a_conversation(self):
        from frontend.web_server import GameSession
        self.write("a/dialogues/shopkeep.toml", '[[node]]\nid = "root"\nline = "Yes?"\n'
                   '[[response]]\nnode = "root"\ntext = "Go on."\nnext = "root"\n')
        session = GameSession(self.path, "Webby")
        session.send("talk banker")
        while session.output_queue.get(timeout=5)["type"] != "prompt":
            pass
        session.quit()
        session._thread.join(timeout=5)
        self.assertFalse(session.alive)
        self.assertTrue(saves.store.exists("Webby"))


class ScriptFilesInTools(unittest.TestCase):
    """tools/validate.py and tools/critical_path.py must look inside script files, as the engine does."""
    FILES = {
        "config.toml": 'world_name = "T"',
        "z/rooms.toml": """
[[room]]
id = "r"
name = "R"
description = "R."
start = true
on_enter = [ { op = "if_flag", flag = "f", else = [ { op = "run_script_file", path = "scripts/one.toml" } ] } ]
""",
        "z/quests/q.toml": 'id = "q"\ntitle = "Q"\n[[step]]\nindex = 1\nobjective = "Go."',
        "scripts/one.toml": 'ops = [ { op = "run_script_file", path = "scripts/two.toml" } ]',
        "scripts/two.toml": """
ops = [
  { op = "advance_quest", quest_id = "q", step = 1 },
  { op = "run_script_file", path = "scripts/one.toml" },
  { op = "run_script_file", path = "scripts/gone.toml" },
  { op = "no_such_op" },
]
""",
    }

    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.world = Path(folder.name) / "data" / "t"
        for name, text in self.FILES.items():
            path = self.world / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(text, encoding="utf-8")

    def test_validate_follows_script_files(self):
        from tools import validate
        with mock.patch.multiple(validate, DATA_DIR=self.world.parent, _CURRENT_WORLD=self.world,
                                 errors=[], warnings=[], _mistakes_told=set()):
            self.assertEqual(validate._collect_all_quest_ops(), {"q": {1}})
            validate.validate_script_ops()
            found = " ".join(validate.errors)
        self.assertIn("can't find 'scripts/gone.toml'", found)
        self.assertIn("unknown script op 'no_such_op'", found)

    def test_validate_checks_coords(self):
        from tools import validate
        room = '[[room]]\nid = "%s"\nname = "R"\ndescription = "R."\ncoord = %s\n'
        for name, text in {"y/rooms.toml": room % ("a", "[0, 1]") + room % ("b", "[0, 1]") + room % ("c", '["x", 1]'),
                           "x/rooms.toml": room % ("d", "[0, 1]")}.items():
            (self.world / name).parent.mkdir()
            (self.world / name).write_text(text, encoding="utf-8")
        with mock.patch.multiple(validate, DATA_DIR=self.world.parent, _CURRENT_WORLD=self.world,
                                 errors=[], warnings=[], _mistakes_told=set()):
            validate.validate_coords()
            self.assertEqual(len(validate.errors), 2, validate.errors)   # another zone may use the same place

    def test_critical_path_follows_script_files(self):
        from tools.critical_path import CriticalPathAnalyzer
        analyzer = CriticalPathAnalyzer(self.world)
        analyzer._load_all()
        analyzer._open_script_files()
        analyzer._build_quest_triggers()
        self.assertIn(("q", 1), analyzer.quest_triggers)


if __name__ == "__main__":
    unittest.main()
