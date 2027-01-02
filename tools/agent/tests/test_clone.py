"""A clone gets what the autopilot knows, but not what belongs to the running game, and overwrites no saves."""
import contextlib
import io
import tempfile
import unittest
from importlib.machinery import SourceFileLoader
from importlib.util import module_from_spec, spec_from_loader
from pathlib import Path
from unittest import mock

PATH = str(Path(__file__).resolve().parents[1] / "cdda-agent")


def tool():
    spec = spec_from_loader("cdda_agent", SourceFileLoader("cdda_agent", PATH))
    module = module_from_spec(spec)
    with mock.patch("sys.dont_write_bytecode", True):
        spec.loader.exec_module(module)
    return module


class Clone(unittest.TestCase):
    def setUp(self):
        here = tempfile.TemporaryDirectory()
        self.addCleanup(here.cleanup)
        self.tool, self.state, self.target = tool(), Path(here.name, "first"), Path(here.name, "second")
        self.state.mkdir()
        self.tool.STATE = self.state
        self.sent = []

    def ask(self, lines):
        self.sent += lines
        (self.target / "agent.sock").touch()
        return iter([{"ok": True}])

    def clone(self, *args):
        with mock.patch.object(self.tool, "ask", self.ask), contextlib.redirect_stdout(io.StringIO()):
            self.tool.clone(str(self.target), *args)

    def test_takes_the_notes_along(self):
        for name in ("places.json", "pid", "breaker.json", "live.log"):
            (self.state / name).write_text("x")
        self.clone("7")
        self.assertEqual(self.sent, [f"clone 7 {self.target}"])
        self.assertEqual({f.name for f in self.target.iterdir()}, {"places.json", "agent.sock"})

    def test_keeps_saves_that_are_there(self):
        (self.target / "user").mkdir(parents=True)
        with self.assertRaises(SystemExit):
            self.clone()
        self.assertEqual(self.sent, [])


if __name__ == "__main__":
    unittest.main()
