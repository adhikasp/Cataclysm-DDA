"""A companion who falls behind is waited for, looked for and fetched."""
import unittest

from pilot.errands import Task
from pilot.part import Stop

from .fake import Game, pilot

NAME = "Francisco Guerrero"
FRIEND = {"name": NAME, "person": True, "follows": True, "attitude": "friendly", "mood": "Following", "health": "|||||",
          "dist": 20, "dx": -20, "dy": 0, "wields": "cudgel"}


class LeftBehind(unittest.TestCase):
    def setUp(self):
        self.game = Game(creatures=[dict(FRIEND)])
        self.pilot = pilot(self.game)
        self.people, self.asked, answer = self.pilot.people, [], self.game.__call__

        def call(line):
            self.asked.append(line)
            self.hears(line)
            return answer(line)
        self.hears = lambda line: None
        self.pilot.game.ask = self.pilot.game.do = call
        self.people.welcome(self.pilot.game.state())
        self.known = self.pilot.notes.trips["people"][NAME]
        self.here = list(self.game.s["pos"])

    def friend(self, **more):
        self.game.s["creatures"] = [FRIEND | more]

    def test_where_they_were_seen_last_is_noted(self):
        self.assertEqual([self.here[0] - 20, self.here[1], self.here[2]], self.known["last"])

    def test_he_walks_back_to_one_who_does_not_come(self):
        def hears(line):
            if line == f"goto @{self.here[0] - 20},{self.here[1]} 2":
                self.friend(dist=2, dx=-2)
        self.hears = hears
        self.people.regroup([NAME])
        self.assertIn(f"goto @{self.here[0] - 20},{self.here[1]} 2", self.asked)
        self.assertNotIn("lost", self.known)

    def test_who_does_not_come_even_then_is_noted_as_lost_and_eats_nothing(self):
        self.assertEqual(2, self.people.mouths())
        self.people.regroup([NAME])
        self.assertIn("lost", self.known)
        self.assertEqual(1, self.people.mouths())

    def test_nobody_is_waited_for_with_an_enemy_about(self):
        self.game.s["creatures"].append(self.game.enemy(dist=9, dx=9, dy=0))
        self.people.regroup([NAME])
        self.assertNotIn("act pause 10", self.asked)

    def test_the_lost_one_is_a_trip_of_its_own(self):
        self.assertEqual([], self.people.left_behind())
        self.game.s["creatures"], self.known["lost"] = [], 0
        self.known["last"] = [self.here[0] - 200, self.here[1], 0]
        self.pilot.places.way_facts = lambda *_at: "8 map tiles west from home"
        (text, fetch), = self.people.left_behind()
        self.assertIn(NAME, text)
        went = []
        self.pilot.house.home = lambda: went.append("home")

        def go(target):
            went.append(target)
            self.friend(dist=2, dx=-2)
        self.pilot.walking.go = go
        fetch()
        self.assertEqual([f"@{self.here[0] - 200},{self.here[1]}", "home"], went)
        self.assertNotIn("lost", self.known)
        self.assertEqual([], self.people.left_behind())

    def test_the_wire_around_them_is_broken(self):
        """Aug 25: he stood on the very tile he was seen on last, in a field fenced with barbed wire: "You can't travel there"."""
        g, went = self.game, []
        rx, ry = g.s["map_radius"]
        rows = [["." for _ in row] for row in g.s["map"]]
        for row in rows:
            row[rx + 3] = "^"
        g.s["map"] = ["".join(r) for r in rows]
        self.friend(dist=5, dx=5)
        self.known["lost"] = 0
        self.pilot.house.home = lambda: went.append("home")

        def go(target):
            raise Stop(f"cannot get to {target}: You can't travel there.")
        self.pilot.walking.go = go

        def hears(line):
            if line.startswith(f"goto @{self.here[0] + 2},"):
                g.s["pos"] = [self.here[0] + 2, int(line.split(",")[1].split()[0]), self.here[2]]
                self.friend(dist=3, dx=3)
            if line == "act RIGHT":
                rows[ry][rx + 1] = "."
                g.s["map"] = ["".join(r) for r in rows]
                self.friend(dist=1, dx=1)
        self.hears = hears
        g.s["map"] = ["".join(r) for r in rows]
        self.people.fetch_back(NAME)
        self.assertIn("act smash", self.asked)
        self.assertEqual(["home"], went)
        self.assertNotIn("lost", self.known)

    def test_another_reason_to_stop_is_still_one(self):
        def go(_target):
            raise Stop("turning back, bleeding")
        self.pilot.walking.go = go
        self.assertRaises(Stop, self.people.fetch_back, NAME)

    def test_who_was_never_gone_to_is_not_called_gone(self):
        """He stood in the cellar with no way past an old mark of danger, and said that the companion was not there any more."""
        self.known["last"], chosen = [self.here[0] + 60, self.here[1] - 330, 0], []

        def go(target):
            chosen.append(self.pilot.errands.chosen)
            raise Stop(f"cannot get to {target}: no known way there that keeps clear of the places marked as dangerous")
        self.pilot.walking.go = go
        self.assertRaises(Stop, self.people.fetch_back, NAME)
        self.assertEqual([True], chosen)

    def test_at_home_nobody_is_lost_even_behind_a_wall(self):
        self.known["lost"], self.known["sought"] = 0, 1
        self.pilot.notes.base_tile = lambda: self.here
        self.friend(dist=9, dx=-9)
        self.people.welcome(self.pilot.game.state())
        self.assertNotIn("lost", self.known)
        self.assertNotIn("sought", self.known)

    def test_three_times_in_vain_is_enough(self):
        self.game.s["creatures"], self.known["lost"], self.known["sought"] = [], 0, 3
        self.known["last"] = [self.here[0] - 200, self.here[1], 0]
        self.assertEqual([], self.people.left_behind())

    def test_by_day_a_hale_survivor_goes_for_them_rather_than_sit_at_home(self):
        """Aug 25: the lost companion was offered all afternoon, and "stay" was the default nobody was asked about."""
        p, rules = self.pilot, []
        p.notes.base_tile, p.notes.keep_save = lambda: self.here, lambda *_a: None
        p.looting.clear_larders, p.kitchen.food_left = lambda: None, lambda: 30
        p.errands.houses, p.errands.tasks = lambda *_a, **_k: {}, lambda _s: {"friend": Task("fetch them", lambda: None)}
        p.mind.judge = lambda _k, _about, _q, _o, rule, **_m: rules.append(rule) or "stay"
        for bars in (5, 2):
            p.body.worst_hp = lambda _s, bars=bars: bars
            p.errands.errand(p.game.state())
        self.assertEqual(["friend", "stay"], rules)


if __name__ == "__main__":
    unittest.main()
