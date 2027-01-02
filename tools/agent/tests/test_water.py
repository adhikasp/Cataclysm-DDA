"""Water: a trip that starts out there goes straight to the tap next door."""
import unittest

from pilot.part import Stop

from .fake import Game, pilot


class Water(unittest.TestCase):
    def setUp(self):
        self.p = pilot(Game(pos=[1496, 921, 0], thirst="Very thirsty"))
        self.p.notes.base_tile = lambda: [1473, 1047, 0]
        self.p.notes.trips["water"] = [[1541, 1066, 0], [1494, 916, 0]]  # a pond near home, a tap next door

    def test_he_counts_the_store_from_afar(self):
        self.p.house.home = lambda *_a: self.fail("walked home to count bottles")
        self.assertEqual(self.p.water.litres(), 0)
        self.p.notes.trips["stock"] = 3.5
        self.assertEqual(self.p.water.litres(), 3.5)

    def test_he_goes_to_the_near_one(self):
        p, went = self.p, []
        p.house.home = p.house.to_den = lambda *_a: went.append("home")
        p.walking.go = lambda where: None
        p.walking.walk_to = lambda at: went.append(at)
        p.water.fill = lambda: went.append("fill")
        p.places.way_facts = lambda x, y: "a short way"
        p.mind.judge = lambda _k, _s, _q, options, default, **_more: default
        p.notes.keep_save = p.body.needs = p.gear.stash = lambda *_a: None
        p.water.fetch_water()
        self.assertEqual(went, [[1494, 916, 0], "fill", "home"])

    def test_no_waiting_beside_a_shelf(self):
        p, asked = self.p, []
        usual = p.game.do

        def do(line, *a, **k):
            asked.append(line)
            return {"ok": False, "error": "You can't travel there."} if line.startswith("goto @1495,923") else usual(line, *a, **k)
        p.game.do = do
        with self.assertRaises(Stop):
            p.walking.walk_to([1495, 923, 0])
        self.assertNotIn("act pause 60", asked)

    def test_stopped_at_deep_water_he_goes_only_the_rest_of_the_way(self):
        for stopped_at, rest in (([1545, 1065, 0], []), ([1510, 1065, 0], ["travel 2 0"])):
            g, asked = Game(pos=[1496, 980, 0]), []
            p = pilot(g)

            def do(line, *a, usual=p.game.do, **k):
                if not line.startswith("travel"):
                    return usual(line, *a, **k)
                asked.append(line)
                if len(asked) > 1:
                    return {"ok": True}
                g.s["pos"] = stopped_at
                return {"ok": True, "stopped": "deep water ahead"}
            p.walking.ashore = lambda _s: None
            s = p.game.state()
            p.game.do = do
            self.assertTrue(p.walking.travel("2 4", s)["ok"])
            self.assertEqual(asked[1:], rest)


if __name__ == "__main__":
    unittest.main()
