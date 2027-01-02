"""Aug 22: a tough zombie had hold of her, and blows with the club did it no harm. The loaded carbine hung on her back and was not offered;
once it was in hand and had hit twice, the rule laid it down for a pocket knife."""
from .test_fight import AFight as Turns

TOUGH = {"name": "tough zombie", "dist": 1, "dx": 1, "health": "|||||", "harm": .2}


class ArmsLength(Turns):
    """Not the tests of the other one again, only its helpers."""

    def slung(self, foe=TOUGH, **state):
        self.p.guns.at_hand = lambda: [(7, "H&K USC 45 carbine+1")]
        self.p.guns.aims = lambda: ({}, "")
        self.p.gear.carried = lambda _name: True
        self.odds = 2
        self.stance = "fight"
        return self.turn(foe, **{"wielding": "large wooden club", "outside": True, **state})

    def test_the_gun_on_the_back_when_blows_do_nothing(self):
        for effects in ([], ["Grabbed (torso)"]):
            with self.subTest(effects=effects):
                fight, t = self.slung(effects=effects)
                fight.moves = ["break_free"] * 2
                self.assertEqual("draw_gun", self.rule(fight, t))
                self.assertIn("at arm's length", t.options["draw_gun"])

    def test_not_with_an_arm_held_nor_when_blows_are_felt(self):
        self.assertNotIn("draw_gun", self.slung(effects=["Grabbed (left arm)"])[1].options)
        self.assertNotIn("draw_gun", self.slung({**TOUGH, "harm": 6})[1].options)

    def test_what_cannot_be_outrun_nor_beaten_by_blows_is_shot(self):
        """Aug 27: a smoldering stallion was there within two seconds; the carbine stayed on her back, and she waited with the spear."""
        horse = {"name": "smoldering stallion", "dx": 1, "health": "|||||", "harm": .9, "pace": 2.2}
        for dist in (1, 5):
            with self.subTest(dist=dist):
                fight, t = self.slung({**horse, "dist": dist}, wielding="fire-hardened wooden spear")
                self.p.foes.odds = lambda *_a, loaded=None, **_k: 3.3 if loaded else 12.4
                fight.weigh(t)
                from pilot.moves import MOVES
                t.options = {key: text for possible in MOVES for key, text, _call in possible(fight, t)}
                self.assertTrue(t.caught)
                self.assertIn("cannot be outrun", t.options["draw_gun"])
                self.assertEqual("draw_gun", self.rule(fight, t))

    def knife(self, **state):
        self.p.foes.odds = lambda *_a, **_k: .5
        self.p.gear.for_blows = lambda: "pocket knife"
        fight, t = self.with_rifle(60, TOUGH, rounds=4, **state)
        fight.weapon = "pocket knife"
        fight.weigh(t)
        from pilot.moves import MOVES
        t.options = {key: text for possible in MOVES for key, text, _call in possible(fight, t)}
        return fight, t

    def test_who_has_no_strength_for_blows_keeps_the_gun(self):
        self.assertIn("take_weapon", self.knife()[1].options)
        for state in ({"lowered_stats": {"str": 4}}, {"hp": {**self.g.s["hp"], "right leg": "|"}}):
            with self.subTest(**state):
                fight, t = self.knife(**state)
                self.assertNotIn("take_weapon", t.options)
                self.assertRegex(self.rule(fight, t), "^shoot")
            self.g.s.pop("lowered_stats", None)

    def test_one_shot_from_the_end_the_gun_is_not_changed_for_a_knife(self):
        """Aug 26: a zombie cow with one bar left at arm's length, six rounds and a sure hit: the carbine fell to the ground."""
        self.p.foes.odds = lambda *_a, **_k: .5
        self.p.gear.for_blows = lambda: "pocket knife"
        for foe in ({**TOUGH, "name": "zombie cow", "health": "|", "pace": 1.04}, {**TOUGH, "name": "zombie dog", "pace": 2}):
            with self.subTest(foe=foe["name"]):
                fight, t = self.with_rifle(100, foe, rounds=6)
                fight.weapon = "pocket knife"
                fight.weigh(t)
                from pilot.moves import MOVES
                t.options = {key: text for possible in MOVES for key, text, _call in possible(fight, t)}
                self.assertNotIn("take_weapon", t.options)
                self.assertRegex(self.rule(fight, t), "^shoot")


for name in [n for n in dir(Turns) if n.startswith("test_")]:  # those run where they stand
    setattr(ArmsLength, name, None)
del Turns
