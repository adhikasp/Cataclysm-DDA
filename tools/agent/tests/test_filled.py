"""Aug 9 and 10: the utility shelf stood in the window without glass @1758,963, pushed there by himself. The map draws the window,
so the "hole" was there again every half day: a wardrobe was to go where the shelf was, and the shelf was to fill another window."""
import unittest

from .fake import pilot
from .test_holes import PLAN, Plot


class Window(Plot):
    """The east wall has a window without glass @103,100; whoever stands by sees what it is, or what stands in it."""
    plan = [*PLAN[:3], '#....."', *PLAN[4:]]
    sight = 20
    name = "empty window"

    def glyph(self, x, y):
        return '"' if (x, y) == (103, 100) else super().glyph(x, y)

    def __call__(self, line):
        r = super().__call__(line)
        (px, py, _z), stands = self.s["pos"], [t for t in self.things if t[:2] == (103, 100)]
        near = max(abs(103 - px), abs(100 - py)) <= self.sight
        if line.startswith("look") and "features" in r and not near:
            r = {**r, "features": [f for f in r["features"] if (px + f["dx"], py + f["dy"]) != (103, 100)]}
        if line == "look 14 window":
            r = {**r, "center": self.s["pos"], "features": [{"dx": 103 - px, "dy": 100 - py, "name": self.name}] if near and not stands else []}
        if line.startswith("goto @103,100"):
            self.s["pos"] = [102, 100, 0]
        return r


class Filled(unittest.TestCase):
    def setUp(self):
        self.g = Window(pos=[100, 99, 0])
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[100, 99, 0]")
        self.assertEqual([[103, 100]], self.p.house.breaches())

    def test_a_window_with_a_shelf_in_it_is_no_hole(self):
        self.g.things = ((103, 100, "utility shelf"),)
        self.assertEqual([], self.p.house.breaches())
        self.assertEqual([], self.p.house.heavy_things(self.p.game.state()))  # nor does that shelf serve for the next one
        self.g.sight = 0
        self.assertEqual([], self.p.house.breaches())  # also from where he does not see it

    def test_nobody_moves_out_for_it(self):
        self.g.things = ((103, 100, "utility shelf"),)
        self.p.notes.trips["breach"] = [103, 100]
        self.p.house.breaches()
        self.assertEqual("", self.p.lodging.open_at())
        self.p.notes.trips.update(breach=[103, 100], bare=[[103, 100, 0], [97, 101, 0], [60, 60, 0]])
        self.p.house.breaches()
        self.assertEqual("@97,101", self.p.lodging.open_at())  # one that is open is told instead

    def test_nor_for_one_that_was_boarded_up(self):
        """Aug 10: boarded up at 12:57, and told as the open one again two hours later, from the den."""
        self.p.notes.trips["breach"] = [103, 100]
        self.p.house.planks_by = lambda *_a: 9
        self.p.crafts.build = lambda *_a: setattr(self.g, "name", "boarded up window")
        self.assertEqual(", boarded up", self.p.house.board_over(103, 100))
        self.g.sight = 0
        self.assertEqual("", self.p.lodging.open_at())
        self.assertEqual([], self.p.house.bare())

    def test_it_is_one_again_when_the_shelf_is_gone_or_only_a_chair(self):
        self.g.things = ((103, 100, "utility shelf"),)
        self.p.house.breaches()
        self.g.things = ()
        self.assertEqual([[103, 100]], self.p.house.breaches())
        self.g.things = ((103, 100, "chair"),)
        self.assertEqual([[103, 100]], self.p.house.breaches())

    def test_found_filled_on_coming_near_nothing_more_is_dragged_there(self):
        self.g.things, self.g.sight = ((103, 100, "utility shelf"), (99, 98, "wardrobe")), 1
        self.assertEqual([[103, 100]], self.p.house.breaches())
        self.p.house.push = lambda *a: self.fail(f"pushed {a}")
        self.assertEqual(", blocked already", self.p.house.board_over(103, 100))
        self.assertEqual([], self.p.house.breaches())


if __name__ == "__main__":
    unittest.main()
