"""The hours of the day follow the season."""
import unittest

from .fake import Game, pilot


class Winter(unittest.TestCase):
    WINTER = [7.5, 17.25]

    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.sky = self.p.sky

    def on(self, clock, daylight=None):
        self.sky.clock = lambda _s: clock
        s = self.p.game.state()
        return {**s, "daylight": daylight} if daylight else s

    def test_late_july_stays_as_it_was(self):
        for hour in 0, 3, 4, 5, 12, 17, 21.5, 23:
            self.assertEqual(hour, self.sky.at(self.on(12), hour))

    def test_dark_goes_by_the_light_of_the_day(self):
        for clock, july, winter in (6, False, True), (12, False, False), (18, False, True), (22, True, True):
            self.assertEqual(july, self.sky.dark(self.on(clock)), clock)
            self.assertEqual(winter, self.sky.dark(self.on(clock, self.WINTER)), clock)

    def test_trips_by_day_end_before_an_early_night(self):
        self.sky.HOURS = "day"
        for clock, july, winter in (6, True, False), (12, True, True), (16, True, False):
            self.assertEqual(july, self.sky.out_hours(self.on(clock)), clock)
            self.assertEqual(winter, self.sky.out_hours(self.on(clock, self.WINTER)), clock)

    def test_trips_at_dusk_are_at_dusk(self):
        self.sky.HOURS = "dusk"
        self.assertTrue(self.sky.out_hours(self.on(16, self.WINTER)))
        self.assertFalse(self.sky.out_hours(self.on(19, self.WINTER)))

    def test_hours_rise_through_the_whole_day(self):
        s = self.on(12, self.WINTER)
        hours = [self.sky.at(s, h / 4) for h in range(97)]
        self.assertEqual(sorted(hours), hours)
        self.assertEqual((0, 24), (hours[0], hours[-1]))

    def test_nonsense_is_not_believed(self):
        self.assertEqual((4, 21.5), self.sky.daylight(self.on(12, [20, 3])))


if __name__ == "__main__":
    unittest.main()
