"""Aug 3, death No. 8: three times back to the shop window the dead stood behind, and back once more for the pack with the rifle."""
import unittest

from pilot.fight import Fight
from pilot.game import Stop

from .fake import ZOMBIE, Game, pilot


class Shop(Game):
    """A bookcase beside him and a corner he has not seen."""
    def __call__(self, line):
        r = super().__call__(line)
        if line.startswith("look"):
            x, y = self.s["pos"][:2]
            return {**r, "features": [{"dx": 201 - x, "dy": 200 - y, "name": "bookcase"}], "unexplored": [{"dx": 210 - x, "dy": 200 - y}]}
        return r


class DrivenOff(unittest.TestCase):
    def setUp(self):
        self.g = Shop(pos=[200, 200, 0])
        self.p = pilot(self.g)
        self.p.guard.off = 1
        self.p.gear.lighten = lambda: self.down.append(1) or []
        self.down = []

    def fled(self, stance="leave", said=()):
        fight = Fight(self.p.combat, 20)
        fight.seen_at, fight.moves = [("skeletal zombie", 208, 200)], ["run_away"]
        fight.news = lambda: list(said)
        self.p.combat.facing = {"names": "", "odds": 5, "hp": 0, "at": self.p.sky.hours(self.g.reply()), "stance": stance}
        self.p.combat.got_away(fight)
        return fight

    def test_an_empty_bookcase_is_opened_once(self):
        self.p.notes.seen["201,200,0"] = []
        self.p.looting.search_in(24, "", True)
        self.assertTrue(any(a.startswith("goto @210,200") for a in self.g.asked))
        self.assertLess(sum(a.startswith("look") for a in self.g.asked), 20)

    def test_the_search_ends_when_he_was_driven_off(self):
        self.g.enemy(dist=8, dx=8, name="skeletal zombie")
        self.p.combat.fight = lambda *_a: (self.g.quiet(), self.fled())
        with self.assertRaises(Stop) as stop:
            self.p.looting.search_in(24, "", True)
        self.assertIn("skeletal zombie", str(stop.exception))
        self.assertFalse([a for a in self.g.asked if a.startswith("goto")])

    def test_it_ends_when_the_flight_led_home(self):
        """Aug 9: two dozen steps home with four behind him, then through his own store as if it were the strange house."""
        self.g.enemy(dist=8, dx=8, name="zombie")
        self.p.combat.fight = lambda *_a: (self.g.quiet(), self.g.s.update(pos=[101, 100, 0]))
        self.p.notes.seen["101,101,0"] = ["cooked lentils"]
        with self.assertRaises(Stop) as stop:
            self.p.looting.search_in(24, "", True)
        self.assertIn("led home", str(stop.exception))
        self.assertFalse([a for a in self.g.asked if a.startswith("take")])

    def test_a_bag_with_water_in_it_stays_where_it_is(self):
        bag = {"category": "UILIST", "menu": {"title": "Can't stash shopping bag > clean water while it's not empty", "entries": ["> 0: Wield", "1: Spill"]}}
        ask, self.p.game.ask = self.p.game.ask, lambda line, *a, **k: {**self.g.reply(), **bag} if line.startswith("take") else ask(line, *a, **k)
        r = self.p.game.do("take @201,200 shopping bag")
        self.assertFalse(r["ok"])
        self.assertIn("not empty: shopping bag", r["error"])

    def test_it_goes_on_when_they_are_dead_or_were_fought(self):
        for stance, said in (("leave", ["The skeletal zombie dies!"]), ("fight", ())):
            self.p.combat.fled = None
            self.fled(stance, said)
            self.assertIsNone(self.p.combat.fled)

    def test_nothing_is_sought_where_they_lurk(self):
        self.fled()
        self.p.looting.search_in(24, "", True)
        self.assertFalse([a for a in self.g.asked if a.startswith("goto @2")])

    def test_the_bags_are_not_fetched_from_beside_them(self):
        self.fled()
        self.p.loose.fetch(["assault pack"], [205, 200, 0])
        self.assertFalse([a for a in self.g.asked if a.startswith("goto")])
        self.g.minutes += 60  # by then they have gone their way
        self.p.loose.fetch(["assault pack"], [205, 200, 0])
        self.assertTrue([a for a in self.g.asked if a.startswith("goto @205,200")])

    def test_the_bags_stay_on_before_those_he_leaves(self):
        for odds, stance, dropped in ((5, "fight", 0), (.3, "leave", 0), (.3, "fight", 1)):
            self.down.clear()
            self.g.s["creatures"] = [{**ZOMBIE, "dist": 6, "dx": 6}]
            self.p.foes.odds = lambda *_a, **_k: odds
            self.p.combat.facing = {"names": "", "odds": odds, "hp": 0, "at": self.p.sky.hours(self.g.reply()), "stance": stance}
            Fight(self.p.combat, 20).look()
            self.assertEqual(dropped, len(self.down), (odds, stance))
