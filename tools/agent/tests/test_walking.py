"""He runs only for as long as it is asked for, whatever comes in between."""
import unittest

from pilot.part import Interrupted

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
