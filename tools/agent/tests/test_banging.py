"""Aug 12: one beat at the west wall for an hour, every blow asked whether to stop waiting, and a rest of nine seconds
was called getting nowhere."""
import unittest

from .fake import Game, pilot

HEARD = {"category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY",
         "windows": [{"name": "QUERY_POPUP", "lines": ["Heard whump! Stop waiting? (Case Sensitive)"]}]}


class Banged(Game):
    """A blow every second, and a fresh list after every hundred."""
    blows = 0

    def __call__(self, line):
        if line == "pick 1 hour" or line == "act NO":
            self.asked.append(line)
            self.minutes += 1 / 60
            self.blows += 1
            return self.reply() if self.stops(self.blows) else self.reply(**HEARD)
        return super().__call__(line)

    def stops(self, blows):
        return False


class Parched(Banged):
    """The same warning every turn, until it is ignored."""
    def __call__(self, line):
        if line == "act IGNORE":
            self.asked.append(line)
            self.minutes += 60
            return self.reply()
        r = super().__call__(line)
        told = {"name": "QUERY_POPUP", "lines": ["You are dangerously dehydrated! Stop waiting? (Case Sensitive)"]}
        return {**r, "windows": [told]} if r.get("category") == HEARD["category"] else r


class Banging(unittest.TestCase):
    def rest(self, game, minutes=60):
        p = pilot(game)
        p.learning.train = lambda: False
        p.house.in_den = lambda s: True
        p.notes.trips["no_training"] = 1e9
        p.days.pass_time(minutes)
        return p

    def test_a_few_seconds_of_rest_are_not_getting_nowhere(self):
        g = Banged()
        g.stops = lambda blows: blows % 9 == 0
        since = g.minutes
        self.rest(g)
        self.assertGreaterEqual(g.minutes - since, 59)

    def test_thirst_told_every_turn_does_not_end_the_rest(self):
        """Aug 14: parched, half an hour behind the door was five minutes, and after each he walked through the dark house."""
        g = Parched()
        p = pilot(g)
        p.work.long_work("pick 1 hour", "", None)
        self.assertIn("act IGNORE", g.asked)
        self.assertNotIn("act NO", g.asked)

    def test_waiting_bears_more_than_a_minute_of_blows_at_once(self):
        g = Banged()
        p = pilot(g)
        since = g.minutes
        p.work.long_work("pick 1 hour", "", None)
        self.assertGreater(g.minutes - since, 4)


if __name__ == "__main__":
    unittest.main()
