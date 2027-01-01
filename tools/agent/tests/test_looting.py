"""What is taken along, and how much of it."""
import unittest

from .fake import Game, pilot


class NearTheLimit(unittest.TestCase):
    def setUp(self):
        self.game = Game(carry="90%")
        self.pilot = pilot(self.game)
        self.load, self.taken, self.dropped = 90, [], []
        self.pilot.looting.pick_up = self.pick_up
        do = self.pilot.game.do

        def watched(line):
            if line.startswith("drop "):
                self.dropped.append(line)
            return do(line)
        self.pilot.game.do = watched

    def pick_up(self, _x, _y, names):
        self.load += 6
        self.game.s["carry"] = f"{self.load}%"
        self.taken += names
        return {"ok": True, "messages": [f"You pick up: 1 {n}" for n in names]}

    def test_the_best_first_and_never_too_much(self):
        r = self.pilot.looting.up_to_the_limit(101, 100, ["Coding for Beginners", "M4 carbine", "Introduction to Algorithms"])
        self.assertEqual("M4 carbine", self.taken[0])
        self.assertEqual(2, len(self.taken))
        self.assertEqual(1, len(self.dropped))
        self.assertIn("not picked up", r["messages"][-1])
        self.assertEqual(1, sum("pick up:" in m for m in r["messages"]))


if __name__ == "__main__":
    unittest.main()
