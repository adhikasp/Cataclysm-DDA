"""Wood, water and meals at home."""
import unittest

from .fake import Game, pilot

MAKING = "in progress clean water"


class Household(unittest.TestCase):
    def setUp(self):
        self.game = Game(outside=True)
        self.pilot = pilot(self.game)

    def trees(self, *at):
        """Young trees, listed only when they are asked for by name; what smashing does to them, the test says."""
        self.standing = set(at)
        answer = Game.__call__

        def call(line):
            r = answer(self.game, line)
            if line.startswith("look") and line.endswith("young tree"):
                x, y = self.game.s["pos"][:2]
                r["features"] = [{"dx": a - x, "dy": b - y, "name": "young tree"} for a, b in self.standing]
            return r
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.work.undisturbed = lambda line, **_more: call(line)

    def test_a_young_tree_is_cut_first(self):
        self.trees((105, 100), (110, 100))
        self.pilot.crafts.smash_on = lambda tile, name: self.standing.discard(tuple(map(int, tile[1:].split(","))))
        self.assertTrue(self.pilot.fire.firewood())
        self.assertEqual({(110, 100)}, self.standing)

    def test_one_that_holds_is_left_for_the_next(self):
        self.trees((105, 100), (110, 100))
        self.pilot.crafts.smash_on = lambda tile, name: tile == "@110,100" and self.standing.discard((110, 100))
        self.assertTrue(self.pilot.fire.cut_tree())
        self.assertEqual({(105, 100)}, self.standing)
        self.assertIn((105, 100), self.pilot.combat.holds)

    def test_no_tree_with_somebody_about_or_in_the_dark(self):
        self.trees((105, 100))
        self.game.enemy(dx=15, dy=0, dist=15)
        self.assertFalse(self.pilot.fire.cut_tree())
        self.game.quiet()
        self.game.s["light"] = "dark"
        self.assertFalse(self.pilot.fire.cut_tree())

    def crafting(self, lying, after):
        """A floor with that many half done ones, and how many after the first work on it."""
        self.lying, lines = lying, []

        def ask(line):
            lines.append(line)
            if line.startswith("make"):
                self.lying = after
            things = [{"dx": 0, "dy": 0, "names": [MAKING] * self.lying}] if line.startswith("look") else []
            return self.game.reply(items=things)
        self.pilot.game.ask = self.pilot.game.do = self.pilot.game.state = lambda line="state": ask(line)
        self.pilot.work.undisturbed = lambda line, **_more: lines.append(line)
        return lines

    def test_half_boiled_water_is_not_taken_up_without_a_fire(self):
        lines = self.crafting(1, 1)
        self.assertTrue(self.pilot.crafts.make("1 clean water", fresh=True))
        self.assertIn("make 1 clean water", lines)
        self.assertNotIn(f"use {MAKING}", lines)

    def test_anything_else_half_done_is_gone_on_with(self):
        lines = self.crafting(1, 1)
        self.assertFalse(self.pilot.crafts.make("1 clean water"))
        self.assertIn(f"use {MAKING}", lines)
        self.assertNotIn("make 1 clean water", lines)

    def ground(self, *things):
        """What lies about: [(x, y), [names]]; taking, dropping and finishing a batch change it."""
        self.things, self.held, lines = {at: list(names) for at, names in things}, [], []

        def call(line):
            lines.append(line)
            x, y = self.game.s["pos"][:2]
            word, _, rest = line.partition(" ")
            if word == "goto":
                x, y = map(int, rest.split()[0].lstrip("@").split(","))
                self.game.s["pos"] = [x, y, self.game.s["pos"][2]]
            elif word == "take":
                self.held += self.things.pop(tuple(map(int, rest.split()[0].lstrip("@").split(","))), [])
            elif word == "drop":
                self.things.setdefault((x, y), []).extend(self.held)
                self.held = []
            elif word == "use":
                self.things[x, y].remove(rest)
            reach = int(rest.split()[0]) if word == "look" else 0
            return self.game.reply(center=self.game.s["pos"], inventory=list(self.held), items=[
                {"dx": a - x, "dy": b - y, "names": list(n)} for (a, b), n in self.things.items() if n and max(abs(a - x), abs(b - y)) <= reach])
        self.pilot.game.ask = self.pilot.game.do = call
        self.pilot.work.undisturbed = lambda line, *_a, **_more: call(line) and True
        return lines

    def test_what_is_boiled_through_is_poured_out_without_a_fire(self):
        x, y = self.game.s["pos"][:2]
        lines = self.ground([(x, y), [f"{MAKING} (100%)", f"{MAKING} (30%)", f"{MAKING} (100%)", "gallon jug"]])
        self.pilot.water.pour_out()
        self.assertEqual(2, lines.count(f"use {MAKING} (100%)"))
        self.assertEqual(1, self.pilot.water.half_boiled())

    def test_it_waits_while_there_is_no_empty_bottle(self):
        x, y = self.game.s["pos"][:2]
        lines = self.ground([(x, y), [f"{MAKING} (100%)", "gallon jug > 1.75L water"]])
        self.pilot.water.pour_out()
        self.assertNotIn(f"use {MAKING} (100%)", lines)

    def test_the_pot_is_fetched_to_the_fire(self):
        x, y, z = self.game.s["pos"]
        self.ground([(x - 3, y), ["medium tin can"]])
        self.pilot.notes.seen = {f"{x - 3},{y},{z}": ["medium tin can"]}
        self.pilot.kitchen.bring_pot()
        self.assertEqual([x, y, z], list(self.game.s["pos"]))
        self.assertEqual(["medium tin can"], self.things[x, y])

    def test_who_ate_little_eats_without_hunger(self):
        self.pilot.kitchen.food_left = lambda: 5
        self.pilot.notes.trips["kcal"] = {"9": 2500, "10": 300, "11": 200}
        self.assertTrue(self.pilot.body.lean(self.game.reply()))
        self.pilot.kitchen.food_left = lambda: 2
        self.assertFalse(self.pilot.body.lean(self.game.reply()))
        self.pilot.kitchen.food_left = lambda: 5
        self.pilot.notes.trips["kcal"] = {"10": 2500, "11": 2300}
        self.assertFalse(self.pilot.body.lean(self.game.reply()))
