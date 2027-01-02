"""Going back undoes what the autopilot learned too, and what is undone can still be looked at."""
import json
import tempfile
import unittest
from pathlib import Path

from kept import keep, rewind


class Kept(unittest.TestCase):
    def setUp(self):
        here = tempfile.TemporaryDirectory()
        self.addCleanup(here.cleanup)
        self.state, self.target = Path(here.name, "state"), Path(here.name, "kept")
        (self.state / "user/save/World").mkdir(parents=True)
        self.write("alive", {"no_water": {}})

    def write(self, world, trips):
        (self.state / "user/save/World/player").write_text(world)
        (self.state / "trips.json").write_text(json.dumps(trips))

    def test_notes_go_back_with_the_save(self):
        keep(self.state, self.target)
        self.write("dead", {"no_water": {"1,1": 5}})
        (self.state / "post.json").write_text("[1]")  # only made in the undone run
        (self.state / "messages.log").write_text("how he died")
        undone = rewind(self.state, self.target)
        self.assertEqual((self.state / "user/save/World/player").read_text(), "alive")
        self.assertEqual(json.loads((self.state / "trips.json").read_text()), {"no_water": {}})
        self.assertFalse((self.state / "post.json").exists())
        self.assertEqual((self.state / "messages.log").read_text(), "how he died")
        self.assertEqual([f.name for f in (self.state / "user/save").iterdir()], ["World"])
        self.assertEqual((undone / "World/player").read_text(), "dead")
        self.assertTrue((self.target / "agent-notes/trips.json").exists())  # can be gone back to again

    def test_a_bare_save_is_refused_and_nothing_lost(self):
        self.target.mkdir()
        with self.assertRaises(ValueError):
            rewind(self.state, self.target)
        self.assertEqual((self.state / "user/save/World/player").read_text(), "alive")


if __name__ == "__main__":
    unittest.main()
