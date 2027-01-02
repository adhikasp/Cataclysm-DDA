"""A companion who falls behind is waited for, looked for and fetched."""
import unittest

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

    def test_three_times_in_vain_is_enough(self):
        self.game.s["creatures"], self.known["lost"], self.known["sought"] = [], 0, 3
        self.known["last"] = [self.here[0] - 200, self.here[1], 0]
        self.assertEqual([], self.people.left_behind())


if __name__ == "__main__":
    unittest.main()
