import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

import film
from pilot.game import Game


def frame(n, at, date="Monday, Jul 27", **more):
    return {"frame": f"{n:06}.jpg", "at": at, "since_start": at, "date": date, "pos": [at, 0, 0], "asleep": False, "enemies": 0} | more


class Film(unittest.TestCase):
    def test_reads_without_signs_and_long_explanations(self):
        self.assertEqual(film.plain("took: |. rock, ++ M4 carbine"), "took: rock, M4 carbine")
        self.assertEqual(film.plain("You hit. The zombie dies!"), "You hit. The zombie dies!")
        self.assertEqual(film.plain("pick wild food at the pond, 3 map tiles from home, 4 to walk; nothing"), "pick wild food at the pond")
        self.assertEqual(film.plain("strike the zombie next to you, its health is 5 of 5"), "strike the zombie next to you")

    def test_leaves_out_what_was_undone(self):
        frames = [frame(0, 10), frame(1, 20), frame(2, 30), {**frame(3, 40), "since_start": 15}]
        self.assertEqual([f["frame"] for f in film.last_told(frames)], ["000000.jpg", "000003.jpg"])

    def test_stands_still_at_the_watchers_decision_only(self):
        said = [{"at": 11, "kind": "way", "by": "model", "choice": "on", "told": "go on", "leans": "on", "sure": .8},
                {"at": 21, "kind": "way", "by": "watcher", "choice": "back", "told": "turn back", "note": "two fast ones",
                 "asked": "Go on? Or not. (the model leans to on, 20% sure)"}]
        shown = list(film.shots([frame(0, 10), frame(1, 20), frame(2, 30)], said, "Claude", 10))
        cards = [(f["frame"], card, times > 15) for f, _s, _t, card, times in shown if card]
        self.assertEqual(cards, [("000001.jpg", ("Go on? The decision model was only 20% sure.", "Turn back", "Two fast ones"), True)])
        self.assertEqual(shown[-1][1].feed, [("model", "Go on", "the way, 80% sure"), ("watcher", "Turn back", "two fast ones")])

    def test_the_watcher_overrules(self):
        said = [{"at": 1, "kind": "trip", "by": "model", "choice": "a", "told": "to the wood", "leans": "a", "sure": .39},
                {"at": 2, "kind": "trip", "by": "watcher", "choice": "b", "told": "stay", "note": "", "asked": "Where to?"}]
        story = list(film.shots([frame(0, 10)], said, "Claude", 10))[-1][1]
        self.assertEqual(story.feed, [("watcher", "Stay", "")])

    def test_a_passing_state_is_not_told(self):
        said = [{"at": 1, "state": "health", "why": "due"}, {"at": 2, "state": "Tired", "why": "night"}]
        story = list(film.shots([frame(0, 10)], said, "Claude", 10))[-1][1]
        self.assertEqual(story.feed, [("rule", "Going to sleep", "Night")])

    def test_hours_at_one_spot_run_faster(self):
        still = [{**frame(n, n), "pos": [5, 5, 0]} for n in range(30)]
        self.assertEqual([f["at"] for f, *_ in film.shots(still, [], "Claude", 10)], [0, 1, 2, 3, 4, 5, 6, 8, 16, 24])
        still[20]["enemies"] = 1
        self.assertIn(20, [f["at"] for f, *_ in film.shots(still, [], "Claude", 10)])

    def test_tells_the_time_without_a_clock(self):
        frames = [frame(0, 10, time="11:59:50 AM"), frame(1, 30, time="???"), frame(2, 43300, time="Early evening")]
        self.assertEqual([f["time"] for f in film.with_clock(frames)], ["11:59:50 AM", "12:00:10 PM", "12:01:20 AM"])

    def test_only_the_day_asked_for(self):
        frames = [frame(0, 10), frame(1, 20, "Tuesday, Jul 28")]
        self.assertEqual([f["frame"] for f, *_ in film.shots(frames, [], "Claude", 10, "Jul 28")], ["000001.jpg"])


class Captions(unittest.TestCase):
    def test_written_only_while_filming(self):
        with tempfile.TemporaryDirectory() as d:
            game, folder = Game.__new__(Game), Path(d)
            game.notes = SimpleNamespace(state_dir=folder)
            game.caption(text="a")
            (folder / "filming").write_text(d)
            game.caption(text="b")
            self.assertEqual([json.loads(s)["text"] for s in (folder / "said.jsonl").read_text().splitlines()], ["b"])
