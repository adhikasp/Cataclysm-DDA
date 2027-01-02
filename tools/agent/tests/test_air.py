"""Tear gas in the den: out of it first, the door shut on it, and no more of it under a roof."""
import unittest

from pilot import moves
from pilot.air import BadAir
from pilot.combat import Combat
from pilot.days import before_a_step, day, newcomer, ready, rest
from tests.fake import ZOMBIE, pilot
from tests.test_holes import Plot

DEN = ["#########",
       "#..#....#",
       "#..+....#",
       "#..#....#",
       "####....#",
       "   #....#",
       "   ###+##"]
GAS = "DANGER: tear gas"


class Gassed(Plot):
    """The den is the small room on the left, its door at @100,99, and gas stands in all of it."""
    plan, open = DEN, False

    def glyph(self, x, y):
        if (x, y) == tuple(self.s["pos"][:2]):
            return "@"
        return "'" if (x, y) == (100, 99) and self.open else self.ground(x, y)

    def ground(self, x, y):
        x, y = x - 97, y - 97
        return self.plan[y][x] if 0 <= y < len(self.plan) and 0 <= x < len(self.plan[0]) else "."

    def __call__(self, line):
        steps = {"act " + key: d for d, key in Combat.STEPS.items() if d != (0, 0)}
        if line in steps:
            (x, y, _z), (dx, dy) = self.s["pos"], steps[line]
            to, what = (x + dx, y + dy), self.ground(x + dx, y + dy)
            if what == "+" and not (to == (100, 99) and self.open):
                self.open = self.open or to == (100, 99)
            elif what not in "# ":
                self.s["pos"][:2] = to
        if (*self.s["pos"][:2], GAS) not in self.things and "Tear Gas" in self.s["effects"] and line == "act pause 10":
            self.s["effects"] = []
        r = super().__call__(line)
        if line.startswith("look"):
            r["features"] = [f for f in r.get("features", []) if "DANGER" in f["name"]][:3]
        return r


class Air(unittest.TestCase):
    def setUp(self):
        self.g = Gassed(pos=[98, 99, 0], effects=["Tear Gas", "Blind"])
        self.g.things = [(x, y, GAS) for x in (98, 99) for y in (98, 99, 100)]
        self.p = pilot(self.g)
        self.shut = []
        self.p.house.shut = lambda x, y, name: self.shut.append((x, y)) or ""

    def test_out_of_the_den_and_the_door_shut_on_it(self):
        self.assertTrue(self.p.air.clear_out())
        x, y, _z = self.g.s["pos"]
        self.assertGreater(x, 100)
        self.assertLess(x, 105, "not out of the house")
        self.assertEqual([(100, 99)], self.shut)

    def test_through_an_open_door(self):
        self.g.plan = [*DEN[:2], "#..#....#", "#..'....#", *DEN[4:]]
        self.assertTrue(self.p.air.clear_out())
        self.assertGreater(self.g.s["pos"][0], 100)

    def test_first_of_all_states(self):
        for states in (day(), newcomer(), ready(), rest(60, True), before_a_step()):
            self.assertEqual(["Burning", "BadAir"], [x.name for x in states[:2]])
        self.p.machine.run(self.p.machine.made(before_a_step()), self.p.sky.hours(self.g.reply()) + 1)
        self.assertGreater(self.g.s["pos"][0], 100)
        self.assertNotIn("Blind", self.g.s["effects"])

    def test_clean_air_costs_no_look(self):
        self.g.s["effects"] = []
        self.p.machine.run(self.p.machine.made(before_a_step()), self.p.sky.hours(self.g.reply()) + 1)
        self.assertEqual([], [a for a in self.g.asked if a.startswith("look 1")])

    def test_work_is_dropped_for_it_but_not_for_the_smoke_of_the_stove(self):
        for what, left in (("tear gas", True), ("thin smoke", False)):
            self.setUp()
            asks = [("act pause$", lambda g: g.s.update(category="CANCEL_ACTIVITY_OR_IGNORE_QUERY")),
                    ("act (YES|NO)", lambda g: g.s.update(category="DEFAULTMODE"))]
            self.g.events = asks
            self.p.game.question = lambda _r, what=what: f"You stand in {what}! Stop catching breath?"
            self.p.work.long_work("act pause", "stop", "DEFAULTMODE")
            self.assertEqual(left, "act YES" in self.g.asked, what)
            self.assertEqual(left, self.g.s["pos"][0] > 100, what)

    def test_the_dead_in_it_can_wait(self):
        self.p.combat.search_the_dead()
        self.assertEqual([], [a for a in self.g.asked if a.startswith(("goto", "take"))])

    def test_sprayed_only_under_the_sky(self):
        class F:
            gas, moves, sprayed, foes, guns = "tear gas", [], {}, self.p.foes, self.p.guns

        class T:
            near = [{**ZOMBIE, "name": "feral cop", "dist": 1}]
        for outside in (True, False):
            T.s = {"outside": outside}
            self.assertEqual(outside, bool(list(moves.spray(F, T))))

    def test_out_of_it_in_a_fight_too(self):
        class F:
            air = self.p.air

        class T:
            foul, held = True, False
        [(key, _text, call)] = moves.leave_gas(F, T)
        self.assertEqual("leave_gas", key)
        self.assertTrue(call())
        T.held = True
        self.assertEqual([], list(moves.leave_gas(F, T)))

    def test_not_back_into_it_to_sit_down(self):
        self.p.notes.den_file.write_text("[98, 99, 0]")
        self.p.air.clear_out()
        self.g.s["effects"], before = [], len(self.g.asked)
        self.p.house.to_den()
        self.p.walking.steps_to(self.g.s, [99, 98, 0], 200)
        self.assertEqual([], [a for a in self.g.asked[before:] if a.startswith("goto")])

    def test_waits_in_clean_air_until_it_is_gone(self):
        self.p.notes.den_file.write_text("[98, 99, 0]")
        self.p.notes.base_file.write_text("[103, 99, 0]")
        self.p.air.clear_out()
        self.g.s["effects"] = []
        waited = []
        self.p.work.wait = lambda minutes: waited.append(minutes)
        bad, now = BadAir(), self.p.machine.now()
        for part in ("air", "foes", "notes", "machine", "work"):
            setattr(bad, part, getattr(self.p, part))
        self.assertEqual("gas hangs in his home", bad.wanted(now))
        bad.act(now)
        self.assertEqual([5], waited)
        self.p.air.seen = {tile: hour - 1 for tile, hour in self.p.air.seen.items()}
        self.assertIsNone(bad.wanted(now))

    def test_a_breath_of_it_on_the_way_is_enough(self):
        self.p.game.do("act pause")
        self.assertEqual([98, 99], self.g.s["pos"][:2], "not without a word of it")
        self.p.air.met({"messages": ["You feel sick from inhaling the tear gas."]})
        self.assertGreater(self.g.s["pos"][0], 100)

    def test_the_game_asks_whether_to_step_into_it(self):
        self.p.air.met({"stopped": "tear gas in the way"}, "tear gas")
        self.assertGreater(self.g.s["pos"][0], 100)
        self.assertTrue(self.p.air.fouled([98, 99, 0]))

    def test_smoke_bars_no_way(self):
        """Lost fight no. 22: eight metres from his door he was told of gas there, and it was the smoke of his own fire."""
        self.g.things = [(x, y, "DANGER: thick smoke") for x in (98, 99) for y in (98, 99, 100)]
        self.assertTrue(self.p.air.foul(self.g.s, sure=True))
        self.assertFalse(self.p.air.fouled([98, 99, 0]))
        self.assertEqual("", self.p.air.no_way("goto @99,98 5"))

    def test_past_the_gas_with_them_at_his_heels(self):
        self.p.air.clear_out()
        self.assertEqual("gas there", self.p.air.no_way("goto @100,99 5"))
        self.g.s["creatures"] = [{**ZOMBIE, "dist": 2, "dx": 2, "dy": 0}]
        self.assertEqual("", self.p.air.no_way("goto @100,99 5"))
        self.assertEqual("gas there", self.p.air.no_way("goto @98,99 5"))


if __name__ == "__main__":
    unittest.main()
