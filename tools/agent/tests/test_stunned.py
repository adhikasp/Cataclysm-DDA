"""Stunned, each step goes off in a random direction: he once stood three steps from the water and never got there."""
import unittest

from tests.fake import Game, ZOMBIE, pilot


class Stunned(unittest.TestCase):
    def setUp(self):
        self.game = Game(effects=["Stunned"])
        self.p = pilot(self.game)
        self.game.asked.clear()

    def test_stands_still_until_it_has_passed(self):
        self.game.events = [("act pause", lambda g: None), ("act pause", lambda g: g.s.update(effects=[]))]
        self.p.game.ask("goto @103,100")
        acts = [a for a in self.game.asked if a != "state"]
        self.assertEqual(acts, ["act pause 15", "act pause 15", "goto @103,100"])

    def test_does_not_stand_there_with_an_enemy_near(self):
        self.game.s["creatures"] = [dict(ZOMBIE)]
        self.p.game.ask("goto @103,100")
        self.assertNotIn("act pause 15", self.game.asked)

    def test_goes_on_when_no_time_passes(self):
        self.game.frozen = True
        self.p.game.ask("goto @103,100")
        self.assertEqual(self.game.asked.count("act pause 15"), 1)

    def test_a_walk_that_broke_off_is_taken_up_again(self):
        self.game.s["effects"] = []
        send, tries = self.p.game.send, []

        def once_broken(line):
            if line.startswith("goto"):
                tries.append(line)
                if len(tries) == 1:
                    return {**self.game.reply(), "stopped": "interrupted before arriving, see messages"}
            return send(line)
        self.p.game.send = once_broken
        self.assertTrue(self.p.work.undisturbed("goto @103,100"))
        self.assertEqual(len(tries), 2)


if __name__ == "__main__":
    unittest.main()
