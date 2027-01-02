"""Enemies near the way: thought over once, and again only when it gets worse."""
import unittest
from types import SimpleNamespace

from pilot.fight import Fight, Turn
from pilot.moves import carry_on
from pilot.part import Stop

from .fake import Game, pilot


class NearTheWay(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p, self.asked = pilot(self.g), []
        self.p.mind.judge = lambda kind, *_a, **_k: self.asked.append(kind) or "walk_on"

    def meet(self, odds, dist):
        self.p.foes.odds = lambda *_a, **_k: odds
        self.p.combat.turn_back_from(self.p.game.state(), [{"name": "zombie", "dist": dist, "dx": dist, "dy": 0, "health": "|||||"}])
        return len(self.asked)

    def test_one_more_far_off_is_no_new_question(self):
        self.assertEqual(1, self.meet(2.9, 54))
        self.assertEqual(1, self.meet(3.8, 53))

    def test_nearer_and_stronger_is(self):
        self.meet(2.9, 54)
        self.assertEqual(2, self.meet(3.8, 30))

    def test_far_stronger_is(self):
        self.meet(2.9, 54)
        self.assertEqual(2, self.meet(5, 54))

    def test_the_quick_are_gone_around(self):
        ruled = []
        self.p.notes.base_tile = lambda: [0, 100, 0]
        self.p.mind.judge = lambda _kind, _text, _ask, options, rule, **_k: ruled.append((rule, list(options))) or rule
        self.p.foes.pace = lambda _c: 1.5
        self.meet(1.1, 30)
        self.assertEqual("go_around", ruled[0][0])

    def ruled(self, far, odds=1.1, dist=50):
        """(the rule, what may be chosen, the text of turning back) for a quick one at that distance, by day, that far from home."""
        out = []
        self.p.notes.base_tile = lambda: [100 - far, 100, 0]
        self.p.mind.judge = lambda _kind, _text, _ask, options, rule, **_k: out.append((rule, list(options), options["turn_back"])) or "walk_on"
        self.p.foes.pace = lambda _c: 1.5
        self.meet(odds, dist)
        return out[0]

    def test_on_his_own_doorstep_he_goes_back_in(self):
        """Aug 6, 10:59: three tiles from his window "a wide circle around them" was chosen for a hunter 50 m off. A second one
        had him in the open half a minute later."""
        rule, options, text = self.ruled(3)
        self.assertEqual(("turn_back", ["turn_back", "walk_on"]), (rule, options))
        self.assertIn("only 3 tiles behind him", text)

    def test_far_from_home_or_in_the_dark_the_circle_stays(self):
        self.assertEqual("go_around", self.ruled(60)[0])
        self.p.combat.weighed = 0
        self.p.sky.dark, self.g.s["lit_at_night"] = lambda *_a: True, True
        self.assertIn("go_around", self.ruled(3)[1])

    def test_badly_hurt_he_turns_back_at_the_first_one(self):
        """Deaths No. 6 and 7: half his blood gone, he walked on past what he could not outrun, the second time because
        the decider had overruled the rule. Nobody is asked any more, and no earlier "walk on" counts."""
        self.meet(.9, 25)
        self.p.foes.pace, self.p.refuge.plight = lambda _c: 1.5, lambda _s: "has lost much blood"
        for _ in range(2):
            with self.assertRaisesRegex(Stop, "too many on the way"):
                self.meet(.3, 25)
        self.assertEqual(["way"], self.asked)

    def test_badly_hurt_and_dying_of_thirst_he_may_go_on(self):
        self.g.s["thirst"], self.p.refuge.plight = "Parched", lambda _s: "has lost much blood"
        self.assertEqual(1, self.meet(.3, 25))

    def passing(self, home):
        """A way around them was chosen, in pain: is that still what he does when the fight looks at them?"""
        self.g.s["pain"] = "Distressing pain"
        self.p.notes.base_tile, self.p.walking.away = lambda: home, lambda _s: True
        self.p.combat.aim = "to the map tile -5 8 from here"
        self.p.mind.decider = SimpleNamespace(said="leave", sure=.5)
        self.p.mind.judge = lambda _kind, _text, _ask, ways, *_a, **_k: "leave" if "leave" in ways else "fight"
        foe = {"name": "zombie", "dist": 11, "dx": 11, "dy": 0, "health": "||"}
        turn = Turn(s=self.p.game.state(), foes=[foe], breaking=False, held=False, crawls=False)
        options = {"draw_gun": "", "walk_away": ""} | {key: text for key, text, _call in carry_on(Fight(self.p.combat, 20), turn)}
        self.p.combat.facing = {"names": {"zombie"}, "odds": 3.5, "hp": 5, "at": self.p.sky.hours(turn.s), "stance": "pass_by"}
        return self.p.combat.encounter(turn.s, [foe], options, 3.5)[0]

    def test_in_pain_and_without_a_home_he_still_passes_by(self):
        """Aug 6: "go around them" was answered four times on one spot. In pain nobody was to carry on, so the answer
        was no longer among the ways, and the same two dead became a fight."""
        self.assertEqual("pass_by", self.passing(None))

    def test_in_pain_with_a_home_he_does_not(self):
        self.assertNotEqual("pass_by", self.passing([1, 1, 0]))

    def test_a_crowd_is_written_down_where_it_stands(self):
        """Not all of it under the nearest one's tile: a straggler by him took the crowd's place, and the way behind it looked clear."""
        s = self.p.game.state()
        here = [q // 24 for q in s["pos"][:2]]
        self.p.foes.odds, self.p.notes.base_tile = lambda *_a, **_k: 12, lambda: None
        self.p.mind.judge = lambda *_a, **_k: "turn_back"
        foes = [{"name": "zombie", "dist": abs(dx), "dx": dx, "dy": 0, "health": "|||||"} for dx in [0] + [48] * 20]
        with self.assertRaises(Stop):
            self.p.combat.turn_back_from(s, foes)
        power = {tuple(h[:2]): h[2] for h in self.p.notes.trips["hazards"]}
        self.assertEqual({(here[0], here[1]), (here[0] + 2, here[1])}, set(power))
        self.assertGreater(power[here[0] + 2, here[1]], 15 * power[here[0], here[1]])
        with self.assertRaises(Stop):  # seen a second time it is not twice as many
            self.p.combat.weighed = 0
            self.p.combat.turn_back_from(s, foes)
        self.assertEqual(2, len(self.p.notes.trips["hazards"]))

    def test_few_are_no_question(self):
        self.assertEqual(0, self.meet(.5, 10))


class InTheDark(unittest.TestCase):
    """Aug 4: at 22 and 29 m a runner and a SWAT zombie had not been counted, for it was dark, and he walked into both."""
    def setUp(self):
        self.g = Game()
        self.g.minutes = 23 * 60.
        self.p, self.counted = pilot(self.g), []
        self.p.foes.odds = lambda _s, foes, **_k: self.counted.append(len(foes)) or 0
        self.foes = [{"name": "zombie runner", "dist": 14, "dx": 14, "dy": 0, "health": "|||||"}]

    def test_far_ones_see_nothing_but_those_coming_nearer_count(self):
        self.p.combat.turn_back_from(self.p.game.state(), self.foes)
        self.p.combat.turn_back_from(self.p.game.state(), self.foes, True)
        self.assertEqual([0, 1], self.counted)

    def test_the_walk_says_that_one_came_nearer(self):
        said = []
        self.p.guard.off = 1
        self.p.combat.turn_back_from = lambda _s, _foes, nearing=False: said.append(nearing)
        ways = iter([{"ok": True, "stopped": "a hostile is now 23 m away: zombie runner"}, {"ok": True}])
        self.p.walking.travel = lambda *_a, **_k: self.g.s["pos"].__setitem__(0, self.g.s["pos"][0] + 9) or next(ways)
        self.p.walking.past_fences = lambda _goal: None
        self.p.walking.go("5 8")
        self.assertEqual([False, True], said)


if __name__ == "__main__":
    unittest.main()
