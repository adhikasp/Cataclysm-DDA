"""Water heaters and tanks: shut, so that nobody sees what is in them. One stood two rooms from the den of a man who dried
out on Aug 6, with the pond besieged, and no question named it."""
import re
import unittest

from pilot.part import Stop

from .fake import Game, pilot

HEATER = [1485, 1036, 0]


class House(Game):
    """A house with a water heater, that holds @p litres, and some empty bottles."""

    def __init__(self, litres, bottles=2, what="water", **state):
        super().__init__(**{"pos": [1472, 1040, 0], "thirst": "Dehydrated", "hunger": "", **state})
        self.left, self.bottles, self.what, self.at = litres, bottles, what, ""

    def __call__(self, line):
        r = super().__call__(line)
        near = max(abs(self.s["pos"][i] - HEATER[i]) for i in (0, 1))
        if line.startswith("goto @1485,1036"):
            self.s["pos"][:2] = [1484, 1037] if line.endswith(" 1") else self.s["pos"][:2]
            return self.reply(ok=line.endswith(" 1"))
        if line.startswith("look") and near <= 20:
            return {**r, "features": [{"name": "water heater", "dx": HEATER[0] - self.s["pos"][0], "dy": HEATER[1] - self.s["pos"][1]}]}
        if line == "act examine":
            self.at = "where"
            return self.reply(windows=["Examine terrain where?"])
        if self.at == "where":
            self.at = ""
            if line != "act RIGHTUP" or near > 1:
                return self.reply(messages=["Nothing to examine there."])
            if self.left <= 0:
                return self.reply(messages=["It is empty.", "You don't have any drinks to fill the water heater with."])
            self.at = "tank"
            return self.reply(category="UILIST", menu={"title": f"Water heater with {self.what} ({self.left * 4:.0f})    {self.left:g} L / 100 L",
                                                       "entries": [f"Dispense or dump {self.what}", "Have a drink", "Refill"]})
        if self.at == "tank" and line == "pick Dispense":
            self.at = "pour"
            return self.reply(category="UILIST", menu={"title": f"What to do with the {self.what}?", "entries": ["Pour into a container", "Pour on the ground"]})
        if self.at == "pour" and line == "pick Pour into":
            self.at = "bottle"
            return self.reply(category="INVENTORY", highlighted=["empty gallon jug   3.75 L"] if self.bottles else [])
        if self.at == "bottle" and line == "act CONFIRM":
            self.at, self.bottles, self.left = "", self.bottles - 1, max(0, self.left - 3.75)
        return r


class Toilet(House):
    """He stands beside a toilet, or at the edge of a @p pond, which the game tells without litres."""

    def __init__(self, litres, pond=False):
        super().__init__(litres, bottles=1)
        self.pond = pond

    def __call__(self, line):
        if line == "act examine":
            self.at = "pour"
            return self.reply(category="UILIST", menu={"title": "What to do with the water?", "entries": ["Pour into a container", "Have a drink"]})
        r = super().__call__(line)
        if line.startswith("look 1"):
            r = {**r, "center": self.s["pos"], "items": [] if self.pond or not self.left else [{"dx": 1, "dy": 1, "names": [f"water [{self.left:.2f} L]"]}]}
        return r


class Springs(unittest.TestCase):
    def test_only_what_flows_in_again_is_a_spring(self):
        """Aug 11: one jar filled from a toilet, and the toilet was "10 L or more", the nearest water of all."""
        for pond in (False, True):
            p = pilot(Toilet(5, pond))
            p.notes.owned = lambda *_a: False
            p.water.draw()
            self.assertEqual([[1472, 1040, 0]] if pond else [], p.notes.trips["water"])
            self.assertEqual([] if pond else [1.25], [one[0] for one in p.water.standing() if not one[4]])  # the heater aside


class Tanks(unittest.TestCase):
    def home(self, *args, **state):
        self.g = House(*args, **state)
        p = self.p = pilot(self.g)
        p.notes.base_tile = lambda: [1473, 1047, 0]
        p.house.home = p.house.to_den = lambda *_a: None
        p.water.water_left = lambda: 0
        p.water.empties = lambda *_a: ["empty gallon jug"]
        p.places.way_facts = lambda *_a: "a short way"
        p.gear.lamp_at_home = p.errands.meant
        p.body.needs = lambda *_a, **_k: None
        p.kitchen.from_fire = p.notes.keep_save = lambda *_a: None
        return p

    def test_one_that_was_seen_is_a_hope(self):
        p = self.home(20)
        self.assertFalse(p.water.water_known())
        p.notes.note_items(p.game.do("look 20"))
        self.assertTrue(p.water.water_known())
        self.assertIn("a water heater nobody has looked into yet", p.water.water_indoors())
        self.assertIn("without going outside", p.water.trip_words("a trip"))

    def test_others_keep_theirs(self):
        p = self.home(20)
        p.notes.note_items(p.game.do("look 20"))
        p.notes.owned = lambda *_a: True
        self.assertFalse(p.water.water_known())

    def test_a_dying_man_is_told(self):
        """Dehydrated, and nothing at home against it: the heater has to be in that very question."""
        p, told = self.home(20), []
        p.notes.note_items(p.game.do("look 20"))
        p.mind.handback = lambda topic, _why, options, *_a, **_k: told.append((topic, options)) or ("go", 1)
        p.body.needs = type(p.body).needs.__get__(p.body)
        p.body.needs()
        self.assertIn("water heater", dict(told)["dying"]["water"])

    def test_he_draws_from_beside_it(self):
        p = self.home(20)
        p.water.fill("@1485,1036")
        self.assertEqual(p.notes.trips["tanks"], {"1485,1036,0": ["water heater", 12.5]})
        self.assertFalse(p.notes.trips.get("water"))  # where he stood is no spring
        self.assertEqual(max(abs(p.game.state()["pos"][i] - HEATER[i]) for i in (0, 1)), 1)

    def test_drawn_to_the_last_drop(self):
        p = self.home(6)
        p.water.fill("@1485,1036")
        self.assertEqual(p.notes.trips["tanks"]["1485,1036,0"][1], 0)
        self.assertFalse(p.water.water_known())

    def test_an_empty_one_is_no_hope_any_more(self):
        for litres, what in ((0, "water"), (20, "gasoline")):
            with self.subTest(what):
                p = self.home(litres, what=what)
                with self.assertRaisesRegex(Stop, "no water in the tank"):
                    p.water.fill("@1485,1036")
                self.assertFalse(p.water.water_known())
                self.assertFalse([line for line in self.g.asked if line == "pick Dispense"])

    def test_the_trip_goes_there_first_and_stays_in(self):
        p = self.home(20)
        p.notes.note_items(p.game.do("look 20"))
        p.notes.trips["water"] = [[1541, 1066, 0]]  # the pond, with a crowd around it
        p.mind.judge = lambda topic, *_a, **_k: self.fail(f"asked about {topic}: nothing to weigh up")
        p.water.provide(True)
        self.assertEqual(self.g.bottles, 0)
        self.assertFalse([line for line in self.g.asked if re.match(r"goto @15|travel", line)])

    def test_an_empty_one_leads_on_to_the_next_place(self):
        p, asked = self.home(0), []
        p.notes.note_items(p.game.do("look 20"))
        p.notes.trips["water"] = [[1541, 1066, 0]]
        p.mind.judge = lambda topic, _facts, _ask, options, *_a, **_k: asked.append(options) or "wait"
        p.water.provide(True)
        self.assertEqual(len(asked), 1)
        self.assertIn("water_1", asked[0])
        self.assertNotIn("heater", str(asked))


if __name__ == "__main__":
    unittest.main()
