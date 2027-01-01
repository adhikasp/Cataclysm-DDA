"""The car: in, along the road, and parked, with what gets in the way of it."""
import re
import unittest

from pilot.part import Stop

from .fake import Game, pilot


class Road(Game):
    """One with a car at (110, 100), and a road only along y = 4 in map tiles."""
    car = (110, 100)
    at_wheel = engine = in_way = False
    speed = 0

    def __call__(self, line):
        r = super().__call__(line)
        seated = tuple(self.s["pos"][:2]) == self.car
        if line.startswith("goto"):
            self.at_wheel = False
        if line == "act control_vehicle" and seated:
            if self.at_wheel:
                return self.menu("Stop driving", "Pull handbrake")
            if self.s["wielding"] == "wooden spear":
                return {**r, "category": "YESNO"}
            if not self.engine:
                return self.menu("Control individual engines", "Turn on the engine")
            self.at_wheel = True
        elif line == "key Y":
            self.s["wielding"] = "nothing"
        elif line == "pick Turn on the engine":
            self.engine = True
        elif line == "pick Stop driving":
            self.at_wheel = self.engine = False
        elif line == "act DOWN":
            self.speed -= 4
        elif line == "act smash":
            self.speed = 0
        elif line == "key ." and self.speed < 0:
            self.move(-1)
        elif t := re.match(r"travel (-?\d+) (-?\d+)", line):
            goal = [self.s["pos"][i] // 24 + int(t[i + 1]) for i in (0, 1)]
            if not (self.at_wheel and self.engine):
                raise AssertionError("that would be a walk")
            if goal[1] != 4:
                return {**r, "ok": False, "error": "no way there"}
            if self.in_way:
                return {**self.reply(), "messages": ["Can't see a path forward."]}
            self.move(goal[0] * 24 + 12 - self.car[0])
            self.speed = 12
            return {**self.reply(), **self.seat(), "messages": ["You have reached your destination."]}
        return {**self.reply(), **self.seat()}

    def move(self, dx, *_):
        self.car = (self.car[0] + dx, self.car[1])
        self.s["pos"][0] += dx
        if dx < 0 and self.car[0] < 105:
            self.in_way = False

    def seat(self):
        if tuple(self.s["pos"][:2]) != self.car:
            return {}
        return {"vehicle": {"name": "wagon", "at_wheel": self.at_wheel, "engine_on": self.engine, "speed": self.speed}}

    def menu(self, *entries):
        return {**self.reply(), "category": "UILIST", "menu": {"entries": [f"{i}: {e}" for i, e in enumerate(entries)]}}


class TheCar(unittest.TestCase):
    def setUp(self):
        self.g = Road(wielding="wooden spear")
        self.p = pilot(self.g)
        self.p.gear.arm = lambda *_a, **_k: self.g.s.update(wielding="wooden spear")
        self.p.driving.remember((110, 100))

    def test_in_there_and_parked(self):
        self.p.driving.drive("10", "1")  # no road there: one map tile beside it
        self.assertEqual(14, self.g.car[0] // 24)
        self.assertEqual((False, False, 0, "wooden spear"), (self.g.at_wheel, self.g.engine, self.g.speed, self.g.s["wielding"]))
        self.assertEqual(list(self.g.car), self.p.notes.trips["car"])

    def test_backs_up_from_what_stands_before_it(self):
        self.g.in_way = True
        self.p.driving.drive("10", "0")
        self.assertEqual(14, self.g.car[0] // 24)

    def test_no_road_anywhere_near_is_said(self):
        with self.assertRaisesRegex(Stop, "map tiles from where"):
            self.p.driving.drive("10", "20")
        self.assertFalse(self.g.engine)

    def test_without_a_car_he_does_not_set_out(self):
        del self.p.notes.trips["car"]
        with self.assertRaisesRegex(Stop, "no car known"):
            self.p.driving.drive("10", "0")
        self.assertFalse([a for a in self.g.asked if a.startswith("travel")])
