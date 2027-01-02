"""Aug 9, the skeletal zombear: outrun twice, he changed weapons under its nose, walked back to the spear and was held."""
import unittest

from pilot.fight import Fight

from .fake import Game, pilot

BEAR = "skeletal zombear"
SPEAR = "fire-hardened wooden spear"


class Outrun(unittest.TestCase):
    def setUp(self):
        self.g = Game(pos=[400, 400, 0], outside=True, wielding="rock", stamina="||||")
        self.p = pilot(self.g)
        self.now = self.p.sky.hours(self.g.reply())
        self.fight = Fight(self.p.combat, 15)
        self.fight.moves = ["run_away"]
        self.p.gear.dropped[SPEAR] = [402, 399, 0]

    def fled(self, at=(405, 397)):
        self.p.combat.outmatched = self.now
        self.p.combat.fled = {"who": BEAR, "at": [at], "hour": self.now}
        self.fight.seen_at = [(BEAR, *at)]

    def walked(self):
        return [a for a in self.g.asked if a.startswith("goto")]

    def test_the_spear_stays_where_the_bear_is(self):
        self.fled()
        self.assertFalse(self.p.gear.recover(SPEAR))
        self.assertEqual([], self.walked())
        self.assertEqual([[SPEAR]], [e["what"] for e in self.p.loose.open])

    def test_noted_once(self):
        self.fled()
        self.p.gear.recover(SPEAR)
        self.p.gear.recover(SPEAR)
        self.assertEqual(1, len(self.p.loose.open))

    def test_after_a_fight_that_was_won_it_is_fetched(self):
        self.p.gear.recover(SPEAR)
        self.assertTrue(self.walked())

    def test_no_other_weapon_on_the_run(self):
        suited = []
        self.p.gear.suit = suited.append
        foe = {"name": BEAR, "dist": 4, "dx": 4, "pace": 1}
        for stance, times in (("leave", 0), ("fight", 1)):
            suited.clear()
            self.g.enemy(**foe)
            self.p.combat.facing = {"names": {BEAR}, "odds": 40, "hp": 5, "at": self.now, "stance": stance}
            with self.p.guard.off_duty():  # as in a real fight
                self.fight.look()
            self.assertEqual(times, len(suited), stance)

    def test_he_runs_on_when_it_is_out_of_sight(self):
        self.fled()
        left = []

        def leave(_s, _places, run=False):
            left.append(run)
            self.g.s["pos"] = [self.g.s["pos"][0] - 6, 400, 0]
            self.g.s["stamina"] = "||||" if len(left) < 2 else "|"
            return True
        self.p.house.way_out = lambda *_a: [(5, 380, 400)]
        self.p.house.leave = leave
        self.assertFalse(self.p.combat.get_clear(self.fight))
        self.assertEqual([True, True, False, False], left)

    def test_in_sight_again_the_fight_goes_on(self):
        self.fled()
        self.g.enemy(name=BEAR, dist=6, dx=6)
        with self.p.guard.off_duty():
            self.assertTrue(self.p.combat.get_clear(self.fight))
