"""Aug 6: at home he took up a worn hatchet, left the loaded rifle on the kitchen floor, and was about to go out for water."""
import unittest

from .fake import Game, pilot

M4 = "M4 carbine+1"


class RifleInHand(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.p.game.say = lambda *_a: None
        self.rounds, self.taken = 7, []
        self.g.s["wielding"] = M4
        self.p.guns.at_hand = lambda: [(self.rounds, M4)] if self.rounds and self.g.s["wielding"] == M4 else []
        self.p.gear.weapons = lambda *_a: [(9, "hatchet", "nearby", 2), (5, M4, "wielded", 2)]
        self.p.gear.wield = lambda name: self.taken.append(name) or self.g.s.update(wielding=M4 if name in M4 else name) or True

    def test_the_loaded_rifle_is_not_left_for_a_hatchet(self):
        self.assertTrue(self.p.gear.arm())
        self.assertEqual([], self.taken)

    def test_an_empty_one_is(self):
        self.rounds = 0
        self.p.gear.arm()
        self.assertEqual(["hatchet"], self.taken)

    def test_in_a_fight_the_better_club_still_counts(self):
        self.p.gear.arm(fight=True)
        self.assertEqual(["hatchet"], self.taken)

    def ready(self, loads):
        """Before the door, with the hatchet in hand and the rifle on the floor; no bag holds it."""
        self.g.s["wielding"], self.p.guns.feeds = "hatchet", lambda _gun: []
        self.p.guns.reload = lambda *_a, **_k: False
        self.p.guns.sling = lambda _gun: False
        self.rounds = loads
        self.p.game.ask = lambda line, *_a, **_k: {"ok": True, "items": [{"names": [M4]}]} if line.startswith("look") else \
            {"ok": False} if line.startswith("take") else self.g.s
        self.p.guns.arm()
        return self.g.s["wielding"]

    def test_before_a_trip_it_is_taken_up_from_the_floor(self):
        self.assertEqual(M4, self.ready(7))

    def test_an_empty_one_is_put_back(self):
        self.assertEqual("hatchet", self.ready(0))


if __name__ == "__main__":
    unittest.main()
