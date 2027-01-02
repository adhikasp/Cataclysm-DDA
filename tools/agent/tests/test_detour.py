"""The way on the large map: around a town, if the land beside it is open."""
import unittest

from .fake import Game, pilot


class Detour(unittest.TestCase):
    def way(self, built, goal=(0, -12), said=None, route=None, hour=12, name="house"):
        p = self.p = pilot(Game(pos=[12, 12, 0]))
        rows = ["." * 31 for _ in range(31)]
        route = route or [[0, -n] for n in range(1, abs(goal[1]) + 1)]
        usual = p.game.do
        p.game.do = lambda line, *a, **k: {"ok": True, "overmap": rows, "places": [[name, x, y] for x, y in built]} if line.startswith("overmap") else \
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

    def test_a_swamp_is_walked_around(self):
        """Giant dragonflies over the swamp outfly everyone: one held a survivor until its three friends were there."""
        self.assertIn(self.way([(0, y) for y in range(-9, -3)], name="swamp"), ("1 0", "-1 0", "0 -1"))
        self.assertIsNone(self.way([(2, -5), (0, -5)], name="swamp"))

    def test_no_way_leads_through_a_river(self):
        """Around the dead of a town a survivor was sent into the deep river beside it, four times, and the trip was over."""
        town, river = [(x, y) for x in (-1, 0, 1, 2) for y in range(-9, -3)], [(x, -2) for x in range(-15, 5)]
        goal = (0, -12)
        self.way(town)
        usual = self.p.game.do

        def do(line, *a, **k):
            r = usual(line, *a, **k)
            return {**r, "places": r["places"] + [["river", x, y] for x, y in river]} if line.startswith("overmap") else r
        self.p.game.do = do
        self.p.walking.detour = []
        self.p.walking.past_fences(goal)
        self.assertTrue(self.p.walking.detour)
        self.assertFalse(set(self.p.walking.detour) & set(river))

    def test_the_next_wood_is_no_swamp(self):
        p = pilot(Game(pos=[12, 12, 0]))
        usual = p.game.do
        places = [["swamp", 1, 0]]
        p.game.do = lambda line, *a, **k: {"ok": True, "overmap": [".....", ".....", "..@F.", "..F..", "....."], "places": places} \
            if line.startswith("overmap") else usual(line, *a, **k)
        p.notes.trips.update(hazards=[], foraged={}, said={})
        self.assertEqual(p.fire.next_wood([[0, 0]]), [0, 1])
        places.append(["swamp", 0, 1])
        self.assertIsNone(p.fire.next_wood([[0, 0]]))

    def test_a_swamp_is_not_offered_as_a_wood(self):
        """On the map it has the letter of a wood, and "the forest, nothing dangerous is known" was a swamp with four dragonflies."""
        p = pilot(Game(pos=[12, 12, 0]))
        rows = ["." * 31 for _ in range(31)]
        rows[13] = "." * 15 + "F" + "." * 15  # two north: the swamp
        rows[15] = "." * 22 + "F" + "." * 8  # seven east: a wood
        usual = p.game.do

        def do(line, *a, **k):
            if line.startswith("overmap"):
                return {"ok": True, "overmap": rows, "places": [["swamp", 0, -2]]}
            if line.startswith("route"):
                dx, dy = map(int, line.split()[1:3])
                return {"ok": True, "route": [[n, 0] for n in range(1, dx + 1)] + [[dx, -n] for n in range(1, -dy + 1)]}
            return usual(line, *a, **k)
        p.game.do = do
        p.notes.trips.update(hazards=[], foraged={}, said={})
        offers = [text for text, _ in p.wilds.wild_places()]
        self.assertEqual(len(offers), 2)
        self.assertEqual([("swamp" in t, "forest" in t) for t in sorted(offers, key=lambda t: "swamp" in t)], [(False, True), (True, False)])
        self.assertIn("giant insects", next(t for t in offers if "swamp" in t))

    def test_through_the_gap_in_a_fence(self):
        """The pond of a ranch was given up as fenced off, with thirty steps away a stretch of the fence lying on the ground."""
        p = pilot(Game(pos=[36, 12, 0]))
        s, usual, went, gap = {**p.game.state(), "map_radius": [20, 14], "map": ["." * 41 for _ in range(29)]}, p.game.do, [], 24
        p.game.state = lambda: dict(s)

        def do(line, *a, **k):
            if line.startswith("route"):
                return {"ok": True, "route": []}  # a mark lies beside it
            if line.startswith("goto @"):
                x, y = [int(n) for n in line[6:].split(",")]
                if x < 30 and abs(s["pos"][1] - gap) > 5:
                    return {"ok": False, "error": "You can't travel there."}
                went.append([x, y])
                s["pos"] = [x, y, 0]
                return {"ok": True}
            return usual(line, *a, **k)
        p.game.do, tried = do, []
        self.assertTrue(p.walking.by_gap("-1 0", tried))
        self.assertEqual(went, [[36, 24], [21, 24]])
        s["pos"] = [36, 12, 0]
        self.assertFalse(p.walking.by_gap("-1 0", tried * 3))  # enough of it
        gap = 999
        self.assertFalse(p.walking.by_gap("-1 0", []))

    def test_a_fence_beside_a_marked_place_is_noted(self):
        """Every way to the pond led past a mark: no way was given, so the wire before him was not noted and no other side looked for."""
        p = pilot(Game(pos=[12, 36, 0]))
        usual, p.notes.trips["fences"] = p.game.do, {"edges": [], "areas": {}}
        p.game.do = lambda line, *a, **k: {"ok": True, "route": []} if line.startswith("route") else \
            {"ok": True, "places": []} if line.startswith("overmap") else usual(line, *a, **k)
        self.assertTrue(p.walking.fenced("0 -1"))
        self.assertEqual([[[0, 0], [0, 1]]], [e[:2] for e in p.notes.trips["fences"]["edges"]])
        self.assertFalse(p.walking.fenced("0 -1"))  # known by now

    def test_out_over_the_fence_that_barred_the_way(self):
        """Home lay north-east and the wire south of the field: looked for toward home only, it was never stepped over."""
        p = pilot(Game(pos=[12, 12, 0]))
        rows = ["." * 21 for _ in range(21)]
        rows[13] = "^" * 21
        s = {**p.game.state(), "pos": [12, 12, 0], "map": rows, "map_radius": [10, 10]}
        p.walking.links, p.walking.climbs, over = lambda: set(), True, []
        p.walking.step_over = lambda at, way: over.append((at, way)) or True
        p.walking.straight_on = lambda *_a: None
        p.game.state = lambda: s
        self.assertFalse(p.walking.out_of_field(s, (16, -7), "home"))
        p.walking.barred = 0, 1
        self.assertTrue(p.walking.out_of_field(s, (16, -7), "home"))
        self.assertEqual([(at[1], way) for at, way in over], [(14, "DOWN")])

    def test_a_place_to_avoid_is_walked_around_long_after(self):
        self.assertIn(self.way([], said={"0,-5": ["avoid", "a crowd"]}), ("1 0", "-1 0", "0 -1"))
        self.assertIsNone(self.way([], said={"0,-5": ["fine", "empty"]}))

    def test_not_four_times_around_when_the_door_is_near(self):
        """Home lay five map tiles south, one marked place between: the game's own way was 22 tiles through the unknown, and he walked it."""
        around = [[-n, 0] for n in range(1, 9)] + [[-8, n] for n in range(1, 6)] + [[n, 5] for n in range(-7, 1)]
        self.assertIsNotNone(self.way([], (0, 5), {"0,3": ["avoid", "a crowd"]}, around, hour=1))
        self.assertLessEqual(len(self.p.walking.detour) - 1, 9)
        self.assertIsNone(self.way([], (0, 5), route=[[0, n] for n in range(1, 6)], hour=1))

    def test_a_horror_near_the_goal_is_told_of(self):
        """"The forest, 8 map tiles northeast, nothing dangerous is known on the way": three map tiles from it a hulking horror had killed her the day before."""
        p = pilot(Game(pos=[12, 12, 0]))
        usual = p.game.do
        p.game.do = lambda line, *a, **k: {"ok": True, "route": [[n, -n] for n in range(1, 9)]} if line.startswith("route") else usual(line, *a, **k)
        p.sky.hours = lambda *_a: 100.
        p.notes.trips.update(hazards=[[11, -7, 56., 98., "hulking horror"], [11, -8, 2.8, 98., "tough zombie"], [14, -8, 56., 98., "zombie horse"]], said={})
        facts = p.places.way_facts(8, -8)
        self.assertIn("3 map tiles east of it hulking horror", facts)
        self.assertNotIn("nothing dangerous", facts)
        self.assertNotIn("tough zombie", facts)
        self.assertNotIn("zombie horse", facts)
        p.sky.hours = lambda *_a: 300.
        self.assertIn("nothing dangerous", p.places.way_facts(8, -8))


if __name__ == "__main__":
    unittest.main()
