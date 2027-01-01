"""A fight, turn by turn: which moves there are, which one the rule takes, and when it is asked further up."""
import unittest

from pilot.fight import Fight, Turn
from pilot.moves import MOVES

from .fake import ZOMBIE, Game, pilot
from .test_mind import Model


class AFight(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.p.guard.off = 1  # a fight looks after the enemies itself
        self.p.mind.decider = Model(None, 0)  # no answer: the rule's choice is taken
        self.p.mind.breaker, self.up = True, []
        self.p.mind.handback = self.handback
        self.p.combat.encounter = lambda *_a: (self.stance, False)
        self.stance, self.blows = "fight", 0
        self.p.combat.strike = self.strike
        self.p.combat.search_the_dead = self.p.body.treat = lambda: None
        self.p.foes.odds = lambda *_a: self.odds
        self.odds, self.dies_after = .3, 3

    def handback(self, kind, why, options, text="", rule=None):
        self.up.append((why, list(options)))
        return ["go", 1]

    def strike(self, _foe):
        self.blows += 1
        self.g.minutes += .05
        if self.blows == self.dies_after:
            self.g.quiet()

    def turn(self, *foes, **state):
        """A turn with these enemies, made to be looked at only."""
        self.g.s["creatures"] = [{**ZOMBIE, **f} for f in foes]
        self.g.s.update(state)
        fight = Fight(self.p.combat, 20)
        t = fight.look()
        self.assertIsInstance(t, Turn)
        fight.weigh(t)
        t.stance, t.plods, t.options, t.calls = self.stance, False, {}, {}
        for possible in MOVES:
            for key, text, call in possible(fight, t):
                t.options[key], t.calls[key] = text, call
        t.every = dict(t.options)
        fight.keep_to(t)
        t.away = next((k for k in ("go_home", "walk_away", "run_away") if k in t.options), None)
        return fight, t

    def rule(self, fight, t):
        return next(k for k in fight.rules(t) if k)

    def test_struck_until_it_is_dead(self):
        self.g.enemy(dist=1, dx=1)
        self.assertIsNone(Fight(self.p.combat, 20).run())
        self.assertEqual((3, 3), (self.blows, self.p.combat.turns_fought))
        self.assertEqual([], self.up)

    def test_nobody_near_is_no_fight(self):
        self.g.enemy(dist=30, dx=30)
        Fight(self.p.combat, 20).run()
        self.assertEqual(0, self.blows)

    def test_the_weakest_first(self):
        fight, t = self.turn({"dist": 1, "dx": 1}, {"dist": 1, "dx": -1, "health": "|"})
        self.assertEqual("hit_2", self.rule(fight, t))

    def test_a_held_hand_is_freed_first(self):
        fight, t = self.turn({"dist": 1, "dx": 1}, effects=["Grabbed (right hand)"])
        self.assertEqual("break_free", self.rule(fight, t))

    def test_what_was_decided_is_kept_to(self):
        self.stance = "leave"
        _fight, t = self.turn({"dist": 5, "dx": 5}, outside=True)
        self.assertTrue(self.p.combat.LEAVING & set(t.options))
        self.assertFalse([k for k in t.options if k.startswith(("hit", "wait", "approach"))])
        self.stance = "fight"
        _fight, t = self.turn({"dist": 5, "dx": 5}, outside=True)
        self.assertNotIn("carry_on", t.options)

    def doubt(self, foes, moves=10, said=None, sure=0, asked_hp=5, **state):
        fight, t = self.turn(*foes, **state)
        fight.moves, fight.asked_hp, self.p.mind.decider.said, self.p.mind.decider.sure = ["hit_1"] * moves, asked_hp, said, sure
        return fight.doubt(t, self.rule(fight, t))

    def test_an_easy_one_is_not_asked_about(self):
        self.assertIsNone(self.doubt([{"dist": 1, "dx": 1}]))

    def test_health_going_is_asked_about(self):
        self.assertIn("it goes badly", self.doubt([{"dist": 1, "dx": 1}], hp={**self.g.s["hp"], "torso": "|||"}))

    def test_rule_and_unsure_model_at_odds_is_asked_about(self):
        self.odds = 1.2
        foes = [{"dist": 1, "dx": 1}, {"dist": 1, "dx": -1}]
        self.assertIn("unclear", self.doubt(foes, said="walk_away", sure=.2))
        self.assertIsNone(self.doubt(foes, said="walk_away", sure=.9))

    def test_the_answer_is_what_is_done(self):
        """Whoever watches says a move and how often: that is made, whatever rule and model say."""
        fight, t = self.turn({"dist": 1, "dx": 1}, hp={**self.g.s["hp"], "torso": "|||"})
        fight.moves, fight.asked_hp = ["hit_1"] * 5, 5
        self.p.mind.handback = lambda *_a: ["wait", 3]
        t.every["wait"] = "wait"
        self.assertEqual("wait", fight.choose(t))
        self.assertEqual(["wait", "wait"], fight.orders)


if __name__ == "__main__":
    unittest.main()
