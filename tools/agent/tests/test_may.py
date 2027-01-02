"""What a state may not do, the game never hears, and where more is wanted another state does it."""
import unittest
from pathlib import Path

from pilot.days import before_a_step, day, newcomer, ready, rest, table
from pilot.machine import State
from pilot.part import Stop

from .fake import Game, pilot

LISTS = lambda: [*newcomer(), *day(), *ready(), *before_a_step(), *rest(60, True)]


class Enforced(unittest.TestCase):
    def start(self, **state):
        self.g = Game(**state)
        self.p = pilot(self.g)
        return self.p

    def told(self, line, *names):
        """What comes of a command given while these states are at work, each inside the one before."""
        states = {state.name: state for state in LISTS()}
        answer = []

        def inside(left):
            if not left:
                return answer.append(self.p.game.ask(line))
            state = states[left[0]]
            state.wanted = lambda now: None if answer else "test"
            state.act = lambda now: inside(left[1:])
            self.p.machine.run(self.p.machine.made([state]), self.p.machine.now().hours + 1)
        inside(names)
        return answer[0]

    def test_resting_he_does_not_leave_home(self):
        for name in ("Hurt", "Hungry", "Breath", "Wait", "StayIn", "Unready", "Recovering", "health", "water", "cooking"):
            for line in ("goto @400,400 1", "travel 3 4", "goto 300 0", "act control_vehicle"):
                self.start()
                r = self.told(line, name)
                self.assertFalse(r["ok"], (name, line))
                self.assertIn(f"{name} may not", r["error"])
                self.assertNotIn(line, self.g.asked)

    def test_each_has_its_own_list(self):
        for line, name, free in (("goto @110,105", "Wait", True), ("goto @145,100", "cooking", True), ("goto @145,100", "Wait", False),
                                 ("act sleep", "Tired", True), ("act sleep", "Hungry", False), ("make torch", "outfit", True), ("make torch", "Laden", False),
                                 ("act fire", "Siege", True), ("act fire", "cooking", False), ("travel 3 4", "Trip", True), ("take knife", "report", False),
                                 ("look 14", "report", True), ("act QUIT", "Parched", True), ("goto @101,100", "Parched", False)):
            self.start()
            self.assertEqual(free, self.told(line, name)["ok"], (line, name))

    def test_one_inside_another_may_no_more_than_both(self):
        for line, free in (("act sleep", False), ("make torch", True), ("travel 3 4", False)):
            self.start()
            self.assertEqual(free, self.told(line, "Trip", "Hungry")["ok"], line)
        self.start()
        self.assertFalse(self.told("make torch", "Breath", "Hungry")["ok"])

    def test_homeward_goes_home_and_picks_up_what_lies_near(self):
        for line, free in (("goto @120,100", True), ("travel -5 0", True), ("travel 4 0", False)):
            self.start(pos=[400, 100, 0])
            self.assertEqual(free, self.told(line, "Homeward")["ok"], line)
        for to, free in ((420, True), (480, False)):
            self.start(pos=[400, 100, 0])
            self.assertEqual(free, self.told(f"goto @{to},100", "Homeward", "Leftovers")["ok"], to)

    def test_by_hand_nothing_is_refused(self):
        p = self.start()
        for line in ("travel 3 4", "act sleep", "make torch"):
            self.assertTrue(p.game.ask(line)["ok"], line)

    def test_in_danger_he_may_run_and_shoot_and_then_it_is_over(self):
        m, seen = self.start().machine, []

        def act(now):
            with m.danger():
                seen.append([m.refused(line) for line in ("travel 3 4", "act fire", "act sleep")])
            seen.append([m.refused(line) for line in ("travel 3 4", "act fire")])
        state = next(s for s in day() if s.name == "Hurt")
        state.wanted, state.act = lambda now: None if seen else "test", act
        m.run(m.made([state]), m.now().hours + 1)
        self.assertEqual([None, None, "danger may not sleep"], seen[0])
        self.assertTrue(all(seen[1]))


class HandedOver(unittest.TestCase):
    def setUp(self):
        self.g, self.did = Game(), []
        self.p = pilot(self.g)
        self.m = self.p.machine

    def trip(self):
        self.did.append([level.name for level in self.m.levels])
        self.p.game.ask("goto @400,400")
        self.p.game.ask("goto @100,100")
        self.g.minutes += 90

    def states(self, build, name, act):
        states = build()
        for state in states:
            if state.name != "Outing":
                state.wanted = lambda now: None
        one = next(state for state in states if state.name == name)
        one.wanted, one.act = lambda now: None if len(self.did) > 1 else "test", act
        return self.m.made(states)

    def test_hurt_wants_water_another_state_goes_and_he_rests_on(self):
        def act(now):
            if not self.did:
                self.m.hand_over("water", self.trip)
            self.did.append("rests")
            self.g.minutes += 30
        self.m.run(self.states(day, "Hurt", act), self.m.now().hours + 5)
        self.assertEqual([["Outing"], "rests"], self.did)
        self.assertIn("goto @400,400", self.g.asked)

    def test_it_goes_up_to_the_loop_that_has_one(self):
        def evening(now):
            if self.did:
                self.did.append("rests")
                return
            self.m.run(self.states(lambda: rest(60), "Needs", lambda now: self.m.hand_over("water", self.trip)), now.hours + 1)
        self.m.run(self.states(ready, "Hurt", evening), self.m.now().hours + 5)
        self.assertEqual([["Outing"], "rests"], self.did)

    def test_what_did_not_help_is_not_tried_over_and_over(self):
        def act(now):
            self.m.hand_over("water", lambda: self.did.append("out"))
            self.did.append("rests")
            self.g.minutes += 30
        self.m.run(self.states(day, "Hurt", act), self.m.now().hours + .9)
        self.assertEqual(["out", "rests"], self.did)

    def test_only_who_names_it_may_hand_over(self):
        with self.assertRaisesRegex(Stop, "Laden may not send him out"):
            self.m.run(self.states(day, "Laden", lambda now: self.m.hand_over("water", self.trip)), self.m.now().hours + 1)
        self.assertEqual([], self.did)

    def test_on_a_trip_it_is_done_at_once(self):
        self.m.run(self.states(day, "Trip", lambda now: self.m.hand_over("water", self.trip) and self.did.append("on")), self.m.now().hours + 5)
        self.assertEqual([["Trip"], "on"], self.did)

    def test_every_way_to_the_water_leads_through_it(self):
        self.p.water.fetch = lambda settled: self.trip()
        for name in ("Parched", "Hurt", "Hungry", "health", "water"):
            self.did, self.m.handed = [], {}
            self.m.run(self.states(day, name, lambda now: self.p.water.provide() if not self.did else self.did.append("on")), self.m.now().hours + 3)
            self.assertEqual(["Outing"], self.did[0], name)


class Listed(unittest.TestCase):
    def test_every_state_says_what_it_may(self):
        for state in LISTS():
            self.assertTrue("may" in vars(type(state)) and type(state) is not State or "may" in vars(state), state.name)

    def test_the_table_in_the_readme_is_the_code(self):
        self.assertIn(table(), (Path(__file__).parent.parent / "pilot/README.md").read_text())
