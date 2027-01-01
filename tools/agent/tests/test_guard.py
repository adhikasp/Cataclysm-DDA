"""Whatever he is at, what comes near is dealt with first, and the work goes on from where it stood."""
import unittest

from pilot.part import Interrupted

from .fake import Game, pilot


class Attacked(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.fights = 0
        self.p.combat.fight = self.fight
        self.p.combat.pulp = lambda *_a: None
        self.after = lambda: None

    def fight(self, within):
        self.fights += 1
        self.g.minutes += 2
        self.g.quiet()
        self.after()

    def test_fought_before_the_answer_comes_back(self):
        self.g.events = [("use", lambda g: g.enemy())]
        r = self.p.game.do("use hammer")
        self.assertEqual(1, self.fights)
        self.assertEqual(("a fight", []), (r["stopped"], r["creatures"]))

    def test_a_walk_goes_on(self):
        def halfway(g):
            g.enemy()
            g.asked.append("(held up)")
        self.g.events = [("goto", halfway)]
        self.p.game.do("goto @110,100")
        self.assertEqual([110, 100, 0], self.g.s["pos"])
        self.assertEqual(1, self.fights)

    def test_back_to_where_he_worked(self):
        self.after = lambda: self.g.s.update(pos=[104, 100, 0])
        self.g.events = [("use", lambda g: g.enemy())]
        self.p.game.do("use hammer")
        self.assertEqual([100, 100, 0], self.g.s["pos"])

    def test_driven_off_too_far(self):
        self.after = lambda: self.g.s.update(pos=[140, 100, 0])
        self.g.events = [("use", lambda g: g.enemy())]
        with self.assertRaisesRegex(Interrupted, "driven off, 40 tiles"):
            self.p.game.do("use hammer")

    def test_hurt_in_the_fight_ends_the_work(self):
        self.after = lambda: self.g.s["hp"].update(torso="|")
        self.g.events = [("use", lambda g: g.enemy())]
        with self.assertRaisesRegex(Interrupted, "badly hurt"):
            self.p.game.do("use hammer")

    def test_one_that_is_back_at_once_is_fought_again(self):
        def back():
            self.g.s["hp"].update(torso="|")
            if self.fights < 3:
                self.g.enemy()
        self.after = back
        self.g.events = [("use", lambda g: g.enemy())]
        with self.assertRaisesRegex(Interrupted, "badly hurt"):  # told once it is over, not with the enemy beside him
            self.p.game.do("use hammer")
        self.assertEqual(3, self.fights)

    def test_far_off_is_no_danger(self):
        self.g.enemy(dist=25, dx=25)
        self.p.game.do("state")
        self.assertEqual(0, self.fights)

    def test_left_alone_until_it_comes_nearer(self):
        self.g.enemy(dist=7, dx=7)
        self.p.combat.fight = lambda within: setattr(self, "fights", self.fights + 1) or "alone"
        self.p.game.do("state")
        self.p.game.do("state")
        self.assertEqual(1, self.fights)
        self.g.enemy(dist=3, dx=3)
        self.p.game.do("state")
        self.assertEqual(2, self.fights)

    def test_no_end_of_them(self):
        self.p.combat.fight = lambda within: None
        self.g.enemy()
        with self.assertRaisesRegex(Interrupted, "keep coming"):
            self.p.game.do("state")
