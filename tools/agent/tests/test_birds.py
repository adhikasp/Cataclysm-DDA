"""Aug 13: a turkey ran out of reach while she aimed a rock; the aim stayed open and every later question broke on it."""
import unittest

from .fake import Game, pilot

TURKEY = {"name": "wild turkey", "attitude": "neutral", "health": "|||||", "dist": 7, "dx": 7, "dy": 0}


class OutOfReach(unittest.TestCase):
    def setUp(self):
        self.g = Game(creatures=[TURKEY], wielding="rock", daylight=1)
        self.p = pilot(self.g)
        self.said, self.closed = [], 0
        self.p.game.say = self.said.append
        self.p.game.close = self.close
        self.p.game.ask = self.ask
        self.p.rocks = self.p.hunting.rocks = lambda: 5
        self.p.gear.wield = lambda _name: True
        self.p.sky.dark = lambda _s: False
        self.p.body.unfit = self.p.body.sore_abroad = lambda _s: ""

    def close(self):
        self.closed += 1
        self.g.s["category"] = "DEFAULTMODE"

    def ask(self, line, *_a, **_k):
        if line == "act throw_wielded":
            self.g.s["category"] = "TARGET"
        if line == "act FIRE":  # refused: too far
            self.g.minutes += 50
            self.g.s["creatures"] = [] if self.closed else self.g.s["creatures"]
        return self.g(line)

    def test_the_aim_is_closed_and_nothing_counts_as_thrown(self):
        self.assertEqual(0, self.p.hunting.hunt_birds())
        self.assertEqual("DEFAULTMODE", self.g.s["category"])
        self.assertEqual(1, self.closed)
        self.assertIn("0 with 0 rocks", self.said[-1])


if __name__ == "__main__":
    unittest.main()
