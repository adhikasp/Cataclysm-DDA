"""What comes first, and that nothing goes on for ever."""
import unittest

from pilot.machine import Chore, Outing, State
from pilot.part import Fenced, HandOver, Interrupted, Stop

from .fake import Game, pilot


class Told(State):
    """A state for a test: wanted as long as @p when says so, and @p do is what it does."""

    def __init__(self, label, when, do, lasting=False, vital=False):
        self.label, self.when, self.do, self.lasting, self.vital = label, when, do, lasting, vital

    @property
    def name(self):
        return self.label

    def wanted(self, now):
        return "test" if self.when(now) else None

    def act(self, now):
        return self.do()


class Order(unittest.TestCase):
    def setUp(self):
        self.g, self.did = Game(), []
        self.m = pilot(self.g).machine

    def work(self, name, minutes=10):
        def do():
            self.did.append(name)
            self.g.minutes += minutes
        return do

    def run_states(self, *states, hours=1):
        return self.m.run(self.m.made(list(states)), self.m.now().hours + hours)

    def test_the_urgent_comes_first_again_after_every_step(self):
        thirst = Told("drink", lambda now: len(self.did) == 2, self.work("drink"))
        self.assertTrue(self.run_states(thirst, Told("work", lambda now: True, self.work("work"), lasting=True), hours=.8))
        self.assertEqual(["work", "work", "drink", "work", "work"], self.did)

    def test_nothing_to_do(self):
        self.assertFalse(self.run_states(Told("never", lambda now: False, self.work("never"))))

    def test_a_change_of_mind_takes_no_time(self):
        told = Told("decide", lambda now: not self.did, lambda: self.did.append("decide") or True)
        stay = Told("stay in", lambda now: self.did, self.work("stay in"), lasting=True)
        self.assertTrue(self.run_states(stay, told, hours=.3))
        self.assertEqual(["decide", "stay in", "stay in"], self.did)

    def test_what_gets_nowhere_makes_room(self):
        self.run_states(Told("stuck", lambda now: True, self.work("stuck", 0)), Told("work", lambda now: True, self.work("work"), lasting=True), hours=.4)
        self.assertEqual(3, self.did.count("stuck"))
        self.assertIn("work", self.did)

    def test_nothing_goes_on_past_what_is_vital(self):
        with self.assertRaisesRegex(Stop, "heal gets nowhere"):
            self.run_states(Told("heal", lambda now: True, self.work("heal", 0), vital=True), Told("work", lambda now: True, self.work("work"), lasting=True))

    def test_going_in_circles_ends(self):
        there = [0]

        def hop():
            there[0] ^= 1
            self.g.s["pos"][0] = 100 + there[0]
        with self.assertRaises(Stop):
            self.run_states(Told("hop", lambda now: True, hop, lasting=True))

    def test_a_wish_the_house_rules_forbid_for_now_stops_nothing(self):
        """Groans at the wall: the trip for water waited, and the whole day with it."""
        def forbidden():
            self.did.append("asked")
            raise Fenced("groans")

        def wish():
            raise HandOver("fetch water", forbidden)
        thirst = Chore("water", 0, lambda me, now: wish(), .5)
        self.assertTrue(self.run_states(Outing(), thirst, Told("work", lambda now: True, self.work("work"), lasting=True), hours=.4))
        self.assertEqual(1, self.did.count("asked"))
        self.assertIn("work", self.did)

    def test_chores_only_when_due(self):
        chore = Chore("tidy", 0, lambda me, now: self.did.append("tidy"), .5)
        self.run_states(chore, Told("work", lambda now: True, self.work("work", 20), lasting=True), hours=1)
        self.assertEqual(["tidy", "work", "work", "tidy", "work"], self.did)

    def test_cut_short_starts_from_the_top(self):
        def attacked():
            self.did.append("attacked")
            self.g.minutes += 5
            self.g.s["stamina"] = "|"
            raise Interrupted("they keep coming")

        def breathe():
            self.work("breathe")()
            self.g.s["stamina"] = "|||||"
        self.run_states(Told("breathe", lambda now: now.s["stamina"] == "|", breathe),
                        Told("work", lambda now: "attacked" not in self.did, attacked), hours=1)
        self.assertEqual(["attacked", "breathe"], self.did)
