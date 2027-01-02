"""The day as a whole: which state is chosen in which plight."""
import types
import unittest
from unittest import mock

from pilot.days import NightEyes, Trip, day
from pilot.loose import BAGS, TAKEN_OFF

from .fake import Game, pilot


class StartedInAFight(unittest.TestCase):
    def test_goes_on_after_it(self):
        """The whole run ended once, because the day began with a zombie holding him."""
        g = Game()
        p = pilot(g)
        g.enemy()

        def fight(_within):
            g.minutes += 2
            g.quiet()
            g.s["hp"].update(torso="|")
        p.combat.fight, p.combat.pulp, p.kitchen.food_left = fight, lambda *_a: None, lambda *_a: 5
        with mock.patch("pilot.days.day", list):
            p.days.campaign(1)
        self.assertTrue(any("badly hurt after a fight: what comes first now?" in line for line in p.game.log_lines), p.game.log_lines)


class ShortTrip(unittest.TestCase):
    def test_a_trip_that_was_over_at_once_does_not_end_the_day(self):
        trip = Trip()
        trip.errands = types.SimpleNamespace(go_out=lambda _s: None)
        trip.notes = types.SimpleNamespace(keep_save=lambda: None)
        self.assertTrue(trip.act(types.SimpleNamespace(s={}, hours=1)))


class TiredBeforeDusk(unittest.TestCase):
    def test_bed_and_trip_agree_on_the_hour(self):
        """On Jul 31 at 4:50 PM nobody went to bed, as the trip came first, and the trip began an hour and a half too early."""
        g = Game(tiredness="Tired")
        p = pilot(g)
        p.notes.trips["hours"] = "dusk"
        for clock, why in (16, "tired"), (16.8, "not the time for trips"), (17.2, "not the time for trips"), (18.6, None):
            p.sky.clock = lambda _s, clock=clock: clock
            self.assertEqual(why, p.places.unready(p.game.state()), clock)


class WhatComesFirst(unittest.TestCase):
    def first(self, before=lambda p: None, **state):
        """The name of the first state that is wanted, chores aside."""
        g = Game(**state)
        p = pilot(g)
        p.water.water_left = lambda *_a: 20
        p.kitchen.food_left = lambda *_a: 5
        p.places.unready = lambda s: None
        p.mind.breaker = True
        before(p)
        now = p.machine.now()
        return next((s.name for s in p.machine.made(day()) if s.__class__.__name__ != "Chore" and s.wanted(now)), None)

    def test_well_by_day(self):
        self.assertIn(self.first(), ("Errand", "Siege", "Trip"))

    def test_winded_before_anything(self):
        self.assertEqual("Breath", self.first(lambda p: p.loose.note(TAKEN_OFF, ["jacket"]), stamina="||", hunger="Very hungry"))

    def test_dressed_before_he_goes_for_wood(self):
        """He died at the east door: undressed, winded, and off for firewood."""
        self.assertEqual("Undressed", self.first(lambda p: p.loose.note(TAKEN_OFF, ["ballistic vest"]), hunger="Very hungry"))

    def test_bags_lie_where_an_enemy_stands(self):
        foe = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 12, "dx": 12, "dy": 0}
        self.assertEqual("Leftovers", self.first(lambda p: p.loose.note(BAGS, ["pack"])))
        self.assertNotEqual("Leftovers", self.first(lambda p: p.loose.note(BAGS, ["pack"]), creatures=[foe]))

    def test_goggles_on_in_the_dark_out_there_only(self):
        """He walked through the night with them in a pouch."""
        for hour, away, lit, wanted in (23, True, False, "on"), (23, False, False, None), (12, True, True, "off"), (23, True, True, None):
            g = Game(pos=[200, 100, 0] if away else [100, 100, 0])
            p = pilot(g)
            p.sky.clock = lambda _s, hour=hour: hour
            p.gear.goggles = mock.Mock(return_value=lit)
            if wanted is None and away:
                p.gear.eyes_right(p.game.state())
            now = p.machine.now()
            why = NightEyes.wanted(p.machine.made([NightEyes()])[0], now)
            self.assertEqual(wanted, why and why.split()[-1], (hour, away))

    def test_home_before_healing(self):
        self.assertEqual("Homeward", self.first(pos=[200, 100, 0], hp={"head": "||", "torso": "|"}))

    def test_loot_is_put_away_before_the_next_trip(self):
        self.assertEqual("Laden", self.first(carry="91%"))
        self.assertEqual("Homeward", self.first(carry="91%", pos=[200, 100, 0]))

    def test_hurt(self):
        self.assertEqual("Hurt", self.first(hp={"head": "|||||", "torso": "||"}))
        self.assertEqual("Recovering", self.first(pain="Severe pain"))  # the house is shut, and short stores are a question

    def test_hungry(self):
        self.assertEqual("Hungry", self.first(hunger="Very hungry"))

    def test_stays_in_after_nothing_was_worth_it(self):
        def nothing(p):
            p.days.in_until = 1e9
        self.assertEqual("StayIn", self.first(nothing))
