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

    def test_waiting_bears_more_than_a_minute_of_blows_at_once(self):
        g = Banged()
        p = pilot(g)
        since = g.minutes
        p.work.long_work("pick 1 hour", "", None)
        self.assertGreater(g.minutes - since, 4)


if __name__ == "__main__":
    unittest.main()
