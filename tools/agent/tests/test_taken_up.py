"""Aug 10: a zombie came while he took the desk before an open window apart. He killed it where he stood, and the desk stayed half
apart. Three walks for planks broke off for a biter 20 m off, and each time "no plank there any more" was told from half way."""
import unittest

from .fake import ZOMBIE, Game, pilot


class Broken(Game):
    """The first walks to @p far break off half way, since something far away came into view."""
    far, breaks, lying = "@110,100", 1, []

    def __call__(self, line):
        if line.startswith(f"goto {self.far}") and self.breaks:
            self.breaks -= 1
            self.asked.append(line)
            self.s["pos"] = [105, 100, 0]
            return self.reply(stopped="a new hostile came into view: slavering biter")
        return super().__call__(line)


class TakenUp(unittest.TestCase):
    def setUp(self):
        self.g = Broken()
        self.p = pilot(self.g)

    def test_a_walk_that_broke_off_for_something_far_away_goes_on(self):
        self.assertTrue(self.p.work.undisturbed("goto @110,100"))
        self.assertEqual([110, 100, 0], self.g.s["pos"])

    def test_planks_never_reached_are_still_there(self):
        self.g.breaks = 99
        self.p.notes.seen["110,100,0"] = ["3 x plank"]
        self.p.work.missing = "These components are missing: 4 planks"
        self.assertFalse(self.p.crafts.fetch_parts("@100,101"))
        self.assertEqual(["3 x plank"], self.p.notes.seen["110,100,0"])

    def test_no_walk_to_the_next_house_for_planks_while_something_comes(self):
        self.p.notes.seen["120,100,0"] = ["3 x plank"]
        self.p.work.missing = "These components are missing: 4 planks"
        self.g.s["creatures"] = [{**ZOMBIE, "dx": 0, "dy": -20, "dist": 20}]
        self.assertFalse(self.p.crafts.fetch_parts("@100,101"))
        self.assertNotIn("goto @120,100", self.g.asked)

    def build(self, fought):
        tries = []

        def work(line, *_a, **_k):
            tries.append(line)
            self.p.work.disturbed = fought
            if len(tries) > 1:
                self.p.game.messages.append("You have finished construction.")
            return len(tries) > 1
        self.p.work.undisturbed = work
        self.p.crafts.build("@100,101", "Take Apart Furniture")
        return len(tries)

    def test_a_build_is_taken_up_after_a_fight_on_the_same_tile(self):
        self.assertEqual(2, self.build(True))

    def test_but_not_when_nothing_disturbed_it(self):
        self.assertEqual(1, self.build(False))

    def test_nor_while_the_next_one_comes(self):
        self.g.s["creatures"] = [{**ZOMBIE, "dx": 0, "dy": -20, "dist": 20}]
        self.assertEqual(1, self.build(True))


if __name__ == "__main__":
    unittest.main()
