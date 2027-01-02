"""What he did with thirty rounds on his back and a feral cop at his heels: two laps around his own house."""
import unittest

from pilot.fight import Fight
from pilot.game import Stop
from pilot.moves import shoot

from . import test_fight
from .fake import ZOMBIE, Game, pilot
from .test_mind import Model

COP = {"name": "feral cop", "dist": 6, "dx": 6, "dy": 2, "pace": 1.3, "harm": .2}


class Chased(test_fight.AFight):
    """Only the setting is borrowed."""

    def armed(self, *foes, real=True, gun=(30, "M4 carbine+1"), **state):
        self.stance = "leave"
        if real:
            self.p.foes.odds = self.odds_of
        self.p.guns.at_hand = lambda: [gun] if gun else []
        return self.turn(*foes, outside=True, wielding="|. meat cleaver", **state)

    def test_from_a_quick_one_that_bullets_can_stop_he_turns_and_draws(self):
        fight, t = self.armed({**COP, "dist": 7, "dx": 7})
        self.assertGreater(t.odds, 1)
        self.assertEqual("draw_gun", self.rule(fight, t))

    def test_from_slow_ones_from_too_many_and_without_rounds_he_goes(self):
        _fight, t = self.armed({**COP, "dist": 7, "dx": 7, "pace": .7})
        self.assertNotIn("draw_gun", t.options)
        _fight, t = self.armed(*[{**COP, "dist": d, "dx": d} for d in (7, 8, 8, 9, 9)])
        self.assertNotIn("draw_gun", t.options)
        _fight, t = self.armed({**COP, "dist": 7, "dx": 7}, gun=None)
        self.assertNotIn("draw_gun", t.options)

    def test_out_of_breath_he_draws_on_the_slow_ones_too(self):
        self.assertNotIn("draw_gun", self.armed({**COP, "dist": 7, "dx": 7, "pace": .9})[1].options)
        self.assertIn("draw_gun", self.armed({**COP, "dist": 7, "dx": 7, "pace": .9}, stamina="|")[1].options)

    def test_the_loaded_rifle_is_not_changed_for_a_cleaver_while_they_break_in(self):
        """Aug 4: thirty rounds in hand, the cop two metres off behind the barricade and no line of fire yet, and away went the rifle."""
        self.stance = "fight"
        self.p.foes.odds = self.odds_of
        self.p.guns.at_hand = lambda: [(30, "M4 carbine+1")]
        self.p.guns.aims = lambda: ({}, "")
        self.p.gear.carried = lambda _name: True
        self.p.gear.weapons = lambda *_a: [(.2, "M4 carbine+1", "wielded", 1), (.4, "meat cleaver", "carried", 4)]
        for foe, swaps in (({**COP, "dist": 2, "dx": 2}, False), ({"dist": 2, "dx": 2}, True)):
            _fight, t = self.turn(foe, wielding="M4 carbine+1")
            self.assertTrue(t.in_hand)
            self.assertEqual(swaps, "take_weapon" in t.options, (foe, t.odds))
            self.assertIn("wait", t.options)

    def test_a_long_aim_with_two_in_reach_says_what_it_risks(self):
        """Aug 4, held by one arm: six seconds of aiming, the runner took the other arm, and the rifle fell to the ground."""
        self.p.guns.at_hand = lambda: [(30, "M4 carbine+1")]
        self.p.guns.aims = lambda: ({"Current": (30, 48, ""), "Regular": (492, 100, "")}, "zombie")
        for dist, warned in ((1, True), (4, False)):
            fight, t = self.turn({"dist": dist, "dx": dist}, {"dist": dist, "dx": 0, "dy": dist}, wielding="M4 carbine+1")
            texts = dict((k, text) for k, text, _ in shoot(fight, t))
            self.assertEqual(warned, "the gun falls" in texts["shoot_regular"])
            self.assertNotIn("the gun falls", texts["shoot_current"])
            self.assertEqual("shoot_current", self.p.guns.best_shot(t.aims, t.foes, texts)) if warned else None

    def test_no_rounds_are_thrown_at_what_they_hardly_hit(self):
        """Aug 16: an acidic zombie dog three metres off, six snap shots at 8 to 12 in a hundred, one graze."""
        dog = [{"dist": 3, "speed": 105, "name": "acidic zombie dog"}]
        offers = dict.fromkeys(("shoot_current", "shoot_regular", "shoot_careful"), "")
        self.p.foes.pace = lambda _foe: 1.5
        for snap, regular, best in ((8, 46, "regular"), (48, 100, "current"), (8, 20, "careful"), (24, 100, "regular")):
            aims = {"Current": (30, snap, ""), "Regular": (360, regular, ""), "Careful": (520, 72, "")}
            self.assertEqual("shoot_" + best, self.p.guns.best_shot(aims, dog, offers), (snap, regular))
        aims = {"Current": (30, 8, ""), "Regular": (360, 20, "")}
        self.assertEqual("shoot_current", self.p.guns.best_shot(aims, dog, offers))

    def test_while_the_gas_blinds_it_the_rifle_comes_out(self):
        fight, t = self.armed({**COP, "dist": 1, "dx": 1, "dy": 0})
        self.assertNotIn("draw_gun", t.options)  # not with its baton in his face
        fight.sprayed, fight.moves = {"feral cop": 0}, ["spray_1"]
        fight.weigh(t)
        self.assertTrue(t.dazed)
        self.assertIn("gas", dict((k, text) for k, text, _ in test_fight.draw_gun(fight, t))["draw_gun"])

    def test_the_question_names_the_rifle(self):
        asked, mind = [], self.p.mind
        del self.p.combat.encounter
        mind.judge = lambda _kind, _text, _q, ways, rule, **_k: asked.append((ways, rule)) or rule
        foe = {**ZOMBIE, **COP}
        s = {**self.g.reply(), "creatures": [foe]}
        for rifle, rule in (((30, "M4 carbine+1", .8), "fight"), ((30, "M4 carbine+1", 3.), "leave"), (None, "leave")):
            self.p.combat.facing = None
            self.p.combat.encounter(s, [foe], {"draw_gun": "", "run_away": ""}, 3., rifle)
            self.assertEqual(rule, asked[-1][1])
            self.assertEqual(bool(rifle), "M4 carbine+1, 30 rounds" in asked[-1][0]["fight"])

    def test_he_does_not_run_back_to_those_behind_the_corner(self):
        fight, t = self.armed({**COP, "name": "zombie child", "dist": 2, "dx": 2, "dy": 0}, gun=None)
        x, y = t.s["pos"][:2]
        before = self.p.house.way_out(t.s, t.foes, True, t.foes)[0]
        self.assertLess(before[1], x)
        fight.met["SWAT zombie"] = (0, x - 8, y, 1.5)
        for c in fight.lost(t):
            self.assertEqual(("SWAT zombie", -8, 0, 8), (c["name"], c["dx"], c["dy"], c["dist"]))
        behind = self.p.house.way_out(t.s, t.foes + fight.lost(t), True, t.foes + fight.lost(t))
        self.assertTrue(all(abs(p[1] - (x - 8)) > 3 or abs(p[2] - y) > 3 for p in behind), behind)
        fight.moves = ["run_away"] * 9
        self.assertEqual([], fight.lost(t))  # long ago: they may be anywhere


class StayingIn(unittest.TestCase):
    def test_out_of_the_house_past_the_one_he_has_just_got_away_from(self):
        g = Game()
        p = pilot(g)
        p.guard.off, p.mind.decider = 1, Model(None, 0)
        g.s["pos"] = [100, 100, 0]
        p.notes.base_file.write_text("[92, 100, 0]")
        g.enemy(**{**COP, "dist": 5, "dx": 5})
        p.combat.fight = lambda *_a: g.quiet()
        p.combat.leaving, p.combat.turn_back_from = lambda _s: True, lambda *_a: None
        p.walking.past_fences = lambda _goal: self.fail("the trip goes on")
        with self.assertRaises(Stop) as stop:
            p.walking.go("5 8")
        self.assertIn("staying in", str(stop.exception))
        self.assertFalse([a for a in g.asked if a.startswith("travel")])


for name in [n for n in dir(test_fight.AFight) if n.startswith("test_")]:
    setattr(Chased, name, None)  # they run where they stand

if __name__ == "__main__":
    unittest.main()
