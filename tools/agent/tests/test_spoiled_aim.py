"""Blows of one in reach spoil the aim: he fires with what aim he has, and a shot is one only when the gun went off."""
import unittest

from tests.fake import Game, pilot

WINDOW = "Target: slavering biter\nRange: 1\nMiss: {}%"


class Aim(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.p.guard.off = 1
        self.said, self.where, self.struck, self.miss, self.dist = [], "DEFAULTMODE", 1, 52, 1
        self.p.game.ask = self.ask
        self.p.guns.window = lambda: (WINDOW.format(self.miss), self.dist)

    def ask(self, line, *_a, **_k):
        self.said.append(line)
        messages = []
        if line == "act fire":
            self.where = "TARGET"
        elif line in ("act AIMED_SHOT", "act CAREFUL_SHOT"):
            if self.struck:
                self.struck -= 1
                self.where = "CANCEL_ACTIVITY_OR_IGNORE_QUERY"
            else:
                messages = ["You shoot your M4 carbine+2.  Blam!"]
                self.where = "TARGET"
        elif line == "act FIRE":
            messages = ["You shoot your M4 carbine+2.  Blam!"]
        elif line == "act IGNORE":
            self.where = "TARGET"  # twelve seconds later: the window is back, and no shot was fired
        elif line in ("act YES", "act QUIT"):
            self.where = "DEFAULTMODE"
        foe = {"name": "slavering biter", "dist": self.dist, "dx": self.dist, "dy": 0, "attitude": "hostile", "kind": "monster"}
        return self.g.reply(category=self.where, messages=messages, creatures=[foe])

    def test_a_blow_while_he_aims_and_he_fires_at_once(self):
        self.p.foes.hostiles = lambda s: [{"name": "slavering biter", "dist": self.dist}]
        self.assertTrue(self.p.guns.shoot("Regular"))
        self.assertIn("act YES", self.said)
        self.assertEqual(1, self.said.count("act FIRE"))
        self.assertEqual(1, self.p.guns.shots)
        self.assertEqual("DEFAULTMODE", self.where)

    def test_a_hopeless_one_is_no_shot(self):
        self.p.foes.hostiles = lambda s: [{"name": "slavering biter", "dist": 1}]
        self.miss = 90
        self.assertFalse(self.p.guns.shoot("Regular"))
        self.assertNotIn("act FIRE", self.said)
        self.assertEqual(0, self.p.guns.shots)

    def test_undisturbed_it_is_one_shot(self):
        self.p.foes.hostiles = lambda s: [{"name": "slavering biter", "dist": 1}]
        self.struck = 0
        self.assertTrue(self.p.guns.shoot("Careful"))
        self.assertNotIn("act FIRE", self.said)
        self.assertEqual(1, self.p.guns.shots)

    def test_one_far_off_does_not_hurry_him(self):
        self.p.foes.hostiles = lambda s: [{"name": "zombie", "dist": 6}]
        self.assertFalse(self.p.guns.shoot("Regular"))
        self.assertIn("act IGNORE", self.said)
        self.assertNotIn("act FIRE", self.said)


if __name__ == "__main__":
    unittest.main()
