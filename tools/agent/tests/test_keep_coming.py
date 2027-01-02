"""One after another at his own door. Aug 11: seven fights in a quarter of an hour, two steps from a door that shuts, and the last ones had him."""
import unittest
from unittest import mock

from pilot.days import day
from pilot.part import Interrupted
from tests.fake import Game, pilot
from tests.test_mind import Model


class Stream(unittest.TestCase):
    def setUp(self):
        self.g = Game(outside=True)
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[103, 100, 0]")
        self.p.machine.depth = 1
        self.p.mind.decider = Model(None, 0)
        self.p.guard.off = 1  # like inside a fight: no second one begins by itself

    def won(self, times):
        now = self.p.sky.hours(self.g.reply())
        self.p.combat.felled = [(now - .05 * i, [100, 101, 0]) for i in range(times)]

    def hiding(self):
        return next(s for s in self.p.machine.made(day()) if type(s).__name__ == "Hiding")

    def test_one_fight_is_no_stream(self):
        self.won(1)
        self.p.combat.enough(self.g.reply())

    def test_after_the_second_one_he_goes_in(self):
        self.won(2)
        self.p.errands.chosen = True
        with self.assertRaises(Interrupted):
            self.p.combat.fight()
        self.assertFalse(self.p.errands.chosen)
        self.assertTrue(self.hiding().wanted(self.p.machine.now()))

    def test_a_try_a_moment_before_does_not_keep_him_out(self):
        hiding = self.hiding()
        hiding.tried = self.p.machine.now().hours
        self.g.minutes += 1
        self.won(2)
        with self.assertRaises(Interrupted):
            self.p.combat.enough(self.g.reply())
        self.assertTrue(hiding.wanted(self.p.machine.now()))

    def test_not_behind_his_walls_not_far_away_not_long_ago(self):
        for change in ({"outside": False}, {"pos": [200, 100, 0]}):
            self.won(3)
            self.assertEqual(0, self.p.combat.arrivals({**self.g.reply(), **change}), change)
        self.won(3)
        self.g.minutes += 30
        self.assertEqual(0, self.p.combat.arrivals(self.g.reply()))

    def test_the_death_is_counted_where_it_happened(self):
        from pilot.fight import Fight
        fight = Fight(self.p.combat, 20)
        fight.moves = ["hit"]
        self.p.game.messages.append("The zombie dies!")
        with mock.patch.object(self.p.combat, "search_the_dead"):
            fight.wrap_up()
        self.assertEqual([100, 100, 0], self.p.combat.felled[0][1])

    def asked(self):
        s = self.g.reply()
        with mock.patch.object(self.p.mind, "judge", return_value="leave") as judge:
            self.p.combat.encounter(s, s["creatures"], {"hit": "", "indoors": ""}, .2)
        return judge

    def test_the_next_one_is_left_outside_by_rule_and_the_old_word_does_not_hold(self):
        self.g.enemy()
        self.assertEqual("fight", self.asked().call_args[0][4])
        self.p.combat.facing["stance"] = "fight"
        self.won(2)
        judge = self.asked()
        self.assertEqual("leave", judge.call_args[0][4])
        self.assertIn("one after another", judge.call_args[0][1])
        self.assertFalse(self.asked().called)  # and it is asked once, not at every turn


if __name__ == "__main__":
    unittest.main()
