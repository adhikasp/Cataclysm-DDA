"""Aug 7, the boneplate wolf: out of sight for a moment, and he went back for a nut; then it held him while he "caught his breath"."""
import unittest

from .fake import Game, pilot

WOLF = "boneplate wolf"


class OnHisTrack(unittest.TestCase):
    def setUp(self):
        self.g = Game(pos=[200, 200, 0], stamina="||")
        self.p = pilot(self.g)
        self.fights = []

    def fled(self):
        self.p.combat.fled = {"who": WOLF, "at": [(214, 200)], "hour": self.p.sky.hours(self.g.reply())}

    def test_outside_with_the_stronger_one_about_he_looks_up_every_few_seconds(self):
        """Aug 27: half a minute at a time before her own door, and the cow was upon her before it was over."""
        for outside, line in (True, "act pause 3"), (False, "act pause 30"):
            self.g.asked.clear()
            self.g.s["outside"] = outside
            self.p.combat.outmatched = self.p.sky.hours(self.g.reply())
            self.p.body.rest(2)
            self.assertIn(line, self.g.asked)
            self.assertEqual(1, len({a for a in self.g.asked if a.startswith("act pause")}))

    def pauses(self):
        return sum(a == "act pause 30" for a in self.g.asked)

    def test_no_rest_under_its_teeth(self):
        self.g.events = [("act pause", lambda g: g.enemy(dist=1, dx=1, name=WOLF))]
        with self.p.guard.off_duty():
            self.p.body.rest(20, 4, False)
        self.assertEqual(1, self.pauses())

    def test_no_rest_while_what_he_fled_comes_after_him(self):
        self.fled()
        self.g.events = [("act pause", lambda g: g.enemy(dist=14, dx=14, name=WOLF))]
        with self.p.guard.off_duty():
            self.p.body.rest(20, 4, False)
        self.assertEqual(1, self.pauses())

    def test_a_stranger_far_off_does_not_end_it(self):
        self.g.enemy(dist=14, dx=14, name="zombie")
        self.g.events = [("act pause", lambda g: None), ("act pause", lambda g: g.s.update(stamina="|||||"))]
        with self.p.guard.off_duty():
            self.p.body.rest(20, 4, False)
        self.assertEqual(2, self.pauses())

    def test_the_guard_runs_on_when_it_shows_again(self):
        def fight(within):
            self.fights.append(within)
            self.g.minutes += 1
            self.g.quiet()
            if len(self.fights) == 1:
                self.fled()
                self.g.events = [("act pause", lambda g: g.enemy(dist=14, dx=14, name=WOLF))]
            else:
                self.p.combat.fled = None
                self.g.s["stamina"] = "|||||"
        self.p.combat.fight = fight
        self.g.events = [("use", lambda g: g.enemy(dist=6, dx=6, name=WOLF))]
        self.p.game.do("use hammer")
        self.assertEqual([8, 20], self.fights)

    def test_no_more_picking_after_one_that_was_too_strong(self):
        def fight(_within):
            self.g.quiet()
            self.p.combat.outmatched = self.p.sky.hours(self.g.reply())
        self.p.combat.fight = fight
        self.p.walking.go = lambda *_a, **_k: self.g.enemy(dist=12, dx=12, name=WOLF)
        self.p.wilds.forage("1 0")
        self.assertFalse([a for a in self.g.asked if a.startswith("look 45")])
