"""Aug 12: a headless horror stood 34 m from the window, and two minutes later he left the den for a protein bar."""
import unittest

from .fake import ZOMBIE, Game, pilot

HORROR = {**ZOMBIE, "name": "headless horror", "speed": "It is much faster than you.", "pace": 1.6, "health": "|||||"}


class Hunters(unittest.TestCase):
    def after(self, foe, pos=(100, 100, 0), dist=34):
        g = Game(pos=list(pos))
        p = pilot(g)
        p.notes.den_file.write_text("[103, 95, 0]")
        p.mind.started = True
        g.s["creatures"] = [{**foe, "dx": dist, "dy": 0, "dist": dist}]
        p.game.state()
        g.quiet()
        g.minutes += 2
        return p.foes.stalked(p.game.state()), p

    def test_a_quick_and_strong_one_seen_from_the_window_keeps_him_in(self):
        stalked, p = self.after(HORROR)
        self.assertTrue(stalked)
        self.assertIn("headless horror", p.foes.who_is_about())

    def test_a_slow_or_weak_one_does_not(self):
        self.assertFalse(self.after(ZOMBIE)[0])
        self.assertFalse(self.after({**HORROR, "speed": "It is much slower than you.", "pace": .4})[0])
        self.assertFalse(self.after({**ZOMBIE, "name": "zombie dog", "pace": 1.3})[0])

    def test_one_met_far_from_home_is_no_reason(self):
        self.assertFalse(self.after(HORROR, pos=(900, 900, 0))[0])


if __name__ == "__main__":
    unittest.main()
