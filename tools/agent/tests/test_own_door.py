"""Aug 5: he went from the store back to bed, and the den's door stayed open behind him for eleven hours. In the dark it is not
seen from the bed, so no open door was found."""
import unittest

from .fake import Game, pilot

SHUT = ["." * 41] * 22 + ["." * 20 + "+" + "." * 20] + ["." * 41] * 18  # two steps south of the bed
DOOR = (100, 102)


class Dark(Game):
    """A door is seen from beside it only; the map around him is drawn from what he knows."""
    open = True

    def __call__(self, line):
        beside = max(abs(self.s["pos"][0] - DOOR[0]), abs(self.s["pos"][1] - DOOR[1])) == 1
        if line == "act close" and beside:
            self.open = False
        self.draw()
        before = self.s["pos"][:2]
        r = super().__call__(line)
        if line.startswith("goto") and " 0 1 " in line + " ":  # one step of the way
            self.s["pos"][:2] = [a + (b > a) - (b < a) for a, b in zip(before, self.s["pos"])]
        dx, dy = self.draw()
        name = "open wood door" if self.open else "closed wood door"
        if line.startswith("look") and max(abs(dx), abs(dy)) <= 1 and (line.split()[-1] in name or line == "look 2"):
            return {**r, "features": [{"dx": dx, "dy": dy, "name": name}]}
        return r

    def draw(self):
        dx, dy = DOOR[0] - self.s["pos"][0], DOOR[1] - self.s["pos"][1]
        door = "@" if (dx, dy) == (0, 0) else "'" if self.open else "+"
        self.s["map"] = ["." * (20 + dx) + door + "." * (20 - dx) if i == 20 + dy else "." * 41 for i in range(41)]
        return dx, dy


class OwnDoor(unittest.TestCase):
    def setUp(self):
        self.g = Dark(map=SHUT)
        self.g.s["pos"] = [100, 100, 0]
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 100, 0]")
        self.p.notes.base_file.write_text("[100, 105, 0]")

    def test_shut_when_he_comes_back_to_bed(self):
        self.g.s["pos"] = [100, 105, 0]
        self.p.house.to_den()
        self.assertFalse(self.g.open)
        self.assertEqual([100, 100, 0], self.g.s["pos"])

    def test_shut_before_time_passes(self):
        self.p.work.wait(30)
        self.assertFalse(self.g.open)
        self.assertLess(self.g.asked.index("act close"), self.g.asked.index("act wait"))
        self.assertEqual([100, 100, 0], self.g.s["pos"])

    def test_shut_before_he_makes_something(self):
        """Aug 11: he purified water for forty minutes with the den open behind him, and two of them walked in."""
        self.p.crafts.make("1 clean water")
        self.assertFalse(self.g.open)
        self.assertLess(self.g.asked.index("act close"), self.g.asked.index("make 1 clean water"))
        self.assertEqual([100, 100, 0], self.g.s["pos"])

    def test_a_shut_one_is_left_alone(self):
        self.g.open = False
        self.p.work.wait(30)
        self.assertNotIn("act close", self.g.asked)
        self.assertEqual([100, 100, 0], self.g.s["pos"])

    def test_shut_by_the_games_word_though_the_map_is_behind(self):
        """Aug 3: shut, still drawn open for that moment, and from then on the house "stood open" for good."""
        self.p.notes.trips["doors"] = [list(DOOR)]
        ask = self.p.game.ask
        for word, gap in (("You close the open wood door.", False), ("There is nothing that can be closed nearby.", True)):
            self.g.open = True
            self.g.s["pos"] = [100, 101, 0]
            self.p.game.ask = lambda line, *a, **k: {"ok": True, "messages": [word]} if line == "act close" else \
                {**ask(line), "features": []} if line == "look 2" else ask(line, *a, **k)
            self.p.house.block = lambda x, y: " and nothing to block it with"
            self.p.house.lock_up()
            self.assertEqual(gap, DOOR in self.p.house.gaps)
        self.g.open = False  # seen shut the next time he looks
        self.p.house.lock_up()
        self.assertFalse(self.p.house.gaps)

    def test_a_companion_in_the_doorway_is_no_hole(self):
        """Aug 14: Francisco stood in the den's doorway; it was noted as a hole for good, and moving out was on offer."""
        self.p.notes.trips["doors"] = [list(DOOR)]
        self.g.s["pos"] = [100, 101, 0]
        ask = self.p.game.ask
        self.p.game.ask = lambda line, *a, **k: {"ok": True, "messages": ["There is nothing that can be closed nearby."]} \
            if line == "act close" else {**ask(line), "features": []} if line == "look 2" else ask(line, *a, **k)
        self.p.house.shut = lambda *a: ""
        self.p.house.block = lambda x, y: " and nothing to block it with"
        self.p.house.gaps.add(DOOR)
        self.g.s["creatures"] = [{"name": "Francisco", "person": True, "follows": True, "dist": 1, "dx": 0, "dy": 1, "mood": "Following",
                                     "attitude": "friendly"}]
        self.p.house.close_up()
        self.assertFalse(self.p.house.gaps)
        self.g.s["creatures"] = []  # the same door with nobody in it
        self.p.house.close_up()
        self.assertEqual({DOOR}, self.p.house.gaps)


if __name__ == "__main__":
    unittest.main()
