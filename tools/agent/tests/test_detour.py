"""The way on the large map: around a town, if the land beside it is open."""
import unittest

from .fake import Game, pilot


class Detour(unittest.TestCase):
    def way(self, built, goal=(0, -12), said=None, route=None, hour=12):
        p = self.p = pilot(Game(pos=[12, 12, 0]))
        rows = ["." * 31 for _ in range(31)]
        route = route or [[0, -n] for n in range(1, abs(goal[1]) + 1)]
        usual = p.game.do
        p.game.do = lambda line, *a, **k: {"ok": True, "overmap": rows, "places": [["house", x, y] for x, y in built]} if line.startswith("overmap") else \
            {"ok": True, "route": route} if line.startswith("route") else usual(line, *a, **k)
        p.sky.hours = lambda *_a: 100.
        p.sky.clock = lambda *_a: hour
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

    def test_not_four_times_around_when_the_door_is_near(self):
        """Home lay five map tiles south, one marked place between: the game's own way was 22 tiles through the unknown, and he walked it."""
        around = [[-n, 0] for n in range(1, 9)] + [[-8, n] for n in range(1, 6)] + [[n, 5] for n in range(-7, 1)]
        self.assertIsNotNone(self.way([], (0, 5), {"0,3": ["avoid", "a crowd"]}, around, hour=1))
        self.assertLessEqual(len(self.p.walking.detour) - 1, 9)
        self.assertIsNone(self.way([], (0, 5), route=[[0, n] for n in range(1, 6)], hour=1))


if __name__ == "__main__":
    unittest.main()
