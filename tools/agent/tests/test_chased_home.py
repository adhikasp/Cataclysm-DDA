"""Aug 6: on the way to the water he turned back from seven, ran home and shut two doors. Then he sorted his bags for 41 seconds,
laid his hatchet away with the loot, and twice opened the den to count the water: a hunter and a soldier stood there."""
import unittest

from pilot.days import day
from pilot.inventory import Thing
from pilot.loose import UNPACK
from pilot.part import Stop

from .fake import pilot
from .test_shut_in import GROAN, Noisy


class AtHome(unittest.TestCase):
    def setUp(self):
        self.g = Noisy()
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 90, 0]")
        self.g.s["pos"] = [100, 90, 0]
        self.p.house.secure = lambda *_a: None
        self.p.foes.odds = lambda *_a, **_k: 5
        self.p.mind.judge = lambda *_a, **_k: "turn_back"

    def turned_back(self, at, pace=.7):
        self.g.s["pos"] = at
        self.p.foes.pace = lambda _c: pace
        with self.assertRaises(Stop):
            self.p.combat.turn_back_from(self.p.game.state(), [{"name": "zombie hunter", "dist": 15, "dx": 15, "dy": 0, "health": "|||||"}])


class DrivenBack(AtHome):
    def test_who_drove_him_back_counts_as_near_the_house(self):
        for at, pace, counts in ([140, 100, 0], .7, True), ([300, 100, 0], 1.5, True), ([300, 100, 0], .7, False):
            with self.subTest(at=at, pace=pace):
                self.p.notes.trips.pop("stalked", None)
                self.turned_back(at, pace)
                self.g.s["pos"] = [100, 90, 0]
                self.assertEqual(counts, self.p.foes.stalked(self.p.game.state()))
                if counts:
                    self.assertIn("zombie hunter", self.p.body.why_shut_in(self.p.game.state()))

    def test_what_the_trip_allowed_him_ends_with_it(self):
        with self.p.errands.meant():
            self.turned_back([140, 100, 0])
            self.g.s["pos"] = [100, 90, 0]
            self.p.notes.at_base()
            self.assertEqual([100, 90, 0], self.g.s["pos"])

    def test_no_second_walk_into_the_same_ones(self):
        walks = []

        def driven_back(line):
            walks.append(line)
            self.p.combat.sheltered = self.p.sky.hours(self.p.game.state())
            return False
        self.p.work.activity = driven_back
        self.assertFalse(self.p.work.undisturbed("goto @100,100"))
        self.assertEqual(1, len(walks))


class TheBags(AtHome):
    def drops(self):
        return [line for line in self.g.asked if line.startswith("drop all but")]

    def test_they_wait_until_it_is_quiet(self):
        p = self.p
        p.house.to_den = lambda: self.g.asked.append("(den)")
        p.foes.about(p.sky.hours(p.game.state()), ["zombie hunter"])
        p.gear.stash()
        self.assertEqual([], self.drops())
        self.assertIn("(den)", self.g.asked)
        self.assertEqual([UNPACK], [e["kind"] for e in p.loose.open])
        laden, = (state for state in p.machine.made(day()) if state.name == "Laden")
        p.machine.run([laden], p.machine.now().hours + .3)
        self.assertEqual([], self.drops())
        p.notes.trips["stalked"] = -99
        p.machine.run([laden], p.machine.now().hours + .6)
        self.assertEqual(1, len(self.drops()))
        self.assertEqual([], p.loose.open)

    def test_what_he_unpacks_is_counted(self):
        """Aug 8: counted a moment before he laid down what he had brought, and "only 0 portions of food left" the day began."""
        self.p.notes.trips["counted"] = self.p.sky.hours(self.p.game.state())
        self.p.gear.stash()
        self.assertEqual(1, len(self.drops()))
        self.assertNotIn("counted", self.p.notes.trips)

    def test_his_hatchet_is_no_loot_while_he_holds_the_rifle(self):
        self.p.gear.for_blows = lambda near=False: "hatchet"
        things = [Thing("carried", "hatchet", 1, .8, .5), Thing("carried", "toaster", 1, 1, 1)]
        for held, stays in ("M4 carbine (20/30)", True), ("crowbar", False):
            with self.subTest(held=held):
                self.g.s["wielding"] = held
                kept, loot = self.p.inventory.sort_out(things)
                self.assertEqual(stays, "1 hatchet" in kept)
                self.assertIn("toaster", [t.name for t in loot])


class Weapons(AtHome):
    def test_binoculars_are_none(self):
        usual = self.p.game.ask
        row = "{} (carried): x Vs. Agile {}, Vs. Armored 5.0, uses 3.0% of stamina"
        self.p.game.ask = lambda line: {"ok": True, "weapons": [row.format("binoculars", 9.0), row.format("hatchet", 6.0)]} if line == "gear" else usual(line)
        self.assertEqual("hatchet", self.p.gear.for_blows())


class Unread(AtHome):
    def test_a_groan_is_found_behind_many_other_lines(self):
        told = [f"9:55:00 AM {GROAN}"] + ["9:56:00 AM You see here 3 planks."] * 50
        usual = self.p.game.ask
        self.p.game.ask = lambda line: {"ok": True, "messages": told[-int(line.split()[1]):]} if line.startswith("messages") else usual(line)
        self.assertTrue(self.p.foes.heard(self.p.game.state()))


if __name__ == "__main__":
    unittest.main()
