"""Aug 5: the rifle went into the pack for a shrieker, and was still there when the soldier and the runner came."""
from pilot.fight import Fight

from .fake import ZOMBIE
from .test_chased import COP
from .test_fight import AFight as Turns

M4 = "M4 carbine+1"


class RifleBack(Turns):
    """Not the tests of the other one again, only its helpers."""

    def setUp(self):
        super().setUp()
        self.wielded, self.rounds = [], 30
        self.p.gear.wield = lambda name: self.wielded.append(name) or self.g.s.update(wielding=name) or True
        self.p.gear.recover = lambda name: self.p.gear.wield(name)
        self.p.guns.at_hand = lambda: [(self.rounds, M4)] if self.rounds else []
        self.p.body.treat = lambda *_a, **_k: None

    def over(self, gun=M4):
        fight = Fight(self.p.combat, 15)
        fight.gun, fight.moves, fight.last, fight.nearest = gun and self.p.guns.plain(gun), ["take_weapon", "hit_1"], 1, "shrieker zombie"
        self.g.s["wielding"] = "|. meat cleaver"
        fight.wrap_up()
        return self.wielded

    def test_after_the_fight_the_rifle_is_in_hand_again(self):
        self.assertEqual([self.p.guns.plain(M4)], self.over())

    def after(self, *foes):
        """The fight is won, with these still in sight: whether he goes to the dead, and what he weighed before."""
        gone = []
        self.p.combat.search_the_dead = type(self.p.combat).search_the_dead.__get__(self.p.combat)
        self.p.combat.weighed, self.g.s["creatures"] = 3.5, [{**ZOMBIE, **f} for f in foes]
        fight = Fight(self.p.combat, 15)
        fight.moves, fight.news = ["hit_1"], lambda: ["The zombie hunter dies!"]
        self.g.events[:] = [("look 5 corpse", lambda _g: gone.append(1))]
        fight.wrap_up()
        return bool(gone), self.p.combat.weighed

    def test_the_dead_wait_while_a_quick_one_is_in_sight(self):
        """Aug 6: bent over the first hunter, 18 m from the second one."""
        self.assertFalse(self.after({"name": "zombie hunter", "dist": 18, "dx": 18, "pace": 1.6})[0])
        self.assertTrue(self.after({"dist": 18, "dx": 18, "pace": .7})[0])
        self.assertTrue(self.after()[0])

    def test_after_a_kill_the_danger_is_weighed_anew(self):
        self.assertEqual(0, self.after()[1])

    def test_no_pulping_while_a_quick_one_is_in_sight(self):
        for pace, waits in ((1.6, True), (.7, False)):
            self.g.s["creatures"] = [{**ZOMBIE, "dist": 25, "dx": 25, "pace": pace}]
            self.assertEqual(waits, self.p.combat.beset())

    def test_not_when_it_is_empty_or_was_never_in_hand(self):
        self.rounds = 0
        self.assertEqual([], self.over())
        self.rounds = 30
        self.assertEqual([], self.over(None))

    def test_a_quick_one_behind_a_slow_one_is_reason_to_draw_too(self):
        self.stance = "leave"
        self.p.foes.odds = self.odds_of
        slow = {**COP, "name": "zombie child", "dist": 6, "dx": 6, "pace": .7}
        _fight, t = self.turn(slow, {**COP, "dist": 8, "dx": 8}, outside=True, wielding="|. meat cleaver")
        self.assertTrue(t.chased)
        self.assertIn("draw_gun", t.options)

    def test_no_other_club_while_the_rifle_is_loaded(self):
        armed = []
        self.p.gear.arm = lambda hard, tired, **_k: armed.append(hard)
        self.g.s["wielding"] = "|. meat cleaver"
        soldier = {"name": "zombie soldier", "dist": 6, "dx": 6, "harm": .2}
        self.p.gear.suit([soldier])
        self.assertEqual([], armed)
        self.rounds = 0
        self.p.gear.suit([soldier])
        self.assertEqual([True], armed)

    def test_the_blade_that_hurts_it_is_taken_up_at_close_quarters_too(self):
        """Aug 6: the hatchet did 1 a second to a SWAT zombie, and the bayonet that killed it lay two steps off."""
        armed, self.rounds, answer = [], 0, self.p.game.ask
        self.p.gear.arm = lambda hard, tired, **_k: armed.append(hard)
        line = "{} ({}): damage per second Best 9, Vs. Agile 6.6, Vs. Armored 0.2, against the SWAT zombie here {}, 75 moves, 1.4% of stamina per blow"
        swat = {"name": "SWAT zombie", "dist": 1, "dx": 1, "harm": 1.1}
        for there, taken in ((2.0, []), (6.5, [True])):
            self.p.game.ask = lambda q, there=there: {"weapons": [line.format("hatchet", "wielded", 1.1), line.format("Army bayonet", "nearby", there)]} \
                if q == "gear" else answer(q)
            self.p.gear.suit([swat])
            self.assertEqual(taken, armed)


del Turns
