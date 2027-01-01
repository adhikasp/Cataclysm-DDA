"""The way on the large map: around a town, if the land beside it is open."""
import unittest

from .fake import Game, pilot


class Detour(unittest.TestCase):
    def way(self, built, goal=(0, -12), said=None):
        p = pilot(Game(pos=[12, 12, 0]))
        rows = ["." * 31 for _ in range(31)]
        route = [[0, -n] for n in range(1, abs(goal[1]) + 1)]
        usual = p.game.do
        p.game.do = lambda line, *a, **k: {"ok": True, "overmap": rows, "places": [["house", x, y] for x, y in built]} if line.startswith("overmap") else \
            {"ok": True, "route": route} if line.startswith("route") else usual(line, *a, **k)
        p.sky.hours = lambda *_a: 100.
        p.notes.trips.update(hazards=[], fences=None, said=said or {})
        return p.walking.past_fences(goal)

    def test_open_land_is_the_games_own_way(self):
        self.assertIsNone(self.way([]))

    def test_a_town_between_is_walked_around(self):
        self.assertIn(self.way([(x, y) for x in (-1, 0, 1) for y in range(-9, -3)]), ("1 0", "-1 0", "0 -1"))

    def test_a_house_by_the_way_is_no_town(self):
        self.assertIsNone(self.way([(1, -5)]))

    def test_a_place_to_avoid_is_walked_around_long_after(self):
        self.assertIn(self.way([], said={"0,-5": ["avoid", "a crowd"]}), ("1 0", "-1 0", "0 -1"))
        self.assertIsNone(self.way([], said={"0,-5": ["fine", "empty"]}))


if __name__ == "__main__":
    unittest.main()
