"""Aug 8: he lay down at ten in the morning with no alarm set, beside two windows without glass and eleven bottles of pond water."""
import re
import unittest

from .fake import ZOMBIE, Game, pilot
from .test_holes import Plot

WINDOWS = [(97, 99), (97, 100)]


class Open(Plot):
    """The west wall has two windows without glass; what is built there is built, and a counter comes apart into four planks."""
    plan = ["#######",
            "#.....#",
            "......#",
            "......#",
            "#.....#",
            "#######"]
    planks = 0

    def __call__(self, line):
        px, py, _z = self.s["pos"]
        r = super().__call__(line)
        if line == "look 14 window":
            return {**r, "features": [{"dx": x - px, "dy": y - py, "name": "empty window" if (x, y) in self.open else "boarded up window"} for x, y in WINDOWS]}
        if line == "look 12 plank":
            return {**r, "items": [{"dx": 99 - px, "dy": 100 - py, "names": [f"{self.planks} x plank"]}] * bool(self.planks)}
        return r

    def glyph(self, x, y):
        return '"' if (x, y) in WINDOWS else super().glyph(x, y)  # with glass or without


class Mending(unittest.TestCase):
    def setUp(self):
        self.g = Open(pos=[100, 99, 0])
        self.g.open, self.g.things = set(WINDOWS), ((99, 98, "counter"), (101, 98, "sofa"), (100, 101, "counter"))
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[100, 99, 0]")
        self.built = []
        self.p.crafts.build = self.build

    def build(self, tile, name):
        at = tuple(int(n) for n in tile[1:].split(","))
        self.built.append(name.split()[0])
        if name.startswith("deconstruct"):
            self.g.things = tuple(t for t in self.g.things if t[:2] != at)
            self.g.planks += 4
        elif self.g.planks >= 4:
            self.g.planks -= 4
            self.g.open.discard(at)

    def test_both_are_boarded_up_with_what_the_counters_are_made_of(self):
        self.p.house.mend()
        self.p.house.mend()
        self.assertEqual((["deconstruct", "board"] * 2, set()), (self.built, self.g.open))
        self.assertEqual([], self.p.house.breaches())

    def test_planks_at_hand_come_first(self):
        self.g.planks = 5
        self.p.house.mend()
        self.assertEqual(["board"], self.built)

    def test_what_did_not_work_is_left_for_half_a_day(self):
        self.g.things = ()
        self.p.house.mend()
        self.p.house.mend()
        self.p.house.mend()
        self.assertEqual(["board"] * 2, self.built)
        self.g.s["date"] = "Monday, Jul 28"
        self.p.house.mend()
        self.assertEqual(["board"] * 3, self.built)

    def test_not_at_night_nor_hurt_nor_with_somebody_coming(self):
        self.g.minutes = 23 * 60
        self.p.house.mend()
        self.g.minutes = 10 * 60
        self.g.s["hp"]["torso"] = "||..."
        self.p.house.mend()
        self.g.s["hp"]["torso"] = "|||||"
        self.g.s["creatures"] = [{**ZOMBIE, "dx": 12, "dist": 12}]
        self.p.house.mend()
        self.assertEqual([], self.built)

    def told(self, *lines):
        self.p.foes.recent = lambda s, minutes: list(lines)
        return self.p.house.coming(self.p.game.ask("state"))

    def test_one_groan_from_somewhere_in_town_does_not_put_it_off(self):
        self.g.minutes = 10 * 60
        self.assertEqual("", self.told("You hear groaning."))
        self.assertIn("at the house", self.told(*["You hear groaning."] * 3))
        self.assertIn("at the house", self.told("From the west you hear smash! x 3"))

    def test_one_that_stands_still_far_off_does_not_put_it_off_for_ever(self):
        self.g.minutes = 10 * 60
        def why(dx, later=0):
            self.g.minutes += later
            self.g.s["creatures"] = [{**ZOMBIE, "dx": dx, "dist": dx}]
            return self.p.house.coming(self.p.game.ask("state"))
        self.assertIn("22 m off", why(22))
        self.assertIn("22 m off", why(22))  # no time has passed
        self.assertEqual("", why(22, 1))
        self.assertIn("21 m off", why(21, 1))  # it walks after all
        self.assertIn("6 m off", why(6, 1))
        self.assertIn("6 m off", why(6, 1))  # so near it is not left out of sight

    def test_it_is_part_of_the_day(self):
        from pilot.days import day
        self.assertIn("the hole in the wall", [state.name for state in day()])


class NextRoom(Open):
    """The windows are in a room beside his own, and a wall hides them; the counter that has the planks stands with him."""
    plan = ["#########",
            "#...#...#",
            "....#...#",
            "....#...#",
            "#.......#",
            "#########"]

    def __call__(self, line):
        r = super().__call__(line)
        if line == "look 14 window" and self.s["pos"][0] > 100:
            return {**r, "features": []}
        if line == "look 12 plank" and self.s["pos"][0] <= 100:
            return {**r, "items": []}
        if line.startswith("look") and "window" not in line and self.s["pos"][0] <= 100:
            return {**r, "features": []}
        return r


class OutOfSight(unittest.TestCase):
    build = Mending.build

    def setUp(self):
        self.g = NextRoom(pos=[103, 99, 0])
        self.g.open, self.g.things = set(WINDOWS), ((104, 98, "counter"), (104, 101, "counter"))
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[103, 99, 0]")
        self.built = []
        self.p.crafts.build = self.build

    def test_windows_behind_a_wall_are_found_and_closed(self):
        self.p.house.mend()
        self.p.house.mend()
        self.assertEqual((["deconstruct", "board"] * 2, set()), (self.built, self.g.open))

    def test_what_was_seen_there_once_is_known_at_the_base(self):
        self.p.house.look_round()
        self.assertEqual([103, 99], self.g.s["pos"][:2])
        self.assertEqual([[97, 99], [97, 100]], sorted(self.p.house.breaches()))

    def test_a_house_once_called_whole_is_looked_at_again_when_a_hole_is_known(self):
        self.p.house.look_round()
        self.p.notes.trips["whole"] = self.p.sky.hours(self.p.game.state())
        self.g.s["pos"] = [103, 103, 0]
        self.p.house.mend()
        self.assertEqual(["deconstruct", "board"], self.built)

    def test_who_stays_behind_the_door_has_seen_nothing(self):
        self.g.s["pos"] = [103, 103, 0]
        self.p.walking.steps_to = lambda *_: False  # blows were heard near the house
        self.p.house.breaches = lambda: []  # his den is shut
        self.p.house.mend()
        self.assertEqual((None, None), tuple(map(self.p.notes.trips.get, ("round", "whole"))))

    def test_the_round_is_not_made_again_all_day(self):
        self.g.open = set()
        self.p.house.mend()
        self.g.asked.clear()
        self.p.house.mend()
        self.assertEqual([], [line for line in self.g.asked if line.startswith("goto")])


class Bottles(unittest.TestCase):
    def count(self, *names):
        g = Game()
        p, real = pilot(g), g.__class__.__call__
        p.game.ask = lambda line: {**real(g, line), "items": [{"dx": 0, "dy": 0, "names": list(names)}]} if line.startswith("look") else real(g, line)
        return p.kitchen.at_hand("water")

    def test_every_bottle_counts(self):
        self.assertEqual(22, self.count("11 x plastic bottle > 500mL water"))
        self.assertEqual(2, self.count("plastic bottle > 500mL water"))
        self.assertEqual(24, self.count("11 x plastic bottle > 500mL water", "plastic bottle > 500mL water"))


class Naps(unittest.TestCase):
    def lie_down(self, tiredness, minutes=10 * 60, hours="day", after="Tired", slept=180):
        g = Game(tiredness=tiredness)
        g.minutes = minutes
        p = pilot(g)
        p.sky.HOURS = hours
        p.body.needs, p.house.to_den, p.kitchen.food_left = lambda: None, lambda: None, lambda: 40
        said, real = [], p.game.ask

        def ask(line):
            if line == "act sleep":
                return {"ok": True, "category": "UILIST", "menu": {"title": "Set alarm to wake up in 3 hours"}}
            if line.startswith("pick"):
                said.append(line)
                g.minutes += slept
                g.s["tiredness"] = after
                return {"ok": True, "category": "DEFAULTMODE"}
            return real(line)
        p.game.ask = ask
        p.body.sleep()
        self.p = p
        return said

    def test_by_day_it_is_a_nap_and_only_one(self):
        self.assertEqual(["pick Set alarm to wake up in 3 hours"], self.lie_down("Tired"))
        self.assertTrue(self.p.body.napped(self.p.game.state()))
        self.assertNotEqual("tired", self.p.places.unready(self.p.game.state()))

    def test_woken_early_he_lies_down_again(self):
        self.assertEqual(3, len(self.lie_down("Tired", slept=60)))

    def test_dead_tired_he_sleeps_longer(self):
        self.assertEqual(["pick Set alarm to wake up in 8 hours"], self.lie_down("Dead Tired", slept=480))

    def test_the_night_has_no_such_alarm(self):
        self.assertEqual([], [a for a in self.lie_down("Tired", 23 * 60, after="") if "alarm" in a])

    def test_nor_has_the_day_of_who_goes_out_by_night(self):
        self.assertEqual([], [a for a in self.lie_down("Tired", hours="night", after="") if "alarm" in a])


if __name__ == "__main__":
    unittest.main()
