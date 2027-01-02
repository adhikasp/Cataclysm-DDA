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
        self.p.game.ask = lambda line, *_a, **_k: ask("no" if line == "act CONFIRM" else line)
        self.assertFalse(self.p.guns.sling(GUN))
        self.asked.clear()
        self.assertFalse(self.p.guns.sling(GUN))
        self.assertFalse([a for a in self.asked if "sling" in a])

    def test_the_menu_opens_on_the_pistol(self):
        """Aug 7: "compact service handgun, doesn't have a slot for this mod" was marked, and the rifle never got its strap. With it
        on, the M4 carbine+1 is a +2."""
        g, seen = self.g, [0]
        g.s["wielding"] = "++ M4 carbine+1"

        def ask(line, *_a, **_k):
            self.asked.append(line)
            if line == "wear M4 carbine" and self.strap:
                self.worn, g.s["wielding"] = True, "nothing"
            menu = {"ok": True, "category": "INVENTORY", "highlighted": [["compact service handgun", "M4 carbine+1  always"][seen[0]]]}
            if line == f"use {SLING}":
                return menu
            if line == "type M4 carbine":
                seen[0] = 1
            if line == "act TEXT.CONFIRM":
                return {**menu, "highlighted": ["M4 carbine+1  always"]} if seen[0] else menu
            if line == "act CONFIRM" and seen[0]:
                self.strap, g.s["wielding"] = True, "++ M4 carbine+2"
            return g.s
        self.p.game.ask = ask
        self.p.gear.has_on = lambda name: self.worn and name in "++ M4 carbine+2"
        self.assertTrue(self.p.guns.sling("M4 carbine+1"))
        self.assertFalse(self.p.notes.trips.get("takes_no_sling"))

    def test_a_menu_that_never_came_is_no_refusal(self):
        self.sling, ask = True, self.p.game.ask
        self.p.game.ask = lambda line, *_a, **_k: ask("no" if line.startswith("use") else line)
        self.assertFalse(self.p.guns.sling(GUN))
        self.assertFalse(self.p.notes.trips.get("takes_no_sling"))


if __name__ == "__main__":
    unittest.main()
