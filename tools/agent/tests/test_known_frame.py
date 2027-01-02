"""Aug 6, 12:10 PM: asked where to fetch water, he walked to a frame without a door to shut it, met five of them there, ran to the back
of his open house instead of behind a door, and went on shutting doors with the runner in the next one."""
import unittest
from types import SimpleNamespace

from pilot.moves import run_away, walk_away

from .fake import pilot
from .test_holes import Plot


class KnownFrame(unittest.TestCase):
    def setUp(self):
        self.g = Plot(pos=[100, 99, 0])
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[100, 99, 0]")

    def asked_about(self):
        rounds = []
        self.p.house.lock_up = lambda: rounds.append(1)
        told = self.p.house.about(self.p.game.state())
        return len(rounds), told

    def test_a_question_sends_nobody_to_a_frame_known_to_be_empty(self):
        self.p.notes.trips.update(doors=[[103, 100]], breach=[103, 100])
        rounds, told = self.asked_about()
        self.assertEqual(0, rounds)
        self.assertIn("THE HOUSE STANDS OPEN at @103,100", told)

    def test_a_door_he_came_in_by_is_still_shut(self):
        self.p.notes.trips["doors"] = [[103, 100]]
        self.assertEqual(1, self.asked_about()[0])

    def test_once_he_had_to_run_the_round_is_over(self):
        self.p.notes.trips["doors"] = [[103, 99], [103, 100], [97, 99]]
        seen = []

        def shut(x, y, _how):
            seen.append((x, y))
            self.p.combat.fled = {"who": "zombie runner", "at": [(110, 99)], "hour": 0}
            return "still open"
        self.p.house.shut = shut
        self.g.plan = ["#######", "#.....#", "'.....'", "#......", "#.....#", "#######"]
        self.p.house.close_up()
        self.assertEqual(1, len(seen))
        self.assertIn("zombie runner", self.p.house.put_off)

    def test_no_six_steps_to_somewhere_with_a_door_at_hand(self):
        self.p.house.way_out = lambda *_a, **_k: [(5, 0, 0)]
        fight = SimpleNamespace(house=self.p.house, walking=self.p.walking, foes=self.p.foes, lost=lambda _t: [])
        for outside, options, offered in ((False, {"indoors": ""}, False), (False, {}, True), (True, {"indoors": ""}, True)):
            with self.subTest(outside=outside, options=options):
                s = {**self.p.game.state(), "outside": outside, "can_run": True}
                t = SimpleNamespace(s=s, options=options, can_leave=True, slow=[], foes=[{"dist": 7, "dx": 7, "dy": 0, "name": "zombie"}], breath=4)
                self.assertEqual(offered, bool(list(run_away(fight, t))))
                self.assertEqual(offered, bool(list(walk_away(fight, t))))


if __name__ == "__main__":
    unittest.main()
