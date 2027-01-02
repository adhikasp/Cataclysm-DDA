"""Aug 6, 12:11: he had gone into hiding, went out again to count the water and had the runner behind him on the way back. The rifle
was shot empty with three upon him; it went into the bag for 17 seconds, and then the hatchet struck the one in the vest, a point a
blow. Thirteen rounds were in the holster all the while."""
from .test_fight import AFight as Turns
from .test_hammered import Behind

SWAT = {"name": "SWAT zombie", "dist": 1, "dx": 0, "dy": 1, "health": "|||", "harm": 1.0}
BRAINLESS = {"name": "brainless zombie", "dist": 1, "dx": -1, "health": "|||||", "harm": 14.5}


class SideGun(Turns):
    def upon_him(self, *foes, guns=((13, "compact service handgun"),), moves=(), weapon="hatchet", **state):
        self.p.guns.at_hand = lambda: list(guns)
        self.p.guns.aims = lambda: ({}, "")
        self.p.gear.carried = lambda _name: True
        self.p.gear.for_blows = lambda: weapon
        fight, t = self.turn(*foes, **{"wielding": "M4 carbine+1", "outside": False, **state})
        fight.moves = list(moves)
        return fight, t

    def test_with_the_rifle_empty_the_pistol_is_pulled(self):
        self.odds = .9
        fight, t = self.upon_him(BRAINLESS, SWAT, moves=["break_free"] * 2, effects=["Grabbed (torso)"])
        self.assertEqual("draw_side_gun", self.rule(fight, t))
        self.assertIn("13 rounds", t.options["draw_side_gun"])

    def test_with_the_hatchet_in_hand_too_when_it_goes_badly(self):
        self.odds = 1.5
        fight, t = self.upon_him(BRAINLESS, SWAT, wielding="hatchet", effects=["Grabbed (torso)"], moves=["take_weapon", "break_free", "break_free"])
        self.assertEqual("draw_side_gun", self.rule(fight, t))
        self.odds = .5  # the rounds are for what blows do not settle
        fight, t = self.upon_him(BRAINLESS, wielding="hatchet")
        self.assertTrue(self.rule(fight, t).startswith("hit"))
        fight, t = self.upon_him(SWAT, wielding="hatchet")
        self.assertEqual("draw_side_gun", self.rule(fight, t))

    def test_none_without_rounds(self):
        fight, t = self.upon_him(BRAINLESS, SWAT, guns=())
        self.assertNotIn("draw_side_gun", t.options)

    def test_the_blow_goes_where_it_does_harm(self):
        self.odds = .5
        fight, t = self.upon_him(SWAT, BRAINLESS, guns=(), wielding="hatchet")
        k = self.rule(fight, t)
        self.assertIn("brainless", t.options[k])
        self.assertIn("hardly hurt", t.options[next(o for o in t.options if "SWAT" in t.options[o])])

    def change(self, *foes):
        menu = {"entries": ["1: Store in nylon bag | 1700", "2: Drop item | 0"]}
        self.g.s.update(wielding="M4 carbine+1", creatures=list(foes))
        ask, do, picked = self.p.game.ask, self.p.game.do, []
        self.p.game.ask = lambda line, *a, **k: {"ok": True, "menu": menu} if line.startswith("wield") else ask(line, *a, **k)
        self.p.game.do = lambda line, *a, **k: picked.append(line) or {"ok": True} if line.startswith("pick") else do(line, *a, **k)
        self.p.gear.wield("hatchet")
        self.p.game.ask, self.p.game.do = ask, do
        return picked

    def test_beside_an_enemy_the_old_weapon_is_dropped_and_remembered(self):
        from .fake import ZOMBIE
        self.assertEqual(["pick Store in nylon bag"], self.change())
        self.assertEqual([], self.p.loose.open)
        self.assertEqual(["pick Drop item"], self.change({**ZOMBIE, **BRAINLESS}))
        self.assertEqual([["M4 carbine+1"]], [e["what"] for e in self.p.loose.open])


class InHiding(Behind):
    def test_just_gone_into_hiding_he_does_not_go_out_to_count_water(self):
        s = self.p.game.ask("state")
        self.p.foes.stalked, self.p.refuge.kept_in = lambda _s: False, lambda _s: ""
        self.p.house.in_den = lambda _s: True
        self.assertFalse(self.p.house.shut_in(s))
        self.p.house.put_off = "the zombie runner is 17 m off"
        self.assertTrue(self.p.house.shut_in(s))
        self.p.house.home = lambda *_a: self.fail("out of hiding to count water")
        self.p.water.litres()


for name in [n for n in dir(Turns) if n.startswith("test_")]:  # those run where they stand
    setattr(SideGun, name, None)
del Turns, Behind
