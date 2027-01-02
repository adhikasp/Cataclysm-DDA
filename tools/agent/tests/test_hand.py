"""Aug 6: blows at the den for hours, four rounds in the rifle and no other magazine. The autopilot would not have opened; by hand
the door was opened all the same, and eight came in."""
import unittest

from pilot.hand import why_not

from .fake import pilot
from .test_own_door import SHUT, Dark


class ByHand(unittest.TestCase):
    def setUp(self):
        self.g = Dark(map=SHUT)
        self.g.open = False
        self.g.s["pos"] = [100, 101, 0]
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 100, 0]")
        self.p.notes.base_file.write_text("[100, 105, 0]")
        self.blows, self.rounds = (80, 0), 4
        self.p.foes.hammered = lambda *_a: self.blows
        self.p.foes.heard = lambda *_a: False
        self.p.guns.spare = lambda _name: None
        self.p.guns.at_hand = lambda: [(self.rounds, "M4 carbine")]
        send = self.p.game.send
        self.p.game.send = lambda line: {"ok": True, "inventory": [f"wielding M4 carbine [{self.rounds}/30 rounds]"]} if line == "inv" else send(line)

    def test_the_last_rounds_do_not_open_it(self):
        self.assertIn("last rounds", why_not(self.p, "act DOWN"))

    def test_other_steps_and_better_days(self):
        self.assertIsNone(why_not(self.p, "act UP"))
        self.rounds = 11  # by a second constant of that name, a chance to hit, forty rounds were still the last ones
        self.assertIsNone(why_not(self.p, "act DOWN"))
        self.rounds, self.blows = 4, (0, 0)
        self.assertIsNone(why_not(self.p, "act DOWN"))

    def test_no_rest_behind_an_open_door(self):
        self.assertIsNone(why_not(self.p, "act wait"))
        self.g.open = True
        self.assertIn("stands open", why_not(self.p, "act sleep"))

    def test_a_walk_is_asked_about(self):
        self.p.refuge.fenced = lambda line: (None, "stays behind the door: blows")
        self.assertIn("blows", why_not(self.p, "goto @130,100"))

    def test_walls_beside_him(self):
        self.g.draw()
        self.assertEqual(1, self.p.house.walls(self.g.s))


if __name__ == "__main__":
    unittest.main()
