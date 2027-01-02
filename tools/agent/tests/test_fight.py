"""A fight, turn by turn: which moves there are, which one the rule takes, and when it is asked further up."""
import unittest

from pilot.fight import Fight, Turn
from pilot.moves import MOVES, draw_gun, take_weapon, zap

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
        self.odds_of, self.p.foes.odds = self.p.foes.odds, lambda *_a, **_k: self.odds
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
        t.away = next((k for k in fight.AWAY if k in t.options), None)
        return fight, t

    def slow(self, moves):
        """With this many moves for each blow."""
        ask = self.p.game.ask
        self.p.game.ask = lambda line: {"info": f"Adjusted moves per attack: {moves}\n"} if line.startswith("info") else ask(line)

    def test_blows_that_take_six_seconds_make_it_a_losing_fight(self):
        odds = {}
        for moves in (90, 420):
            self.slow(moves)
            odds[moves] = self.odds_of({**self.p.game.state(), "wielding": "|. hatchet", "speed": 70}, [{**ZOMBIE, "dist": 1, "dx": 1, "harm": 4}])
        self.assertGreater(odds[420], 2.5 * odds[90])

    def test_whoever_watches_is_told_when_the_arms_hardly_obey(self):
        for moves, told in ((90, False), (420, True)):
            self.slow(moves)
            fight, t = self.turn({"dist": 1, "dx": 1}, wielding="|. hatchet", speed=70)
            fight.asked_hp = self.p.body.worst_hp(t.s)
            self.assertEqual(told, "hardly obey" in str(fight.doubt(t, "hit_1")), moves)
            self.assertIsNone(fight.doubt(t, "hit_1"))  # once is enough

    def test_behind_his_window_he_lets_them_come(self):
        """Aug 6: "approach" had him open the next window to climb out to a zombie."""
        for there in (False, True):
            rows = [list("." * 41) for _ in range(41)]
            for x in range(18, 25):
                for y in range(17, 24):
                    rows[y][x] = "#" if x in (18, 24) or y in (17, 23) else "."
            rows[20][20] = "@"
            rows[20][24] = "'"
            if there:  # a step behind it, and not in the middle of the room
                rows = [row[3:] + list("...") for row in rows]
            t = self.turn({"dist": 7, "dx": 7, "dy": 0}, outside=False, map=["".join(r) for r in rows])[1]
            self.assertEqual(there, "approach" not in t.options, t.options)
            self.assertIn("wait", t.options)

    def near_his_den(self, *foes):
        """A room with the door of the small den in its north wall, three steps from him; open to the south."""
        rows = [list("." * 41) for _ in range(41)]
        for y in range(14, 27):
            for x in (15, 25):
                rows[y][x] = "#"
        for x in range(15, 26):
            rows[18][x] = rows[14][x] = "#"
        for y in range(14, 19):
            rows[y][19] = rows[y][22] = "#"
        rows[18][20] = "'"
        rows[20][20] = "@"
        return self.turn(*foes, outside=False, map=["".join(r) for r in rows])

    def test_the_door_of_the_den_is_a_narrow_place_with_one_close_behind_him(self):
        """Aug 6: two steps from it, the zombie three: it was no longer offered, and he ran out of the house to six others."""
        foes = {"dist": 2, "dx": 2, "dy": 1, "pace": .9}, {"name": "acidic zombie", "dist": 6, "dx": -4, "dy": 6, "pace": .9}
        t = self.near_his_den(*foes)[1]
        self.assertIn("narrow_place", t.options)
        self.assertLess(t.gap[2], self.g.s["pos"][1])
        t = self.near_his_den({"dist": 2, "dx": 1, "dy": -1, "pace": .9}, foes[1])[1]
        self.assertFalse(t.gap and t.gap[0] <= 3, "that one is there before him")

    def test_the_stairs_to_the_den_and_not_the_door_to_the_street(self):
        """Aug 27: a cow at the open west door, the stairs four steps behind her; out of the front door she ran, and it came around."""
        x, y, z = self.g.s["pos"]
        trips = self.p.notes.trips
        trips.update(stairs={f"{x + 4},{y},{z}": -1}, doors=[[x, y - 2]])
        den = [x + 1, y + 2, z - 1]
        self.p.notes.den_tile, self.p.notes.base_tile = lambda: den, lambda: [x, y, z]
        self.p.air.fouled = lambda _at: False
        cow = {"name": "zombie cow", "dist": 6, "dx": -6, "dy": 0, "pace": 1.04}
        fight, t = self.near_his_den(cow)
        self.assertIn("4 steps to the stairs, down", t.options["to_den"])
        self.assertFalse({"indoors", "walk_away", "run_away"} & set(t.options), t.options)
        t.odds = 9
        self.assertEqual("to_den", fight.choose(t))
        for foe in {"dx": 5, "dist": 5, "pace": 1.04}, {"dx": -1, "dist": 1, "pace": 1.9}:
            self.assertNotIn("to_den", self.near_his_den({**cow, **foe})[1].options, "it is there first")
        den[2] = z
        self.assertNotIn("to_den", self.near_his_den(cow)[1].options)

    def test_no_shelter_behind_the_door_to_the_street(self):
        x, y, _z = self.g.s["pos"]
        doors = [(3, (x, y - 2, "open door"), (x, y - 3)), (5, (x + 4, y, "door"), (x + 5, y))]
        self.p.house.shelters = lambda _s, _reach=7: iter(doors)
        self.p.notes.trips["doors"] = [[x, y - 2]]
        for outside, steps in (False, 5), (True, 3):
            self.assertEqual(steps, self.p.house.shelter({**self.g.s, "outside": outside})[0])

    def test_down_the_stairs_and_the_door_shut(self):
        house, (x, y, z), did, do = self.p.house, self.g.s["pos"], [], self.p.game.do
        self.p.notes.den_tile = lambda: [x + 1, y + 2, z - 1]

        def act(line):
            did.append(line)
            if line == "act LEVEL_DOWN":
                self.g.s["pos"] = [*self.g.s["pos"][:2], z - 1]
            return do(line)

        def press_on(to, _steps):
            self.g.s["pos"] = [*to, z]
            return True
        self.p.game.do, self.p.walking.press_on = act, press_on
        house.own_door = lambda: did.append("door")
        self.assertTrue(house.flee_to_den((x + 4, y), -1, 7))
        self.assertIn("door", did)
        self.assertEqual(z - 1, self.g.s["pos"][2])
        self.p.walking.press_on = lambda *_a: False
        self.g.s["pos"] = [x, y, z]
        self.assertFalse(house.flee_to_den((x + 4, y), -1, 7))

    def walk_with_newcomers(self, dist):
        """Seven steps, and after every second one more zombie comes into view at that distance."""
        pos, legs = self.g.s["pos"], []

        def steps_to(s, to, _steps):
            left = to[0] - s["pos"][0]
            step = min(left, 2)
            self.g.s["pos"] = [s["pos"][0] + step, *pos[1:]]
            self.g.s["creatures"] = [{**c, "dx": c["dx"] - step} for c in self.g.s["creatures"]]
            self.p.walking.refused = ""
            if left > 2:
                self.g.s["creatures"].append({**ZOMBIE, "dist": dist, "dx": -dist, "dy": 9 * len(legs)})
                self.p.walking.refused = "a new hostile came into view: zombie"
            legs.append(step)
            return True
        self.p.walking.steps_to, self.g.s["creatures"] = steps_to, []
        self.assertTrue(self.p.walking.press_on([pos[0] + 7, pos[1]], 9))
        return sum(legs)

    def test_what_comes_into_view_far_off_does_not_stop_him_short_of_his_door(self):
        self.assertEqual(7, self.walk_with_newcomers(24))

    def test_what_comes_into_view_close_by_does(self):
        self.assertEqual(2, self.walk_with_newcomers(6))

    def by_his_window(self, kind):
        """Outside, two steps from a window of a small house."""
        rows = [list("." * 41) for _ in range(41)]
        for x in range(12, 19):
            for y in range(17, 24):
                rows[y][x] = "#" if x in (12, 18) or y in (17, 23) else "."
        rows[20][18] = '"'
        reply = self.g.__class__.__call__
        window = {"dx": -2, "dy": 0, "name": kind}
        self.p.game.ask = lambda line: {**reply(self.g, line), "features": [window]} if line == "look 14 window" else reply(self.g, line)
        foes = [{"dist": 9, "dx": 9, "dy": d, "pace": 1.6} for d in (-2, 2)]
        return self.turn(*foes, outside=True, map=["".join(r) for r in rows])[1]

    def outside_his_door(self, *foes, **state):
        """Where death No. 7 began: he stands six steps from the door in the east wall of his house."""
        rows = [list("." * 41) for _ in range(41)]
        for x in range(2, 15):
            for y in range(10, 27):
                rows[y][x] = "#" if x in (2, 14) or y in (10, 26) else "."
        rows[18][14] = "+"
        self.p.notes.trips["doors"] = [[100, 98]]
        self.p.notes.base_file.write_text("[92, 100, 0]")
        return self.turn(*foes, pos=[106, 100, 0], outside=True, map=["".join(r) for r in rows], **state)

    CHASE = {"name": "zombie child", "dist": 6, "dx": 6, "dy": 6, "pace": 1.4}, {"dist": 14, "dx": 14, "dy": -9, "pace": 1.1}

    def rule(self, fight, t):
        return next(k for k in fight.rules(t) if k)

    def test_what_only_swims_is_left_in_the_water(self):
        """An undead shark at 70 times her strength held her at the river bank: she stood there and stabbed at it, when six steps
        inland were the end of it."""
        rows = ["." * 20 + "-" * 3 + "~" * 18 for _ in range(41)]
        shark = {"name": "jawed terror", "dist": 1, "dx": 1, "dy": 0, "pace": 2.3}
        self.g.s["creatures"] = [{**ZOMBIE, **shark}]
        self.g.s.update(outside=True, map=rows, standing_on="shallow water")
        x = self.g.s["pos"][0]
        self.assertNotIsInstance(Fight(self.p.combat, 20).look(), Turn)
        self.assertLessEqual(self.g.s["pos"][0], x - 2)
        self.assertEqual(self.blows, 0)
        self.g.s["creatures"] = [{**ZOMBIE, **shark, "dist": 5, "dx": 5}]
        self.assertTrue(self.p.foes.hostiles(self.g.s))  # still in the water with it
        self.g.s["standing_on"] = "the grass"
        self.assertFalse(self.p.foes.hostiles(self.g.s))

    def test_a_window_he_can_climb_through_is_a_narrow_place(self):
        """Aug 6: in the open against two hunters, three steps from his own open window, and only "approach" and "wait" to choose from."""
        for kind in ("open window with curtains", "empty window"):
            t = self.by_his_window(kind)
            self.assertIn("narrow_place", t.options, kind)
            self.assertLessEqual(t.gap[1], 98)

    def test_a_shut_window_is_none(self):
        self.assertNotIn("narrow_place", self.by_his_window("window with curtains").options)

    def test_his_own_door_is_nearer_than_they_are(self):
        self.odds, self.p.refuge.plight = 1.5, lambda _s: "has lost much blood"
        self.p.combat.encounter = lambda *_a: self.fail("nothing to weigh")
        self.stance = "leave"
        fight, t = self.outside_his_door(*self.CHASE)
        self.p.mind.pick = lambda *_a: self.fail("nor to pick")
        self.assertEqual(("indoors", "indoors"), (t.away, fight.choose(t)))
        shut, self.p.house.shut = [], lambda *door: shut.append(door) or ""
        t.calls["indoors"]()
        self.assertEqual(([99, 98], [(100, 98, "open")]), (self.g.s["pos"][:2], shut))

    def test_not_to_a_door_where_they_are_first(self):
        _fight, t = self.outside_his_door({"name": "zombie dog", "dist": 5, "dx": -5, "dy": 2, "pace": 1.8})
        self.assertNotIn("indoors", t.options)

    def test_hale_and_against_few_his_door_is_one_way_of_several(self):
        fight, t = self.outside_his_door({"dist": 6, "dx": 6, "pace": .9})
        self.assertIn("indoors", t.options)
        self.assertFalse(t.saved)
        self.assertNotEqual("indoors", self.rule(fight, t))

    def test_stopped_on_the_way_to_the_door_he_tries_again(self):
        _fight, t = self.outside_his_door(*self.CHASE)
        self.p.walking.steps_to = lambda *_a: self.g.s.update(pos=[103, 99, 0]) or True
        self.assertTrue(t.calls["indoors"]())
        self.assertIn("indoors", self.outside_his_door(*self.CHASE)[1].options)

    def dark_store(self, *foes, **state):
        """Where he walked out of a dark house past those who had not seen him: a room, an opening in the east wall, a wall across it."""
        rows = [list("." * 41) for _ in range(41)]
        for x in range(12, 27):
            for y in range(12, 29):
                rows[y][x] = "#" if x in (12, 26) or y in (12, 28) else "."
        rows[20][26] = "'"
        self.p.sky.clock = lambda *_a: 1.
        self.stance = "leave"
        return self.turn(*foes, pos=[100, 100, 0], map_radius=[20, 20], outside=False, map=["".join(r) for r in rows], **state)

    def test_in_a_dark_house_he_hides_instead_of_walking_out(self):
        fight, t = self.dark_store({"dist": 12, "dx": 12, "dy": 0})
        self.assertEqual(("hide", "hide"), (t.away, self.rule(fight, t)))
        went = []
        self.p.walking.steps_to = lambda _s, to, _n: went.append(to) or self.g.quiet() or True
        self.assertTrue(t.calls["hide"]())
        self.assertNotEqual(100, went[0][1])  # out of the line through the door
        self.assertTrue(94 <= went[0][0] <= 105)  # and not through it

    def test_no_hiding_from_what_is_near_or_in_the_open_or_by_day(self):
        self.p.gear.torch = True  # its light is on already
        self.assertNotIn("hide", self.dark_store({"dist": 5, "dx": 5, "dy": 0})[1].options)
        self.assertNotIn("hide", self.turn({"dist": 12, "dx": 12}, outside=True)[1].options)
        self.p.sky.clock = lambda *_a: 12.
        self.assertNotIn("hide", self.turn({"dist": 12, "dx": 12}, outside=False)[1].options)

    def test_found_out_he_stops_hiding(self):
        _fight, t = self.dark_store({"dist": 12, "dx": 12, "dy": 0})
        self.p.walking.steps_to = lambda *_a: self.g.s["creatures"][0].update(dist=5, dx=5) or True
        self.assertIs(False, t.calls["hide"]())

    def test_an_empty_stun_gun_is_tried_once(self):
        guns, said = self.p.guns, ["Your stun gun has 0 charges, but needs 2."]
        ask, guns.game = guns.game, type("G", (), {"ask": lambda _s, line: self.g.asked.append(line) or {"ok": True, "category": "DEFAULTMODE", "messages": said}})()
        self.assertFalse(guns.zap({"dx": 1, "dy": 0}))
        guns.game = ask
        self.assertTrue(guns.drained)
        self.assertNotIn("act QUIT", self.g.asked)
        fight, t = self.turn({"dist": 1, "dx": 1}, wielding="nothing")
        fight.stunner = True
        self.assertEqual([], list(zap(fight, t)))
        guns.drained = False
        self.assertEqual(1, len(list(zap(fight, t))))

    def test_struck_until_it_is_dead(self):
        self.g.enemy(dist=1, dx=1)
        self.assertIsNone(Fight(self.p.combat, 20).run())
        self.assertEqual((3, 3), (self.blows, self.p.combat.turns_fought))
        self.assertEqual([], self.up)

    def test_nobody_near_is_no_fight(self):
        self.g.enemy(dist=30, dx=30)
        Fight(self.p.combat, 20).run()
        self.assertEqual(0, self.blows)

    def test_what_swings_back_and_forth_behind_a_fence_is_left_alone(self):
        fight, way = Fight(self.p.combat, 20), [3, 2, 3, 3, 2, 3, 2, 3, 2, 3, 2]
        for i, d in enumerate(way):
            self.g.enemy(dist=d, dx=d)
            how = fight.look()
            if how == "alone":
                break
            fight.moves.append(("wait", "approach")[i % 2])
        self.assertEqual("alone", how)

    def test_a_long_weapon_stabs_first(self):
        fight, t = self.turn({"dist": 2, "dx": 2}, reach=2)
        self.assertEqual("stab", self.rule(fight, t))
        _fight, t = self.turn({"dist": 2, "dx": 2}, reach=1)
        self.assertNotIn("stab", t.options)

    def test_with_full_breath_a_run_is_offered_from_something_quick_still_far(self):
        self.p.house.way_out = lambda _s, _foes, run=False, past=(): [(5, 0, 0)] if run else []
        self.p.foes.pace = lambda c: 1.5
        for breath, offered in (("|||||", True), ("||", False)):
            fight = Fight(self.p.combat, 20)
            self.g.s["creatures"] = [{**ZOMBIE, "name": "amalgamation", "dist": 6, "dx": 6}]
            self.g.s["stamina"] = breath
            t = fight.look()
            fight.weigh(t)
            t.can_leave = False
            self.assertEqual(offered, any(k == "run_away" for possible in MOVES for k, *_ in possible(fight, t)))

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

    def test_a_loaded_gun_is_no_club(self):
        cop = {"name": "feral cop", "attitude": "hostile", "dist": 9, "health": "|||||", "harm": 4}
        bar = self.odds_of({**self.g.reply(), "wielding": "Halligan bar"}, [cop])
        gun = {**self.g.reply(), "wielding": "Glock carry pistol"}
        self.assertEqual(bar, self.odds_of(gun, [{**cop, "harm": .3}], loaded=True))
        self.assertEqual(bar, self.odds_of(gun, [{**cop, "harm": .3}]))
        self.assertGreater(self.odds_of(gun, [{**cop, "harm": .3}], loaded=False), 2 * bar)  # with no rounds it is one

    def test_his_own_weapon_comes_out_of_the_bags_again(self):
        self.p.guns.at_hand = lambda: [(2, "Glock carry pistol")]
        self.p.guns.aims = lambda: ({"Regular": (100, 60, "Good: 60%")}, "zombie")
        fight, t = self.turn({"dist": 9, "dx": 9}, wielding="Glock carry pistol")
        self.assertTrue(t.in_hand)
        self.assertIn("shoot_regular", t.options)
        fight.weapon = "crowbar"  # with which he came into this fight
        for carried in (True, False):
            self.p.gear.carried = lambda name: carried and name == "crowbar"
            self.assertEqual(carried, "take_weapon" in [key for key, _text, _call in take_weapon(fight, t)])

    def test_with_a_gun_in_hand_his_own_weapon_is_still_known(self):
        self.p.guns.at_hand = lambda: [(2, "Glock carry pistol")]
        self.p.guns.aims = lambda: ({"Regular": (100, 60, "Good: 60%")}, "zombie")
        self.p.gear.carried = lambda _name: True
        down = []
        self.p.gear.lighten = lambda: down.append("backpack") or []
        for weapons, own in (([(.4, "Halligan bar", "carried", 4)], "Halligan bar"), ([], "Glock carry pistol")):
            self.p.gear.weapons = lambda *_a: [(.2, "Glock carry pistol", "wielded", 1), *weapons]
            fight, t = self.turn({"dist": 1, "dx": 1}, wielding="Glock carry pistol")
            self.assertEqual(own, fight.weapon)
            # a weak one beside him: blows with his own weapon, a shot where he has none, but no blows with the gun
            self.assertEqual("take_weapon" if weapons else "shoot_regular", self.rule(fight, t))
            self.turn({"dist": 7, "dx": 7}, wielding="Glock carry pistol")
            self.assertEqual([] if weapons else ["backpack"], down)  # not the bag that it is in

    def test_on_a_walk_the_pack_with_the_rifle_stays_on(self):
        down = []
        self.p.gear.lighten = lambda: down.append("assault pack") or []
        ask = self.p.game.ask
        for inside, passing in (("M4 carbine+1", True), ("M4 carbine+1", False), ("crowbar", True)):
            down.clear()
            self.p.guard.passing = passing
            self.p.game.ask = lambda line, *a, **k: {"ok": True, "inventory": [f"++ assault pack > 2 items [5.9 of 66.2 L]: {inside}"]} \
                if line == "inv" else ask(line, *a, **k)
            self.turn({"dist": 7, "dx": 7})
            self.assertEqual([] if passing and "M4" in inside else ["assault pack"], down)

    def test_held_on_the_way_out_he_shoots_himself_free(self):
        self.p.guns.at_hand = lambda: [(2, "Glock carry pistol")]
        self.p.guns.aims = lambda: ({"Regular": (100, 60, "Good: 60%")}, "zombie")
        self.stance, self.odds = "leave", 1.7
        fight, t = self.turn({"dist": 1, "dx": 1}, wielding="Glock carry pistol", effects=["Grabbed (torso)"])
        self.assertEqual("shoot_regular", self.rule(fight, t))
        fight, t = self.turn({"dist": 1, "dx": 1}, effects=[])
        self.assertNotIn("shoot_regular", t.options)

    def with_rifle(self, chance, *foes, rounds=30, said=(), moves=(), **state):
        self.p.guns.at_hand = lambda: [(rounds, "M4 carbine+1"), (2, "Glock carry pistol")]
        self.p.guns.aims = lambda: ({"Regular": (100, chance, f"Good: {chance}%")}, "zombie")
        self.p.gear.carried = lambda _name: True
        make, made = Fight.__init__, []

        def begin(fight, *args):
            make(fight, *args)
            self.p.game.messages.extend(said)
            fight.moves, fight.weapon = list(moves), "crowbar"
            made.append(fight)
        Fight.__init__ = begin
        try:
            return self.turn(*foes, **{"wielding": "M4 carbine+1", "outside": True, **state})
        finally:
            Fight.__init__ = make

    def test_fire_is_held_until_they_are_near(self):
        self.odds = .9
        fight, t = self.with_rifle(35, {"dist": 9, "dx": 9})
        self.assertEqual("hold_fire", self.rule(fight, t))
        fight, t = self.with_rifle(80, {"dist": 9, "dx": 9})
        self.assertEqual("shoot_regular", self.rule(fight, t))
        fight, t = self.with_rifle(35, {"dist": 1, "dx": 1})
        self.assertEqual("shoot_regular", self.rule(fight, t))  # beside him there is nothing to wait for

    def test_what_bursts_is_run_from_and_then_shot(self):
        """A boomer beside him was shot where it stood, and its bile blinded him in the open."""
        self.odds = .9
        boomer = {"name": "boomer", "dist": 1, "dx": 1, "speed": "much slower than you"}
        fight, t = self.with_rifle(80, boomer)
        self.assertEqual("run_then_shoot", self.rule(fight, t))
        fight, t = self.with_rifle(80, {**boomer, "dist": 6, "dx": 6})
        self.assertNotIn("run_then_shoot", t.options)
        fight, t = self.with_rifle(80, boomer, moves=["run_then_shoot", "run_then_shoot"])
        self.assertNotIn("run_then_shoot", t.options)
        fight, t = self.with_rifle(80, {"dist": 1, "dx": 1})
        self.assertNotIn("run_then_shoot", t.options)

    def test_no_run_out_of_a_room_whose_only_door_is_behind_it(self):
        """In the den, two steps by three, he ran from the boomer in its doorway: onto the sink, and was grabbed there."""
        self.odds = .9
        boomer = {"name": "boomer", "dist": 1, "dx": 0, "dy": 1, "speed": "much slower than you"}
        rx, ry = self.g.reply()["map_radius"]

        def den(door):
            return ["".join("#" if max(abs(x), abs(y)) == 2 and (x, y) != door else "." for x in range(-rx, rx + 1)) for y in range(-ry, ry + 1)]
        _fight, t = self.with_rifle(80, boomer, map=den((0, 2)))
        self.assertNotIn("run_then_shoot", t.options)
        _fight, t = self.with_rifle(80, boomer, map=den((0, -2)))
        self.assertIn("run_then_shoot", t.options)

    def test_a_jammed_rifle_is_a_club(self):
        self.odds, jam = .9, "Your M4 carbine malfunctions!"
        fight, t = self.with_rifle(80, {"dist": 1, "dx": 1}, said=[jam])
        self.assertTrue(t.jammed)
        self.assertFalse([k for k in t.options if k.startswith(("shoot", "hold"))])
        self.assertIn("take_weapon", t.options)
        fight, t = self.with_rifle(80, {"dist": 9, "dx": 9}, said=[jam])
        self.assertEqual("draw_gun", self.rule(fight, t))  # the pistol, not the rifle again
        self.assertIn("Glock", t.options["draw_gun"])
        self.assertTrue(list(draw_gun(fight, t)))
        fight.moves.append("take_weapon")
        self.assertFalse(list(draw_gun(fight, t)))  # put away once: no swapping back and forth
        _fight, t = self.with_rifle(80, {"dist": 9, "dx": 9}, said=[jam, "You shoot your M4 carbine.  Blam!"])
        self.assertFalse(t.jammed)

    def test_after_shots_he_goes_before_the_crowd_is_there(self):
        self.odds = .9
        foes = [{"dist": d, "dx": d} for d in (5, 7, 9)]
        self.p.house.way_out = lambda *_a, **_k: [(5, 0, 0)]
        fight, t = self.with_rifle(80, *foes, moves=["shoot_regular"] * 2)
        self.assertEqual(t.away, self.rule(fight, t))
        self.assertTrue(t.away)
        fight, t = self.with_rifle(80, *foes)
        self.assertEqual("shoot_regular", self.rule(fight, t))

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

    def test_told_to_strike_he_goes_on_until_it_gets_worse(self):
        """Aug 6: "hit" was the answer, it held for one blow, and then the rule spent the last two rounds."""
        fight, t = self.turn({"dist": 1, "dx": 1}, hp={**self.g.s["hp"], "torso": "|||"})
        fight.moves, fight.asked_hp, blow = ["wait"] * 5, 5, next(k for k in t.options if k.startswith("hit"))
        self.p.mind.handback = lambda *_a: [blow, 1]
        self.assertEqual(blow, fight.choose(t))
        fight.rules = lambda _t: iter(["draw_side_gun"])
        t.options["draw_side_gun"] = ""
        fight.moves.append(blow)
        self.assertEqual(blow, fight.choose(t))
        t.near.append(t.near[0])  # one more beside him
        self.assertEqual("draw_side_gun", fight.choose(t))
        self.assertIsNone(fight.told)


HORROR = {"name": "hulking horror", "dist": 24, "dx": 20, "dy": -24, "pace": 1.96}
DOG = {"name": "howling dog", "dist": 2, "dx": 2, "dy": 0, "pace": 1.6}


class ACompanionInItsGrip(AFight):
    """Sep 6: a tough zombie, 1.2 times as strong as she was, and she ran while it held Francisco. They were dead two minutes later;
    alone she beat it right after that."""
    FRIEND = {"name": "Francisco", "person": True, "follows": True, "attitude": "friendly", "mood": "Following", "dx": 7, "dy": 1, "dist": 7}
    TOUGH = {**ZOMBIE, "name": "tough zombie", "dist": 6, "dx": 6, "dy": 0}

    def decide(self, *friends, odds=1.2, **state):
        asked = []
        self.g.s.update(creatures=[self.TOUGH, *friends], outside=True, **state)
        self.p.mind.judge = lambda _k, _text, _q, options, rule, **_more: asked.append((options, rule)) or rule
        stance, _ = type(self.p.combat).encounter(self.p.combat, self.g.reply(), [self.TOUGH], dict.fromkeys(("approach", "run_away", "carry_on"), ""), odds)
        return stance, asked

    def test_they_are_helped_and_she_hears_what_leaving_means(self):
        self.assertEqual("leave", self.decide()[0])
        stance, [(options, rule)] = self.decide(self.FRIEND)  # asked anew, though to leave was said a moment ago
        self.assertEqual(("fight", "fight"), (stance, rule))
        self.assertIn("Francisco stays behind alone", options["leave"])
        self.assertEqual([], self.decide(self.FRIEND)[1])

    def test_not_against_what_kills_both_nor_half_dead_nor_for_one_far_from_it(self):
        self.assertEqual("leave", self.decide(self.FRIEND, odds=4)[0])
        self.p.combat.facing = None
        self.assertEqual("leave", self.decide({**self.FRIEND, "dx": -7})[0])
        self.p.combat.facing = None
        self.assertEqual("leave", self.decide(self.FRIEND, hp={**self.g.s["hp"], "torso": "|"})[0])

    def test_she_goes_to_it_and_does_not_wait_for_it(self):
        for friends, move in (([], "wait"), ([self.FRIEND], "approach")):
            self.g.s["creatures"] = []
            fight, t = self.turn({**self.TOUGH}, *({**f, "health": ""} for f in friends), outside=True, wielding="|. spear", stamina="||||")
            t.foes = [c for c in t.foes if not c.get("person")]
            self.assertEqual(move, next(k for k in fight.rules(t) if k))
            self.assertEqual(bool(friends), "wait" not in t.options)


class AHorrorInTheFog(unittest.TestCase):
    """Aug 18: 12 times as strong as the survivor, "leave"; one step later the fog hid the worst of them, and it was a fight with a dog."""
    def setUp(self):
        self.g = Game(outside=True)
        self.p = pilot(self.g)
        self.p.guard.off = 1
        self.p.mind.decider = Model(None, 0)
        self.p.sky.hours = lambda _s: 500.0
        self.p.walking.away = lambda _s: True
        self.fight = Fight(self.p.combat, 20)

    def look(self, *foes):
        self.g.s["creatures"] = [{**ZOMBIE, **f} for f in foes]
        t = self.fight.look()
        self.fight.weigh(t)
        return t

    def test_it_counts_on(self):
        self.assertGreater(self.look(HORROR, DOG).odds, 3)
        self.fight.moves.append("run_away")
        t = self.look(DOG)
        self.assertEqual(["hulking horror"], [c["name"] for c in t.strong])
        self.assertGreater(t.odds, 3)

    def test_it_counts_for_an_autopilot_started_since(self):
        self.p.notes.trips["hazards"] = [[5, 3, 56.0, 499.8, "hulking horror"], [5, 3, 1.5, 499.8, "skeletal dog"]]
        t = self.look(DOG)
        self.assertEqual(["hulking horror"], [c["name"] for c in t.strong])
        self.p.notes.trips["hazards"][0][3] = 499.0
        self.assertEqual([], self.look(DOG).strong)

    def test_a_dead_or_a_weak_one_does_not(self):
        self.look(HORROR, {**DOG, "name": "zombie child", "dx": 5, "dist": 5, "pace": 1}, DOG)
        self.g.s["messages"] = ["The hulking horror dies!"]
        self.fight.news = lambda: self.g.s["messages"]
        self.assertEqual([], self.look(DOG).strong)

    def test_the_question_names_it(self):
        asked = []
        self.p.mind.judge = lambda kind, text, _q, options, rule, **_k: asked.append((text, rule)) or rule
        self.p.combat.encounter(self.g.reply(), [{**ZOMBIE, **DOG}], {"hit": "", "run_away": ""}, 12., None, [HORROR])
        self.assertIn("out of sight, and no less dangerous for it: hulking horror, some 24 m away", asked[0][0])
        self.assertEqual("leave", asked[0][1])

    def moves(self, *foes):
        t = self.look(*foes)
        self.assertFalse(t.can_leave)
        return {k for possible in MOVES for k, *_ in possible(self.fight, t)}

    def test_he_runs_while_the_companion_holds_it(self):
        near = {**HORROR, "dist": 3, "dx": 3, "dy": 0}
        friend = {"name": "Francisco", "person": True, "follows": True, "attitude": "friendly", "dx": 4, "dy": 1, "dist": 4}
        self.assertNotIn("run_away", self.moves(near))
        self.assertIn("run_away", self.moves(near, friend))

    def test_a_far_dog_does_not_keep_him_there(self):
        self.assertIn("run_away", self.moves({**HORROR, "dist": 6, "dx": 6, "dy": 0}, {**DOG, "dist": 29, "dx": -29, "pace": 2.4}))

    def test_no_gun_is_drawn_that_changes_nothing(self):
        self.p.guns.at_hand = lambda: [(8, "H&K USC .45 carbine")]
        far = {"dist": 14, "dx": 14, "dy": 0, "pace": 1.3}
        for name, offered in (("zombie", True), ("hulking horror", False)):
            t = self.look({**far, "name": name})
            self.assertEqual(offered, any(True for _ in draw_gun(self.fight, t)))


class AFriendInTheWay(unittest.TestCase):
    """The companion stood between him and the dog, and the spear went for both: the game asked, and the autopilot stood still."""
    def test_the_spear_is_held_back(self):
        g = Game()
        p = pilot(g)
        said, real = [], p.game.ask

        def ask(line):
            said.append(line)
            if line == "act autoattack":
                return {"category": "YESNO", "windows": [{"lines": ["Your attack may cause accidental injury, continue?"]}]}
            return real(line)
        p.game.ask = ask
        self.assertFalse(p.combat.stab({"name": "howling dog", "dx": 2, "dy": -2, "dist": 2}))
        self.assertIn("act NO", said)
        self.assertNotIn("act YES", said)


if __name__ == "__main__":
    unittest.main()
