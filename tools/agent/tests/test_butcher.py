"""Game is cut up where there is light for it."""
import re
import unittest

from tests.fake import Game, pilot

STORE, WINDOW = [100, 100, -1], [104, 96, 0]


class Cellar(Game):
    """Two birds in a black cellar; upstairs there is a window, by day."""

    def __init__(self, day=True):
        super().__init__(pos=list(STORE), light="very dark")
        self.day, self.birds, self.at, self.hauled = day, ["pulped corpse of a gray chick", "corpse of a gray chick (fresh)"], list(STORE), False

    def __call__(self, line):
        r = super().__call__(line)
        if line.startswith("haul"):
            self.hauled = line != "haul"
        if line == "look 1 corpse of a":
            here = self.birds and self.s["pos"] == self.at
            return {"ok": True, "center": self.s["pos"], "items": [{"dx": 0, "dy": 0, "names": [", ".join(self.birds)]}] if here else []}
        if line == "pick gray chick":
            dark = self.s["light"] == "very dark"
            return {**r, "menu": {"entries": ["> 0: Quick butchery  | 27 minutes", "1: Full butchery  | 2 hours"] if not dark else
                                  ["0: Quick butchery  | can't see!  (disabled)", "> 6: Dismember corpse  | 1 minute"]}}
        if line == "pick Quick butchery":
            self.birds.pop()
        return r


def cook(game):
    p = pilot(game)
    p.notes.trips["home_tile"] = STORE
    p.notes.base_tile = p.notes.store_tile = lambda: STORE

    def go(to, light):
        game.s.update(pos=list(to), light=light)
        if game.hauled:
            game.at = list(to)
        return light != "very dark"
    p.house.bright_spot = lambda: go(WINDOW, "bright") if game.day else False
    p.notes.at_base = lambda: go(STORE, "very dark") if game.s["pos"] != STORE else False
    p.kitchen.butcher()
    return game


class Butcher(unittest.TestCase):
    def test_from_the_black_cellar_up_to_the_window_and_back_with_the_meat(self):
        game = cook(Cellar())
        self.assertEqual(game.birds, [])
        self.assertEqual(game.s["pos"], STORE)
        self.assertTrue(any(re.match("haul .*meat", a) for a in game.asked))

    def test_by_night_the_birds_stay_where_they_are(self):
        game = cook(Cellar(day=False))
        self.assertEqual((len(game.birds), game.at), (2, STORE))
        self.assertNotIn("act butcher", game.asked)

    def test_most_of_the_meat_unless_it_takes_all_day(self):
        def way(quick, full):
            return pilot(Game()).kitchen.way_to_cut({"menu": {"entries": [f"> 0: Quick butchery  | {quick}", f"1: Full butchery 74% complete  | {full}"]}})
        self.assertEqual(way("5 minutes", "25 minutes"), "Full butchery")
        self.assertEqual(way("27 minutes", "2 hours"), "Quick butchery")
        self.assertIsNone(way("3 hours", "9 hours"))
        self.assertIsNone(way("can't see!  (disabled)", "can't see!  (disabled)"))
