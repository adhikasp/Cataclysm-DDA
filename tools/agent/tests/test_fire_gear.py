"""What is made at the fire outside, and what stays in the woods."""
import unittest

from .fake import Game, pilot

SPEAR = "fire-hardened wooden spear"
NO_FIRE = "These tools are missing: nearby fire or torch"


class AtTheFire(unittest.TestCase):
    def setUp(self):
        self.game = Game(pos=[500, 500, 0])
        self.p = pilot(self.game)
        self.p.notes.trips["hearth"] = [501, 500, 0]
        self.p.gear.to_fire = lambda _at: True
        self.p.notes.at_base = lambda: True
        self.p.fire.fuel = lambda *_a, **_k: {(500, 500): {"long stick": 9}}

    def offered(self, missing):
        gear = {SPEAR: {"what": "a weapon, damage per second 8.6", "missing": missing}}
        self.p.game.ask = lambda _line: {"gear": gear}
        return list(self.p.gear.by_fire({"weather": "Clear"}, gear))

    def test_only_the_fire_is_missing(self):
        self.assertEqual([SPEAR], self.offered(NO_FIRE))

    def test_something_else_is_missing_too(self):
        self.assertEqual([], self.offered(NO_FIRE + " These components are missing: 1 long stick"))

    def test_not_in_the_rain_and_not_without_wood(self):
        gear = {SPEAR: {"what": "a weapon", "missing": NO_FIRE}}
        self.assertEqual({}, self.p.gear.by_fire({"weather": "Light rain"}, gear))
        self.p.fire.fuel = lambda *_a, **_k: {}
        self.assertEqual({}, self.p.gear.by_fire({"weather": "Clear"}, gear))


class Acorns(unittest.TestCase):
    def left(self, level, home):
        game = Game(pos=[500, 500, 0])
        game.s["skills"] = {"food handling": level}
        p = pilot(game)
        p.inventory.at_home = lambda _what: home
        return p.wilds.worth_taking(["3 x handfuls of acorns", "handful of huckleberries"])

    def test_no_poisonous_berries_and_a_pot_before_all_else_while_there_is_none(self):
        """Jul 31: 76 elderberries lay at home, toxic raw, and there was nothing to cook them in."""
        p = pilot(Game())
        for pots in (0, 1):
            p.inventory.at_home = lambda pattern: pots if pattern == p.kitchen.COOKS else 0
            took = p.wilds.worth_taking(["2 x handfuls of elderberries", "handful of huckleberries"])
            self.assertEqual(2 if pots else 1, len(took))
            self.assertEqual(not pots, p.inventory.worth("cast-iron frying pan") >= p.inventory.FINE)
            self.assertLess(p.inventory.worth("flower pot"), p.inventory.FINE)

    def test_they_stay_where_they_lie(self):
        self.assertEqual(["handful of huckleberries"], self.left(2, 300))

    def test_unless_he_can_cook_them_or_has_few(self):
        self.assertEqual(2, len(self.left(3, 300)))
        self.assertEqual(2, len(self.left(2, 0)))


class Bags(unittest.TestCase):
    """Jul 31: the first stalk of a cattail, 60 cm long, fitted in no bag, and he went home from a bank full of roots."""

    def full(self, free):
        p = pilot(Game())
        p.inventory.things = lambda: ([], 0, free)
        p.gear.full_bags = True
        return p.wilds.bags_full()

    def test_one_long_thing_does_not_fill_them(self):
        self.assertFalse(self.full(8.5))
        self.assertTrue(self.full(.2))

    def test_the_stalks_stay_and_the_roots_come_along(self):
        self.assertEqual(["cattail rhizome"], pilot(Game()).wilds.worth_taking(["3 x cattail stalk", "cattail rhizome"]))


if __name__ == "__main__":
    unittest.main()
