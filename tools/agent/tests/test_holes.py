"""Aug 6: the house stood open at a doorway, was told as a meadow far outside, and the shelf that fits it found no way there."""
import unittest

from .fake import ZOMBIE, Game, pilot

PLAN = ["#######",
        "#.....#",
        "#.....+",
        "#......",
        "#.....#",
        "#######"]  # its corner is @97,97, the hole in the east wall is @103,100


class Plot(Game):
    """A house in a meadow, and a map that moves along with us."""
    plan = PLAN
    radius = 20, 20
    things = ()

    def glyph(self, x, y):
        if (x, y) == tuple(self.s["pos"][:2]):
            return "@"
        if any((x, y) == t[:2] for t in self.things):
            return "F"
        x, y = x - 97, y - 97
        return self.plan[y][x] if 0 <= y < len(self.plan) and 0 <= x < len(self.plan[0]) else "."

    def __call__(self, line):
        (rx, ry), (px, py, _z) = self.radius, self.s["pos"]
        self.s.update(map_radius=[rx, ry], map=["".join(self.glyph(px + x, py + y) for x in range(-rx, rx + 1)) for y in range(-ry, ry + 1)])
        r = super().__call__(line)
        if line.startswith("look") and "window" not in line:
            far = int(line.split()[1])
            return {**r, "center": self.s["pos"], "features": [{"dx": x - px, "dy": y - py, "name": n} for x, y, n in self.things
                                                               if max(abs(x - px), abs(y - py)) <= far]}
        return r


class Holes(unittest.TestCase):
    def setUp(self):
        self.g = Plot(pos=[100, 99, 0])
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[100, 99, 0]")

    def test_the_hole_itself_is_named(self):
        self.assertEqual([[103, 100]], self.p.house.breaches())
        self.assertIn("THE HOUSE STANDS OPEN at @103,100", self.p.house.about(self.p.game.state()))

    def test_each_of_two(self):
        self.g.plan = [*PLAN[:5], "###.###"]
        self.assertEqual([[100, 102], [103, 100]], sorted(self.p.house.breaches()))

    def test_none_in_a_whole_house(self):
        self.g.plan = [*PLAN[:3], "#.....#", *PLAN[4:]]
        self.assertEqual([], self.p.house.breaches())

    def test_a_wall_gone_is_told_as_before(self):
        self.g.plan = ["......."] * 6
        self.assertEqual(1, len(self.p.house.breaches()))

    def test_it_is_filled_and_what_is_too_heavy_is_left_alone_for_the_day(self):
        from pilot.part import Stop
        self.g.things = ((99, 98, "refrigerator"), (101, 98, "utility shelf"))
        pushed = []

        def push(start, end):
            pushed.append((start, end))
            if start == "@99,98":
                raise Stop("it is too heavy for you to budge")
        self.p.house.push = push
        self.p.walking.clear_tile = lambda *_a: False
        self.assertEqual(", blocked with the utility shelf", self.p.house.block(97, 100))
        self.assertEqual(["@99,98", "@101,98"], [a for a, _b in pushed])
        pushed.clear()
        self.p.house.block(97, 100)
        self.assertEqual([("@101,98", "@97,100")], pushed)

    def test_what_was_not_moved_because_they_came_is_not_too_heavy(self):
        from pilot.part import Stop

        def push(_start, _end):
            self.g.s["creatures"] = [dict(ZOMBIE)]
            raise Stop("not now")
        self.g.things = ((99, 98, "refrigerator"), (101, 98, "utility shelf"))
        self.p.house.push = push
        self.p.walking.clear_tile = lambda *_a: False
        self.assertIn("they are coming", self.p.house.block(97, 100))
        self.assertEqual({}, self.p.notes.trips["too_heavy"])

    def test_the_second_door_where_the_first_is_too_near_to_them(self):
        self.p.house.shelters = lambda _s, _reach=7: iter([(3, (97, 99, "closed door"), (96, 99)), (5, (103, 99, "closed door"), (104, 99))])
        soldier = {**ZOMBIE, "dx": -4, "dist": 4}
        self.assertEqual((103, 99), self.p.house.hideout(self.p.game.state(), [soldier])[1][:2])
        self.assertIsNone(self.p.house.hideout(self.p.game.state(), [soldier, {**soldier, "dx": 4}]))

    def test_a_way_longer_than_the_map(self):
        self.g.radius = 9, 4
        self.g.plan = ["#" * 20, "#" + "." * 18 + "#", "#" * 20]
        self.g.things = ((99, 98, "utility shelf"),)
        self.g.s["pos"] = [100, 98, 0]
        s = self.p.house.map_with((99, 98), (115, 98))
        (px, py, _z), (rx, ry) = s["pos"], s["map_radius"]
        self.assertGreaterEqual(rx, 115 - px)
        self.assertEqual("." * 8, s["map"][ry][108 - px + rx:116 - px + rx])


    def test_furniture_in_a_room_that_is_shut_off_from_the_house(self):
        """Its window is gone, so its door counts as one to the outside; the shelf in there was never looked for."""
        self.g.plan = ["#######",
                       "#.....#",
                       "#.....+",
                       "#......",
                       "#.....#",
                       "###+###",
                       "#.....#",
                       "#.....#",
                       "#######"]
        self.g.things = ((99, 104, "utility shelf"),)
        self.p.notes.trips["doors"] = [[100, 102]]
        walks, do = [], self.p.game.do

        def through(line):
            if line.startswith("look") and not walks:
                return {"center": self.g.s["pos"], "features": []}
            if line.startswith("goto"):
                walks.append(line)
                x, y = line.split()[1][1:].split(",")
                self.g.s["pos"] = [int(x), int(y), 0]
                return self.p.game.ask("state")
            return do(line)
        self.p.game.do = through
        self.assertEqual([(99, 104, "utility shelf")], self.p.house.heavy_things(self.p.game.ask("state")))
        self.assertTrue(walks[0].endswith("indoors"))

    def test_an_open_door_to_such_a_room_is_shut_and_remembered(self):
        self.g.plan = [*PLAN[:3], "#.....'", *PLAN[4:]]
        shut = []

        def close(x, y, _name):
            shut.append((x, y))
            self.g.plan = [*PLAN[:3], "#.....+", *PLAN[4:]]
        self.p.house.shut = close
        self.p.house.block = lambda *_a: self.fail("nothing belongs in a doorway that has a door")
        self.p.house.lock_up()
        self.assertEqual([(103, 100)], shut)
        self.assertIn([103, 100], self.p.notes.trips["doors"])
        self.assertNotIn("breach", self.p.notes.trips)

    def closing(self, **state):
        """Two doors outside his list stand in the plan; the den is the corner, and nothing heavy is in reach."""
        self.g.s.update(state)
        self.p.notes.den_file.write_text("[98, 98, 0]")
        self.p.notes.trips["doors"] = [[103, 100]]
        self.blocked, self.safe = [], []
        self.p.house.heavy_things = lambda _s: self.blocked.append(1) or []
        self.p.house.shut = lambda *_a: ""
        self.p.house.secure = lambda *_a: self.safe.append(self.g.s["pos"][:2])
        self.p.walking.steps_to = lambda _s, to, _n: self.g.s.update(pos=list(to))
        self.p.house.lock_up()

    def test_no_furniture_is_dragged_while_they_come(self):
        """He shot, dragged shelves about for two minutes, and the street came in by the hole."""
        self.closing(creatures=[{**ZOMBIE, "dx": 18, "dist": 18}])
        self.assertEqual([], self.blocked)
        self.assertEqual([[98, 98]], self.safe)

    def test_nor_after_a_shot(self):
        self.p.foes.recent = lambda _s, _minutes: ["You shoot your M4 carbine.  Blam!"]
        self.closing()
        self.assertEqual(([], [[98, 98]]), (self.blocked, self.safe))

    def test_the_hole_is_not_forgotten_in_the_den(self):
        self.p.notes.trips["breach"] = [103, 100]
        self.p.house.breaches = lambda: []
        self.closing(creatures=[{**ZOMBIE, "dx": 18, "dist": 18}])
        self.assertEqual([103, 100], self.p.notes.trips["breach"])

    def test_a_door_that_was_shut_since_is_no_hole(self):
        """Aug 10: "the house stands open at" the front door, he was told, hours after it had been shut, and nobody came to look."""
        self.g.plan = [*PLAN[:3], "#.....+", *PLAN[4:]]
        self.p.notes.trips["breach"] = [103, 100]
        self.p.house.breaches()
        self.assertEqual("", self.p.lodging.open_at())
        self.assertNotIn("breach", self.p.notes.trips)

    def test_a_door_told_as_the_hole_can_still_be_shut_by_hand(self):
        self.g.plan = [*PLAN[:3], "#.....'", *PLAN[4:]]
        self.p.notes.trips.update(breach=[103, 100], doors=[[103, 100]])
        self.assertEqual([[103, 100]], self.p.house.left_open(self.p.game.state()))

    def test_the_work_is_done_when_all_is_quiet(self):
        self.closing()
        self.assertTrue(self.blocked)
        self.assertEqual([], self.safe)

    def test_doors_opened_on_the_way_are_shut_again(self):
        self.g.plan = [*PLAN[:2], "#.+...+", *PLAN[3:]]
        shut = []
        self.p.house.shut = lambda x, y, *_a: shut.append((x, y)) or ""
        self.p.house.close_up = lambda: setattr(self.g, "plan", PLAN)
        self.p.house.ajar = lambda _s, at: at == (99, 99)
        self.p.house.in_time = lambda *_a: True
        self.p.house.lock_up()
        self.assertEqual([(99, 99)], shut)


if __name__ == "__main__":
    unittest.main()
