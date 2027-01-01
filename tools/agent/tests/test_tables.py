"""What is known from the game's own data and from tables."""
import unittest

from pilot.tables import edible, vitamin_table

from .fake import Game, pilot


class Tables(unittest.TestCase):
    def test_food(self):
        self.assertTrue(edible("2 x boiled egg (fresh)"))
        self.assertFalse(edible("hammer"))

    def test_vitamins(self):
        self.assertGreater(vitamin_table()["orange"]["vitamin c"], .1)

    def test_what_is_short_weighs_more(self):
        p = pilot(Game())
        self.assertEqual(0, p.kitchen.wholesome("orange"))
        p.kitchen.diet = {"vitamin c": 10}
        self.assertGreater(p.kitchen.wholesome("orange"), 5)

    def test_a_watch_is_no_gun(self):
        g = Game()
        p = pilot(g)
        lines = ["wristwatch [100/100 rounds]: 100 x battery", "Glock 19 [5/15 rounds]: 5 x 9x19mm"]
        p.game.ask = lambda line: {"inventory": lines}
        self.assertEqual([(5, "Glock 19")], [(n, name.strip()) for n, name in p.guns.at_hand()])
