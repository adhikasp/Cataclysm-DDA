"""Badly hurt he stays in: the walks that killed him are refused, whoever asks for them."""
import unittest

from pilot.days import day
from pilot.part import Stop

from .fake import Game, pilot

SHOCK = {"effects": ["Severe Hypovolemic Shock"]}


class Fence(unittest.TestCase):
    def start(self, **state):
        self.g = Game(**state)
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[99, 94, 0]")
        return self.p

    def walks(self):
        return [line for line in self.g.asked if line.startswith(("goto", "travel"))]

    def test_hurt_he_goes_nowhere_far(self):
        p = self.start(**SHOCK)
        for line in ("goto @120,100 1", "travel 60,40"):
            r = p.game.ask(line)
            self.assertFalse(r["ok"])
            self.assertIn("has lost much blood", r["error"])
        self.assertEqual([], self.walks())
        self.assertTrue(p.game.ask("goto @99,94")["ok"])
        self.assertEqual(["goto @99,94 indoors"], self.walks())

    def test_he_may_always_come_nearer(self):
        p = self.start(**SHOCK, pos=[112, 100, 0])
        self.assertTrue(p.game.ask("goto @106,100")["ok"])
        self.assertFalse(p.game.ask("goto @113,100")["ok"])

    def test_with_blood_running_cloth_may_be_fetched_from_the_next_room(self):
        p = self.start(wounds=[{"part": "torso", "can_treat": True, "bleeding": "bad"}])
        self.assertTrue(p.game.ask("goto @108,100")["ok"])
        self.assertFalse(p.game.ask("goto @116,100")["ok"])

    def test_no_fence_for_the_well_the_attacked_the_far_and_the_let_out(self):
        foe = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 3, "dx": 3, "dy": 0}
        for state in ({}, {**SHOCK, "creatures": [foe]}, {**SHOCK, "pos": [300, 100, 0]}):
            self.start(**state).game.ask("goto @130,100")
            self.assertEqual(["goto @130,100"], self.walks())
        p = self.start(**SHOCK)
        p.notes.trips["let_out"] = p.sky.hours(p.game.state())
        self.assertTrue(p.game.ask("goto @130,100")["ok"])

    def test_no_walk_for_firewood(self):
        """Death No. 5: water to boil, no wood, and off through the dark house with soldiers at the wall."""
        p = self.start(**SHOCK)
        p.notes.seen["108,108,0"] = ["wooden chair"]
        self.assertFalse(p.fire.firewood())
        self.assertFalse(p.walking.walk_rooms())
        with self.assertRaises(Stop):
            p.kitchen.cook()
        self.assertEqual([], self.walks())

    def test_what_was_out_of_bounds_is_not_forgotten(self):
        p = self.start(**SHOCK)
        p.notes.seen["115,100,0"] = ["cotton sheet"]
        self.assertFalse(p.body.cotton())
        self.assertEqual(["cotton sheet"], p.notes.seen["115,100,0"])

    def test_the_day_begins_with_it(self):
        p = self.start(**SHOCK, hunger="Very hungry")
        now = p.machine.now()
        self.assertEqual("Recovering", next(s.name for s in p.machine.made(day()) if s.wanted(now)))

    def test_soldiers_near_the_house_count_as_lurking(self):
        p = self.start(creatures=[{"name": "feral soldier", "attitude": "hostile", "health": "|||||", "dist": 25, "dx": 25, "dy": 0}])
        self.assertTrue(p.foes.stalked(p.game.state()))


class Waiting(unittest.TestCase):
    def test_time_passes_with_and_without_a_watch(self):
        for watch in (True, False):
            g = Game()
            g.watch, before = watch, g.minutes
            self.assertTrue(pilot(g).work.wait(60))
            self.assertAlmostEqual(60, g.minutes - before, delta=1)

    def test_a_rest_that_is_none_is_given_up(self):
        g = Game(pain="Severe pain")
        g.frozen = True
        p = pilot(g)
        p.body.needs = lambda: None
        with self.assertRaises(Stop) as stop:
            p.body.rest(60)
        self.assertIn("no time passes", str(stop.exception))

    def test_recovering_passes_the_time_near_the_den(self):
        g = Game(**SHOCK)
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left = p.kitchen.food_left = lambda *_a: 20
        before = g.minutes
        p.refuge.sit_out(3)
        self.assertGreaterEqual(g.minutes - before, 180)
        for line in g.asked:
            if line.startswith("goto @"):
                x, y = map(int, line.split()[1][1:].split(","))
                self.assertLessEqual(min(max(abs(x - 100), abs(y - 100)), max(abs(x - 99), abs(y - 94))), 4, line)


if __name__ == "__main__":
    unittest.main()
