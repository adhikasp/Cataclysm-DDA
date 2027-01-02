"""Aug 9: he pulled a fridge behind him into the only gap to his den, for five minutes after the first zombie had come into view,
and when five of them stood at the window behind him the fridge barred the way home."""
import unittest

from pilot.part import Stop

from .fake import ZOMBIE, pilot
from .test_holes import Plot

STEP = {"UP": (0, -1), "DOWN": (0, 1), "LEFT": (-1, 0), "RIGHT": (1, 0),
        "LEFTUP": (-1, -1), "RIGHTUP": (1, -1), "LEFTDOWN": (-1, 1), "RIGHTDOWN": (1, 1)}


class TwoRooms(Plot):
    """Two rooms with one gap between them at @102,99; the hole in the wall of the far one is @105,101."""
    plan = ["###########",
            "#....#....#",
            "#.........#",
            "#....#....#",
            "########.##"]
    held, asks, pulls = None, False, 0

    def __init__(self, **state):
        super().__init__(**state)
        self.things, self.track = ((98, 99, "refrigerator"),), []

    def __call__(self, line):
        what = line.removeprefix("act ")
        if line == "act grab":
            self.asks, self.held = self.held is None, None
        elif what in STEP and self.asks:
            self.asks, self.held = False, STEP[what]
        elif what in STEP and self.held:
            (x, y, _z), d, (fx, fy, name) = self.s["pos"], STEP[what], self.things[0]
            self.things = ((fx + d[0], fy + d[1], name),)
            if d in (self.held, (-self.held[0], -self.held[1])):
                self.s["pos"][:2] = x + d[0], y + d[1]
            else:
                self.held = self.held[0] + d[0], self.held[1] + d[1]
            self.pulls += 1
            self.track.append((self.things[0][:2], tuple(self.s["pos"][:2])))
        return super().__call__(line)


class Dragged(unittest.TestCase):
    def setUp(self):
        self.g = TwoRooms(pos=[99, 98, 0])
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[99, 98, 0]")
        self.p.notes.den_file.write_text("[98, 100, 0]")
        self.p.notes.trips["bare"] = [[105, 101, 0]]

    def test_he_stays_on_the_side_of_the_den(self):
        self.p.house.push("@98,99", "@105,101")
        self.assertEqual((105, 101), self.g.things[0][:2])
        self.assertEqual([], [(f, us) for f, us in self.g.track if f == (102, 99) and us[0] > 102])

    def test_he_lets_go_when_one_comes_into_view(self):
        def seen(g):
            g.s["creatures"] = [{**ZOMBIE, "dx": 18, "dist": 18}]
        self.g.events.append(("act RIGHT", seen))
        with self.assertRaisesRegex(Stop, "let go of it at @99,100: the zombie is 18 m off"):
            self.p.house.push("@98,99", "@105,101")
        self.assertEqual((2, None), (self.g.pulls, self.g.held))
