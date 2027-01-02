"""He runs only for as long as it is asked for, whatever comes in between."""
import math
import unittest

from pilot.part import Interrupted, Stop

from .fake import Game, pilot


class Gait(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)

    def test_runs_and_walks_again(self):
        with self.p.walking.hurry():
            self.p.game.do("goto @110,100")
            self.assertEqual("run", self.g.gait())
        self.assertEqual("walk", self.g.gait())

    def test_walks_again_after_being_interrupted(self):
        with self.assertRaises(Interrupted), self.p.walking.hurry():
            raise Interrupted("driven off")
        self.assertEqual("walk", self.g.gait())

    def test_a_run_within_a_run(self):
        with self.p.walking.hurry():
            with self.p.walking.hurry():
                pass
            self.assertEqual("run", self.g.gait())
            with self.p.walking.hurry(False):
                self.assertEqual("run", self.g.gait())
        self.assertEqual("walk", self.g.gait())

    def test_the_first_step_is_a_run_already(self):
        """The game changes only with the next step, and asked again before it he took every run back."""
        with self.p.walking.hurry():
            self.p.game.do("goto @110,100")
            self.p.game.do("goto @120,100")
        self.p.game.do("goto @130,100")
        self.assertEqual((2, "walk", 2), (self.g.ran, self.g.s["move_mode"], self.g.asked.count("act toggle_run")))

    def test_left_running_by_the_game(self):
        self.g.s["move_mode"] = "run"
        self.p.game.do("goto @110,100")
        self.assertEqual(("walk", 0), (self.g.s["move_mode"], getattr(self.g, "ran", 0)))


class Fenced(unittest.TestCase):
    def test_up_to_a_wire_that_shows_from_beside_it_only(self):
        """Two steps from the fence in the dark, forty times the same walk was tried."""
        g = Game()
        p = pilot(g)
        rows = ["#" * 41] * 41
        rows[20] = "#" * 20 + "@.." + "#" * 18
        g.s["map"] = rows
        g.events = [("^goto 2 0$", lambda g: g.s["pos"].__setitem__(0, 102))]
        p.walking.straight_on(p.game.state(), (12, 4))
        self.assertEqual([102, 100, 0], g.s["pos"])


class CompanionInTheDoor(unittest.TestCase):
    """Aug 11: a new companion stood in the open door, the game only said that the place cannot be reached, and it was noted as a fence."""

    def setUp(self):
        self.game = Game(creatures=[{"name": "Francisco", "attitude": "friendly", "dist": 1, "dx": 1, "dy": -1, "person": True, "follows": True}])
        self.p = pilot(self.game)
        self.fenced, self.swaps = [], []
        self.p.walking.fenced = lambda target: self.fenced.append(target)
        self.p.walking.past_fences = lambda _goal: None
        self.p.walking.travel = self.travel
        self.p.people.meet = lambda _s: False
        self.p.people.regroup = lambda _names: None
        self.p.people.swap_places = self.swap

    def swap(self, _named=""):
        self.swaps.append(1)
        self.game.s["pos"][0] += 1
        return True

    def travel(self, _target, _s):
        if self.swaps:
            self.game.s["pos"][:2] = [240, 100]
            return self.game.reply()
        return self.game.reply(messages=["You cannot reach that destination."], stopped="no way")

    def test_she_changes_places(self):
        self.p.walking.go("6 0")
        self.assertEqual(([1], []), (self.swaps, self.fenced))

    def test_one_on_guard_in_the_corridor_changes_places(self):
        """Aug 11: on guard at the foot of the stairs, and she could not get home to drink."""
        def ask(line, usual=self.p.game.ask):
            if line.startswith("goto") and not self.swaps:
                return {**self.game.reply(), "ok": False, "error": "Francisco, Patriot stands in the only way there"}
            return usual(line)
        self.p.game.ask = ask
        for walk in self.p.game.do, self.p.work.undisturbed:
            self.swaps.clear()
            self.assertTrue(walk("goto @105,100"))
            self.assertEqual([1], self.swaps)

    def test_she_makes_room_so_that_the_door_shuts(self):
        """Aug 11: two steps behind her was the doorway, and the den stood open all morning."""
        self.game.s["creatures"][0].update(dx=1, dy=0)
        x, y, z = self.game.s["pos"]
        blocked, went = [True], []

        def ask(line, usual=self.p.game.ask):
            if line == "act close":
                return self.game.reply(messages=["Francisco is in the way!" if blocked[0] else "You close the door."])
            if line.startswith("goto"):
                return self.game.reply()
            return usual(line)

        def steps_to(s, pos, _steps):
            went.append(tuple(pos[:2]))
            if max(abs(pos[0] - x - 1), abs(pos[1] - y)) >= 3:
                blocked[0] = False
            self.game.s["pos"] = [*pos[:2], z]
            return True
        self.p.game.ask, self.p.walking.steps_to = ask, steps_to
        self.p.game.do = lambda line: {**self.game.reply(), "center": self.game.s["pos"], "features": [], "items": []}
        self.assertEqual("", self.p.house.shut(x + 1, y, "open"))
        self.assertTrue(self.p.house.clapped)
        self.assertEqual(3, max(abs(went[0][0] - x - 1), abs(went[0][1] - y)))
        self.assertEqual((x, y), went[1])

    def test_a_body_in_the_doorway_is_dragged_out_and_the_door_shut(self):
        """Aug 6: the dog shot at the door of the den fell into the doorway, and the den could not be shut."""
        self.game.s["creatures"].clear()
        x, y, z = self.game.s["pos"]
        body, held = [[x + 1, y]], []

        def ask(line, usual=self.p.game.ask):
            if line == "act close":
                return self.game.reply(messages=["The corpse of a zombie dog is too big to just nudge out of the way."
                                                 if body[0] == [x + 1, y] else "You close the door."])
            if line.startswith("haul"):
                held[:] = [1] * (line == "haul all" and self.game.s["pos"][:2] == body[0])
                return self.game.reply()
            return self.game.reply() if line.startswith("goto") else usual(line)

        def steps_to(s, pos, _steps):
            self.game.s["pos"] = [*pos[:2], z]
            if held:
                body[0] = list(pos[:2])
            return True
        self.p.game.ask, self.p.walking.steps_to = ask, steps_to
        self.p.game.do = lambda line: {**self.game.reply(), "center": self.game.s["pos"], "features": [], "items": []}
        self.assertEqual("", self.p.house.shut(x + 1, y, "open"))
        self.assertTrue(self.p.house.clapped)
        self.assertEqual([x + 2, y], body[0])
        self.assertEqual([x, y, z], self.game.s["pos"])

    def test_somebody_who_does_not_follow_is_waited_for(self):
        self.game.s["creatures"][0]["follows"] = False
        self.p.combat.clear_way(self.game.reply())
        self.assertEqual(([], "act pause"), (self.swaps, [line for line in self.game.asked if line.startswith("act")][-1]))


class PortalStorm(unittest.TestCase):
    """From the cellar nobody sees the sky: he went to the barn through a storm."""

    def setUp(self):
        self.g = Game(weather="Close Portal Storm")
        self.p = pilot(self.g)

    def test_away_from_home_it_is_sat_out_under_the_roof(self):
        self.g.s["pos"] = [500, 500, 0]
        self.g.events = [("^pick 30 min", lambda g: None), ("^pick 30 min", lambda g: g.s.update(weather="Cloudy"))]
        self.p.walking.travel("0 1", self.g.reply())
        self.assertEqual(660, self.g.minutes)
        self.assertEqual("travel 0 1", self.g.asked[-1])

    def test_at_home_the_trip_is_off_for_an_hour(self):
        with self.assertRaises(Stop):
            self.p.walking.travel("0 1", self.g.reply())
        self.g.s.update(weather="Underground", pos=[100, 100, -1])
        self.assertEqual("a portal storm", self.p.places.unready(self.g.reply()))
        self.g.minutes += 61
        self.assertNotEqual("a portal storm", self.p.places.unready(self.g.reply()))

    def test_in_the_open_he_walks_on(self):
        self.g.s.update(outside=True, pos=[500, 500, 0])
        self.p.walking.travel("0 1", self.g.reply())
        self.assertEqual(600, self.g.minutes)


class Dragging(unittest.TestCase):
    def test_a_walk_that_stops_halfway_is_taken_up_again(self):
        g = Game()
        p = pilot(g)
        x, y, z = g.s["pos"]
        stops = [[x + 30, y, z], [x + 60, y, z], [x + 70, y, z]]
        p.work.undisturbed = lambda _line: g.s.update(pos=stops.pop(0)) or True
        self.assertTrue(p.fire.drag_to([x + 70, y]))
        p.work.undisturbed = lambda _line: True  # no step nearer: it does not try for ever
        self.assertFalse(p.fire.drag_to([x, y]))


class Detour(unittest.TestCase):
    def test_a_detour_is_kept_to_until_it_is_shut(self):
        g = Game()
        p = pilot(g)
        p.walking.sky.hours = lambda _s: 9
        x, y = (n // 24 for n in g.s["pos"][:2])
        p.notes.trips["fences"] = {"edges": [], "areas": {}}
        kept = p.walking.detour = [(x - 1, y), (x, y), (x, y + 1), (x + 3, y)]
        self.assertEqual("0 1", p.walking.past_fences((x + 3, y)))
        self.assertEqual("0 1", p.walking.past_fences([x + 3, y]))
        p.notes.trips["fences"]["edges"] = [[[x, y], [x, y + 1], 9]]
        try:
            p.walking.past_fences((x + 3, y))
        except (KeyError, TypeError, AttributeError):
            pass  # the small game has no map to look for another way on
        self.assertNotEqual(kept, p.walking.detour)


class WideCircle(unittest.TestCase):
    """"In a wide circle around them" was chosen, every map tile around was marked, and the walk went straight on into a shrieker."""
    def aside(self, foes, goal=(0, -2), rows=None, been=()):
        p = pilot(Game(pos=[12, 12, 0]))
        p.foes.hostiles = lambda _s, _far=99: [{"name": "zombie", "dx": x, "dy": y, "dist": max(abs(x), abs(y))} for x, y in foes]
        s = {"pos": [12, 12, 0], "map_radius": [30, 14], "map": rows or ["." * 61 for _ in range(29)]}
        return p.walking.aside(s, goal, been)

    def test_past_one_that_stands_in_the_way(self):
        x, y = self.aside([(0, -18)])
        self.assertGreater(math.hypot(x - 12, y - 12 + 18), 11)
        self.assertGreater(abs(x - 12), 5)

    def test_nobody_near_the_way_is_no_reason_for_it(self):
        self.assertIsNone(self.aside([(20, 0)]))
        self.assertIsNone(self.aside([(0, 14)]))

    def test_no_nearer_to_one_close_behind(self):
        x, y = self.aside([(0, -18), (9, 9)])
        self.assertLess(x - 12, 0)

    def test_walls_all_around_leave_no_way_aside(self):
        self.assertIsNone(self.aside([(0, -18)], rows=["#" * 61 for _ in range(29)]))

    def test_not_back_to_where_he_has_been(self):
        first = self.aside([(0, -18)])
        self.assertNotEqual(first, self.aside([(0, -18)], been=[first]))
