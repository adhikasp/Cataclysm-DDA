"""Aug 12: the carbine fitted no bag, so it was either in her hands instead of the spear or left at home."""
import unittest

from .fake import Game, pilot

GUN, SLING = "H&K USC 45 carbine", "two point sling"


class OverTheShoulder(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.said, self.asked, self.made = [], [], []
        self.p.game.say = self.said.append
        self.p.game.close = lambda: None
        self.strap = self.worn = self.sling = False
        self.g.s["wielding"] = GUN
        self.club = "wooden spear"
        self.p.gear.for_blows = lambda near=False: self.club
        self.p.gear.has_on = lambda _name: self.worn
        self.p.gear.carried = lambda _name: self.sling
        self.p.crafts.make = self.make
        self.p.game.ask = self.ask

    def make(self, what):
        self.made.append(what)
        self.sling = True
        return True

    def ask(self, line, *_a, **_k):
        self.asked.append(line)
        if line == f"wear {GUN}" and self.strap:
            self.worn, self.g.s["wielding"] = True, "nothing"
        if line == f"use {SLING}":
            return {"ok": True, "category": "INVENTORY", "highlighted": [GUN]}
        if line == "act CONFIRM":
            self.strap = True
        return self.g.s

    def test_it_gets_a_sling_and_hangs(self):
        self.assertTrue(self.p.guns.sling(GUN))
        self.assertEqual([SLING], self.made)
        self.assertTrue(self.worn)

    def test_one_with_a_strap_is_only_hung(self):
        self.strap = True
        self.assertTrue(self.p.guns.sling(GUN))
        self.assertEqual([], self.made)

    def test_without_another_weapon_it_stays_in_hand(self):
        self.club = None
        self.assertFalse(self.p.guns.sling(GUN))
        self.assertEqual(GUN, self.g.s["wielding"])
        self.assertEqual([], self.made)

    def test_one_that_takes_no_sling_is_tried_once(self):
        self.sling, ask = True, self.p.game.ask
        self.p.game.ask = lambda line, *_a, **_k: ask("no" if line.startswith("use") else line)
        self.assertFalse(self.p.guns.sling(GUN))
        self.asked.clear()
        self.assertFalse(self.p.guns.sling(GUN))
        self.assertFalse([a for a in self.asked if "sling" in a])


if __name__ == "__main__":
    unittest.main()
