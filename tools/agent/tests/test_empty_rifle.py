"""Aug 6: the rifle was shot empty, 17 rounds in the pistol in the pouch, a bayonet in the vest. He waited while it came, then
struck with the rifle, five seconds a blow and no harm done, and tried a stun gun without a battery."""
from .fake import ZOMBIE
from .test_fight import AFight as Turns


class EmptyRifle(Turns):
    """Not the tests of the other one again, only its helpers."""

    def out_of_rounds(self, foe, weapon="Army bayonet", pistol=True, charges=None, **state):
        self.p.guns.at_hand = lambda: [(17, "Glock 17 pistol")] * pistol
        self.p.gear.carried = lambda _name: True
        self.p.gear.for_blows = lambda: weapon
        ask = self.p.game.ask

        def told(line, *a, **k):
            if line == "inv stun gun":
                return {"ok": True, "inventory": ["turnout trousers > 9 items: pocket watch, stun gun"]}
            if line == "info stun gun":
                return {"ok": True, "info": "Form factors: medium battery" + (f"  Charges: {charges}" if charges is not None else "")}
            return ask(line, *a, **k)
        self.p.game.ask = told
        return self.turn(foe, **{"wielding": "M4 carbine", "outside": True, **state})

    def test_the_loaded_pistol_is_drawn_while_it_is_still_far(self):
        self.odds = .6
        fight, t = self.out_of_rounds({"dist": 6, "dx": 6})
        self.assertEqual("draw_gun", self.rule(fight, t))

    def test_for_a_weak_one_the_blade_and_not_the_rounds(self):
        fight, t = self.out_of_rounds({"dist": 6, "dx": 6})
        self.assertEqual("take_weapon", self.rule(fight, t))
        fight, t = self.out_of_rounds({"dist": 6, "dx": 6}, weapon=None)
        self.assertEqual("draw_gun", self.rule(fight, t))  # nothing else to strike with

    def test_no_blows_with_the_empty_rifle(self):
        for state in ({}, {"effects": ["Grabbed (torso)"]}):
            with self.subTest(**state):
                fight, t = self.out_of_rounds({"dist": 1, "dx": 1}, **state)
                fight.moves = ["break_free"] * 2
                self.assertEqual("take_weapon", self.rule(fight, t))
                self.assertIn("as a club", t.options["hit_1"])

    def test_it_counts_as_a_poor_club(self):
        foe, s = [{**ZOMBIE, "dist": 2, "dx": 2}], self.g.reply()
        bar, rifle = (self.odds_of({**s, "wielding": w}, foe, loaded=False) for w in ("crowbar", "M4 carbine"))
        self.assertGreater(rifle, 1.5 * bar)

    def test_a_stun_gun_needs_a_battery(self):
        for charges, offered in ((None, False), (0, False), (1, False), (2, True), (56, True)):
            with self.subTest(charges=charges):
                _fight, t = self.out_of_rounds({"dist": 1, "dx": 1}, charges=charges)
                self.assertEqual(offered, "zap_1" in t.options)

    def test_hurt_or_out_of_rounds_his_door_is_a_way_out_again(self):
        now = self.p.sky.hours(self.g.reply())
        for plight, wielding, ago, way in ((None, "crowbar", .2, False), ("badly hurt", "crowbar", .2, True), (None, "M4 carbine", .2, True),
                                           ("badly hurt", "M4 carbine", .02, False)):
            with self.subTest(plight=plight, wielding=wielding, ago=ago):
                self.p.refuge.plight, self.p.combat.sheltered = lambda _s: plight, now - ago
                self.p.guns.at_hand = lambda: []
                _fight, t = self.outside_his_door({"dist": 6, "dx": 6, "pace": .9}, wielding=wielding)
                self.assertEqual(way, "indoors" in t.options)


for name in [n for n in dir(Turns) if n.startswith("test_")]:  # those run where they stand
    setattr(EmptyRifle, name, None)
del Turns
