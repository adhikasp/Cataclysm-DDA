"""Aug 5: groans behind the wall, and he left his shut room for supper, with two rounds in the spare magazine."""
import unittest

from pilot.moves import hit

from .fake import ZOMBIE, Game, pilot
from .test_corpses import House

GROAN = "From the west you hear groaning."


class Noisy(Game):
    """Ten in the morning, and the game's own list of what was heard."""
    said = ()

    def __call__(self, line):
        r = super().__call__(line)
        return {**r, "messages": list(self.said)} if line.startswith("messages") else r


class Heard(unittest.TestCase):
    def setUp(self):
        self.g = Noisy(hunger="Very Hungry", weight_feeling="Underweight")
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 90, 0]")
        self.g.s["pos"] = [100, 90, 0]
        self.p.body.treat = self.p.people.nurse = lambda *_a: None
        self.p.house.secure = lambda *_a: None

    def stalked(self, *said):
        self.g.said = said
        return self.p.foes.stalked(self.p.game.state())

    def test_groans_and_blows_of_the_last_minutes_count(self):
        self.assertTrue(self.stalked(f"9:55:00 AM {GROAN}"))
        self.assertTrue(self.stalked("9:55:00 AM You hear whump! x 2"))
        self.assertFalse(self.stalked(f"9:45:00 AM {GROAN}"))
        self.assertFalse(self.stalked(f"9:55:00 PM {GROAN}"))
        self.assertFalse(self.stalked("9:55:00 AM From your position you hear whump."))
        self.assertFalse(self.stalked("9:55:00 AM From the north you hear birds."))

    def test_over_midnight(self):
        self.g.minutes = 24 * 60 + 2
        self.assertTrue(self.stalked(f"11:58:00 PM {GROAN}"))

    def test_he_stays_behind_the_door_for_his_supper(self):
        asked = []
        self.p.mind.judge = lambda key, about, *_more: asked.append((key, about)) or "wait"
        self.p.kitchen.consume = lambda drink: None
        self.g.said = [f"9:55:00 AM {GROAN}"]
        self.p.body.meet_needs()
        self.assertEqual([100, 90, 0], self.g.s["pos"])
        self.assertNotIn("hungry", dict(asked))  # no question: Very Hungry does him no harm yet, what groans there does
        self.g.said = []
        self.p.body.meet_needs()
        self.assertEqual([100, 100, 0], self.g.s["pos"])


    def test_only_what_does_harm_by_itself_is_asked_and_told_as_it_is(self):
        asked = []
        self.p.mind.judge = lambda key, about, *_more: asked.append((key, about)) or "eat"
        self.p.house.breach = lambda: [90, 100]
        self.p.kitchen.consume = lambda drink: None
        self.g.said = [f"9:55:00 AM {GROAN}"]
        for thirst, hunger, goes in ("Very Thirsty", "", False), ("", "Very Hungry", False), ("Parched", "", True), ("", "Famished", True):
            with self.subTest(thirst=thirst, hunger=hunger):
                asked.clear()
                self.g.s.update(thirst=thirst, hunger=hunger, pos=[100, 90, 0])
                self.p.body.meet_needs()
                self.assertEqual(goes, self.g.s["pos"] != [100, 90, 0])
                self.assertEqual(goes, "hungry" in dict(asked))
                if goes:
                    self.assertIn("has a hole", dict(asked)["hungry"])
                    self.assertNotIn("same locked house", dict(asked)["hungry"])


    def walks(self):
        return [line for line in self.g.asked if line.startswith(("goto", "travel"))]

    def test_no_errand_leads_out_of_the_shut_room(self):
        """7:07 PM: the supper waited, and the same round then walked to the store for pills, where six of them stood."""
        for said, goes in (((f"9:55:00 AM {GROAN}",), False), ((), True)):
            with self.subTest(said=said):
                self.g.said = said
                for line in ("goto @100,100", "goto @103,90 indoors", "goto @100,94 2", "travel 2 0"):
                    self.g.s["pos"], self.g.asked[:] = [100, 90, 0], []
                    self.assertEqual(goes, self.p.game.ask(line)["ok"])
                    self.assertEqual(goes, bool(self.walks()), line)
        self.g.said = [f"9:55:00 AM {GROAN}"]
        for line in ("goto @100,91", "goto @101,92 1"):  # his own door is shut from here
            self.g.s["pos"] = [100, 90, 0]
            self.assertTrue(self.p.game.ask(line)["ok"], line)

    def test_for_pills_he_stays_in(self):
        self.g.said = [f"9:55:00 AM {GROAN}"]
        self.g.s.update(hunger="", pain="Severe pain")
        self.p.sky.dose_due = lambda s: True
        self.p.body.meet_needs()
        self.assertEqual([100, 90, 0], self.g.s["pos"])
        self.assertEqual([], self.walks())

    def test_a_fight_a_fire_and_leave_given_open_the_door(self):
        self.g.said = [f"9:55:00 AM {GROAN}"]
        go = lambda: self.g.s.update(pos=[100, 90, 0]) or self.p.game.ask("goto @100,100")["ok"]
        with self.p.machine.danger():
            self.assertTrue(go())
        self.assertFalse(go())
        self.g.s["creatures"] = [{**ZOMBIE, "dist": 2, "dx": 2}]
        self.assertTrue(go())
        self.g.s["creatures"] = []
        self.p.refuge.errand = self.p.sky.hours(self.p.game.state())
        self.assertTrue(go())
        self.p.refuge.errand = -99
        self.p.notes.trips["let_out"] = self.p.sky.hours(self.p.game.state())
        self.assertTrue(go())


class Peace(unittest.TestCase):
    def test_the_spare_magazine_is_filled_when_nobody_is_near(self):
        for near, times in (((), 1), (({**ZOMBIE, "dist": 12, "dx": 12},), 0)):
            with self.subTest(near=near):
                p, filled = pilot(Game(creatures=list(near))), []
                p.guns.fill = lambda: filled.append(1)
                p.body.treat = p.people.nurse = lambda *_a: None
                p.combat.fight = lambda *_a, **_k: True
                p.body.meet_needs()
                self.assertEqual(times, len(filled))

    def test_told_to_eat_he_eats_what_is_bitter(self):
        g = Game(hunger="Peckish", morale=-40, weight_feeling="Underweight")
        p, took = pilot(g), []
        p.notes.at_base = lambda: True
        p.body.ate_little = lambda s: False
        p.kitchen.pantry = lambda: ([("7 handfuls of acorns", 85, -5, -20, False)], 0, {"category": "INVENTORY"})
        p.game.choose = lambda name, r, take=False: took.append(name) or False
        p.kitchen.eat_up()
        self.assertEqual([], took)
        p.kitchen.eat_up(told=True)
        self.assertEqual(1, len(took))
        self.assertFalse(p.kitchen.told)


class Busy(unittest.TestCase):
    def test_the_corpse_waits_while_a_soldier_comes(self):
        g = House(creatures=[{**ZOMBIE, "name": "feral soldier", "dist": 5, "dx": 5}])
        pilot(g).combat.pulp(12)
        self.assertNotIn("act smash", g.asked)
        g = House()
        pilot(g).combat.pulp(12)
        self.assertIn("act smash", g.asked)


class Blow(unittest.TestCase):
    def text(self, moves, **foe):
        p = pilot(Game())
        p.game.ask = lambda line: {"info": f"Base moves per attack: 88\nAdjusted moves per attack: {moves}\n"} if line.startswith("info") else {}
        foe = {**ZOMBIE, "dist": 1, "dx": 1, **foe}
        f = type("F", (), {"body": p.body, "combat": p.combat, "foes": p.foes})
        t = type("T", (), {"s": {"wielding": "|. meat cleaver", "speed": 66}, "near": [foe], "in_hand": False, "empty": False})
        return next(iter(hit(f, t)))[1]

    def test_it_says_how_long_and_that_it_is_for_nothing(self):
        self.assertIn("one blow takes 6 seconds", self.text(373, harm=.2))
        self.assertIn("no harm", self.text(373, harm=.2))
        self.assertNotIn("blow takes", self.text(88, harm=12))
        self.assertNotIn("no harm", self.text(88, harm=12))
