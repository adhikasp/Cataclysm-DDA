"""The flight recorder: what it writes, and what it tells afterwards."""
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import recorder
from pilot.part import Stop
from tests import fake


def answer(s, pos=(100, 100, 0), torso="|||", foes=(), **more):
    return {"ok": True, "category": "DEFAULTMODE", "date": "Wednesday, Jul 29", "time": "9:13", "since_start": s, "pos": list(pos),
            "hp": {"torso": torso, "head": "||||"}, "effects": ["Unhappy"],
            "creatures": [{"name": n, "dx": dx, "dy": dy, "dist": 1, "attitude": "hostile"} for n, dx, dy in foes], **more}


class Recording(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.r = recorder.Recorder(self.dir)

    def written(self):
        return [json.loads(x) for x in (self.dir / "trace.jsonl").read_text().splitlines()]

    def test_a_look_is_written_only_when_something_changed(self):
        self.r.command("state", answer(10))
        for _ in range(5):
            self.r.command("state", answer(10))
        self.r.command("state", answer(10, foes=[("feral soldier", 3, -2)]))
        seen = self.written()
        self.assertEqual(len(seen), 2)
        self.assertEqual((seen[1]["foes"], seen[1]["looks"]), (["feral soldier+3-2"], 5))

    def test_what_the_game_asks_is_written_down(self):
        self.r.command("act CONFIRM", answer(10, category="YESNO", windows=[{"name": "QUERY_POPUP", "lines": [
            "  This is disgusting!", "  Eat your honeydew anyway? (Case Sensitive)", ">      [Y]es  [N]o"]}]))
        self.assertEqual(self.written()[0]["menu"], "asks: This is disgusting! Eat your honeydew anyway?")

    def test_what_broke_off_work_is_written_down(self):
        self.r.command("pick Staunch", answer(10, carry="56%", category="CANCEL_ACTIVITY_OR_IGNORE_QUERY", windows=[
            {"lines": ["Ouch, something hurts! Stop using item? (Case Sensitive)", "[Y]es [N]o"]}]))
        self.assertEqual(self.written()[0]["menu"], "asks: Ouch, something hurts! Stop using item?")
        self.assertEqual(self.written()[0]["carry"], "56%")

    def test_the_next_process_knows_what_was_last(self):
        self.r.command("goto @101,100", answer(10))
        later = recorder.Recorder(self.dir)
        later.command("state", answer(10))
        later.command("act pause", answer(11))
        self.assertEqual([(r["do"], r["took"]) for r in self.written()[1:]], [("act pause", 1)])

    def test_the_file_rolls_over(self):
        with mock.patch.object(recorder, "MOST", 2000):
            for i in range(200):
                self.r.command("act pause", answer(i))
        self.assertEqual(len(list(self.dir.glob("trace*.jsonl"))), 4)
        self.assertEqual([r["s"] for r in recorder.tail(self.dir / "trace.jsonl", 15)], list(range(185, 200)))

    def test_circles_are_told_once_and_stand_out(self):
        self.r.command("act pause", answer(10))
        for _ in range(30):
            self.r.command("act wait", {"ok": True, "category": "UILIST", "menu": {"title": "Wait for how long?"}})
            self.r.command("act QUIT", answer(10))
        told = recorder.why(self.dir)
        self.assertIn("these 2 ×30, no time passed", told)
        self.assertIn("! in circles: 2 commands ×30", told)
        self.assertLess(len(told.splitlines()), 9)

    def test_who_sent_the_hurt_one_walking_and_what_it_cost(self):
        (self.dir / "base.json").write_text("[100, 100, 0]")
        self.r.command("goto @101,100", answer(10, torso="||"))
        with mock.patch.object(recorder, "on_behalf", lambda: "body.meet_needs:310 > kitchen.cook:41 > fire.firewood:100"):
            self.r.command("goto @107,100", answer(20, pos=(107, 100, 0), torso="|", foes=[("feral soldier", 1, 0)]))
        told = recorder.why(self.dir)
        self.assertIn("walked 1× while badly hurt, up to 7 tiles from home: body.meet_needs > kitchen.cook > fire.firewood", told)
        self.assertIn("-0:00 lost torso 2→1 at `goto @107,100`, near: feral soldier+1+0", told)

    def test_a_loaded_save_begins_a_new_count(self):
        self.r.command("act pause", answer(500))
        self.r.command("act pause", answer(100))
        self.r.command("act pause", answer(160))
        told = recorder.why(self.dir)
        self.assertIn("an earlier moment was loaded", told)
        self.assertIn("-1:00", told)
        self.assertNotIn("-6:40", told)
        self.assertEqual(recorder.why(self.dir, seconds=30).count("act pause"), 1)


class Circling(unittest.TestCase):
    def test_the_same_command_without_time_passing_stops(self):
        game = fake.pilot(fake.Game()).game
        game.send = lambda line: answer(10)
        with self.assertRaisesRegex(Stop, "going in circles"):
            for _ in range(50):
                game.ask("act wait")

    def test_time_passing_or_menu_keys_are_fine(self):
        game, clock = fake.pilot(fake.Game()).game, iter(range(1000))
        game.send = lambda line: answer(next(clock))
        for _ in range(100):
            game.ask("act pause")
        game.send = lambda line: answer(1000)
        for _ in range(100):
            game.ask("act DOWN")


if __name__ == "__main__":
    unittest.main()
