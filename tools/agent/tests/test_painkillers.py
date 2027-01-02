"""Aug 12: in moderate pain he found nothing at hand, five steps from the aspirins behind the den's door, and 30 naproxen lay next door."""
import json
import unittest

from .fake import Game, pilot


class Painkillers(unittest.TestCase):
    def setUp(self):
        self.g = Game(pos=[100, 100, 0])
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text(json.dumps([103, 95, 0]))
        self.p.places.way_facts, self.p.places.avoided = lambda *_a: "a short way", lambda *_a: False

    def test_those_in_the_den_are_reached_from_the_store(self):
        self.p.notes.seen = {"102,95,0": ["plastic bottle > 15 aspirins"], "120,95,0": ["plastic bottle > 30 naproxen"]}
        self.assertTrue(self.p.notes.at_store(self.p.body.PILLS))
        self.assertEqual("goto @102,95 1", [a for a in self.g.asked if a.startswith("goto")][-1])
        self.assertFalse(self.p.notes.at_store(self.p.body.PILLS))  # each place once a call

    def test_food_laid_by_in_the_den_stays_there(self):
        self.p.notes.seen = {"102,95,0": ["can of beans"]}
        self.assertFalse(self.p.notes.at_store(["beans"]))

    def test_known_ones_are_fetched_while_few_are_at_home(self):
        for here, trips in ((15, 1), (30, 0)):
            with self.subTest(here):
                self.p.notes.seen = {"102,95,0": [f"plastic bottle > {here} aspirins"], "104,75,0": ["plastic bottle > 30 naproxen"]}
                out = self.p.looting.pill_trips()
                self.assertEqual(trips, len(out))
                self.assertTrue(all("30 naproxen" in what and f"{here} at home" in what for what, _go in out))

    def test_none_from_the_house_of_others(self):
        self.p.notes.trips["owned"] = {"4,3": "a commune"}
        self.p.notes.seen = {"104,75,0": ["plastic bottle > 30 naproxen"]}
        self.assertEqual([], self.p.looting.pill_trips())


if __name__ == "__main__":
    unittest.main()
