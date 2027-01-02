"""Jan 2: the free model said "too many requests", and the survivor's whole day stood still until somebody looked."""
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import decide


class Busy(unittest.TestCase):
    def setUp(self):
        self.now, self.replies = 100., []
        self.d = decide.Decider(Path(tempfile.mkdtemp()))
        self.d.key, self.d.models = "k", ["a:free"]
        self.d._ask_model = self.model
        for name, what in (("monotonic", lambda: self.now), ("sleep", self.sleep)):
            patch = mock.patch.object(decide.time, name, what)
            patch.start()
            self.addCleanup(patch.stop)

    def sleep(self, seconds):
        self.now += seconds

    def model(self, name, _text, _questions):
        reply = self.replies.pop(0)
        if isinstance(reply, int):
            self.d.busy_until[name] = self.now + reply
            return None
        return reply

    def test_a_short_rush_is_waited_out(self):
        self.replies = [5, {"q": 1}]
        self.assertEqual({"q": 1}, self.d.ask("", {}))

    def test_it_asks_only_once_more(self):
        self.replies = [5, 5, {"q": 1}]
        self.assertIsNone(self.d.ask("", {}))

    def test_a_day_without_calls_is_not(self):
        self.replies = [600, {"q": 1}]
        self.assertIsNone(self.d.ask("", {}))
        self.assertEqual(100., self.now)


if __name__ == "__main__":
    unittest.main()
