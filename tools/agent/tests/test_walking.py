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
            self.assertEqual("run", self.g.s["move_mode"])
        self.assertEqual("walk", self.g.s["move_mode"])

    def test_walks_again_after_being_interrupted(self):
        with self.assertRaises(Interrupted), self.p.walking.hurry():
            raise Interrupted("driven off")
        self.assertEqual("walk", self.g.s["move_mode"])

    def test_a_run_within_a_run(self):
        with self.p.walking.hurry():
            with self.p.walking.hurry():
                pass
            self.assertEqual("run", self.g.s["move_mode"])
            with self.p.walking.hurry(False):
                self.assertEqual("run", self.g.s["move_mode"])
        self.assertEqual("walk", self.g.s["move_mode"])

    def test_left_running_by_the_game(self):
        self.g.s["move_mode"] = "run"
        self.p.game.do("goto @110,100")
        self.assertEqual(("walk", 0), (self.g.s["move_mode"], getattr(self.g, "ran", 0)))
