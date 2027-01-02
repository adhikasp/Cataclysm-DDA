"""Famished and parched at once: one glass of water and the game no longer calls him hungry, so he went without the meal."""
import unittest

from tests.fake import Game, pilot


class Meals(unittest.TestCase):
    def setUp(self):
        self.game = Game(hunger="Famished", thirst="Dehydrated")
        self.p = pilot(self.game)
        self.had, self.food, self.water = [], 9, 9
        self.p.notes.at_base = lambda: True
        self.p.kitchen.consume = self.consume
        self.p.body.bandages = lambda n: None

    def consume(self, drink):
        self.p.kitchen.too_full = len(self.had) >= 6  # a stomach holds six
        if self.p.kitchen.too_full or not (self.water if drink else self.food):
            return None
        self.water, self.food = self.water - drink, self.food - (not drink)
        self.had.append("water" if drink else "food")
        self.game.s["hunger"] = ""  # one glass does that in the real game
        return self.had[-1]

    def test_eats_and_drinks_by_turns(self):
        for meal in (self.p.kitchen.eat_up, self.p.body.meet_needs):
            with self.subTest(meal.__name__):
                self.had.clear()
                self.game.s["hunger"] = "Famished"
                meal()
                self.assertEqual(self.had, ["water", "food"] * 3)

    def test_drinks_on_when_there_is_no_food(self):
        self.food = 0
        self.p.kitchen.eat_up()
        self.assertEqual(self.had, ["water"] * 6)

    def test_does_not_drink_without_thirst(self):
        self.game.s["thirst"] = ""
        self.food = 2
        self.p.kitchen.eat_up()
        self.assertEqual(self.had, ["food"] * 2)


class Choice(unittest.TestCase):
    def menu(self, *found, hunger="Famished", thirst="Thirsty"):
        game = Game(hunger=hunger, thirst=thirst, morale=10)
        p = pilot(game)
        p.kitchen.pantry = lambda: (list(found), 0, {"category": "INVENTORY"})
        self.took = []
        p.game.choose = lambda name, r, take=False: self.took.append(name) or False
        return p.kitchen

    def test_bitter_acorns_come_last(self):
        acorns, nuts = ("18lbs of acorns", 85, -5, -20, False), ("28 handfuls of ground nuts", 21, 0, 0, False)
        self.menu(acorns, nuts).consume(False)
        self.assertEqual(["nuts" in t for t in self.took], [True, False])
        self.menu(acorns).consume(False)
        self.assertIn("acorns", self.took[0])

    def test_raw_water_is_still_drunk_when_there_is_no_other(self):
        self.menu(("water (10L)", 0, 50, 0, False)).consume(True)
        self.assertIn("water", self.took[0])

    def test_raw_eggs_when_dried_out_with_nothing_to_drink(self):
        eggs, acorns = ("7 skink eggs", 3, 4, -8, True), ("18lbs of acorns", 85, -5, -20, False)
        k = self.menu(acorns, eggs)
        self.assertIsNone(k.consume(True))
        self.assertEqual(self.took, [])  # merely thirsty: the eggs are for cooking
        k = self.menu(acorns, eggs, hunger="Peckish", thirst="Dehydrated")
        k.consume(True)
        k.consume(False)
        self.assertEqual(["eggs" in t for t in self.took], [True])  # and no acorns on top of it
        self.menu(eggs, ("water (1L)", 0, 50, 0, False), thirst="Dehydrated").consume(True)
        self.assertIn("water", self.took[0])

    def test_what_the_game_warns_of_does_not_end_the_meal(self):
        k = self.menu(("honeydew", 67, 4, 2, False), ("2 chicory roots", 32, 0, -8, True), ("28 handfuls of ground nuts", 21, 0, -3, True))
        k.game.choose = lambda name, r, take=False: self.took.append(name) or True
        k.game.state = lambda now={**k.game.state()}: now
        k.game.ask = lambda line: {"ok": True, "category": "INVENTORY"}

        def eat(line, other="stop"):
            if "honeydew" in self.took[-1]:
                return False
            k.game.messages.append("You eat your food.")
            return True
        k.work.activity = eat
        self.assertIn("nuts", k.consume(False))
