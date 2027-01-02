"""Aug 13, lost fight No. 25: from a den with one door he "ran away" to a spot in the street, through the two that stood in that door."""
import unittest

from .fake import Game, pilot


def den(*doors):
    """A room of three by three around him, with these gaps (dx, dy) in its walls; open ground outside."""
    rows = [["."] * 41 for _ in range(41)]
    for x in range(-2, 3):
        for y in range(-2, 3):
            if max(abs(x), abs(y)) == 2:
                rows[y + 20][x + 20] = "#"
    for (x, y), ch in doors:
        rows[y + 20][x + 20] = ch
    return ["".join(r) for r in rows]


class WalledIn(unittest.TestCase):
    def ways(self, *doors, outside=False, foe=(0, 3), run=True):
        g = Game(map=den(*doors), outside=outside)
        foes = [{"name": "dissoluted devourer", "dist": max(map(abs, foe)), "dx": foe[0], "dy": foe[1], "pace": .8}]
        p = pilot(g)
        p.guard.off = 1
        return [(x - 100, y - 100) for _lead, x, y in p.house.way_out(g.reply(), foes, run, foes)]

    def test_no_way_out_through_the_door_it_stands_in(self):
        for run in (True, False):
            for at in ((0, 2), (0, 3)):
                self.assertEqual([], self.ways(((0, 2), "'"), foe=at, run=run))

    def test_a_second_door_is_one_open_or_shut(self):
        for ch in "'+":
            self.assertTrue(self.ways(((0, 2), "'"), ((0, -2), ch)))

    def test_with_it_still_far_from_the_door_he_gets_out(self):
        self.assertTrue(self.ways(((0, 2), "'"), foe=(0, -9)))


if __name__ == "__main__":
    unittest.main()
