"""Aug 5: groans behind the wall, and he left his shut room for supper, with two rounds in the spare magazine."""
import unittest

from pilot.days import day
from pilot.moves import hit
from pilot.part import Interrupted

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


    def test_very_thirsty_he_may_go_to_the_store_of_a_whole_and_quiet_house(self):
        """Aug 10: something had been near an hour before; he sat there very thirsty, with canned fruit eight steps off."""
        asked = []
        self.p.mind.judge = lambda key, about, *_more: asked.append(key) or "wait"
        for said, hole, asks in (((), None, True), ((f"9:55:00 AM {GROAN}",), None, False), ((), [90, 100], False)):
            with self.subTest(said=said, hole=hole):
                asked.clear()
                self.g.said, self.p.house.breach = said, lambda hole=hole: hole
                self.p.body.stays_in(self.p.game.state(), "Very thirsty")
                self.assertEqual(asks, "hungry" in asked)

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


class OpenHouse(unittest.TestCase):
    """Aug 14: parched, in unmanageable pain and with a hole in the wall he walked to a store without water every five minutes."""
    def setUp(self):
        self.g = Noisy(thirst="Parched", pain="Unmanageable pain")
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 90, 0]")
        self.g.s["pos"] = [100, 90, 0]
        self.g.minutes = 27 * 60  # three at night
        self.p.notes.trips.update(breach=[90, 90], stock=0, portions=1)

    def why(self):
        return self.p.refuge.behind_door(self.p.game.state())

    def test_stays_behind_his_door_until_it_is_light(self):
        self.assertIn("stands open in the dark", self.why())
        self.assertFalse(self.p.notes.at_base())
        self.g.minutes = 34 * 60
        self.assertIsNone(self.why())

    def test_daylight_is_no_leave_while_somebody_is_about(self):
        self.g.minutes = 34 * 60
        self.g.s.update(pos=[104, 90, 0], creatures=[{**ZOMBIE, "dx": 20, "dy": 0, "dist": 20}])
        self.p.foes.sighted(self.p.game.state())
        self.g.s.update(pos=[100, 90, 0], creatures=[])  # from in there he sees nobody
        self.assertIn("with enemies about", self.why())
        self.g.minutes += 120
        self.assertIsNone(self.why())

    def test_those_met_out_there_are_not_about_the_house(self):
        self.g.minutes = 34 * 60
        self.p.walking.away = lambda _s: True
        self.g.s["creatures"] = [{**ZOMBIE, "dx": 20, "dy": 0, "dist": 20}]
        self.p.foes.sighted(self.p.game.state())
        self.assertFalse(self.p.foes.company(self.p.game.state()))

    def test_a_walk_to_the_den_broken_off_by_a_sight_is_no_round_of_the_doors(self):
        self.g.s["pos"] = [104, 90, 0]
        walks = []

        def steps(_s, to, *_a):
            walks.append(to)
            if len(walks) > 1:
                self.g.s["pos"] = [100, 90, 0]
            return len(walks) > 1
        self.p.walking.steps_to = steps
        self.p.walking.to_floor = self.p.combat.lay_to_rest = lambda *_a: None
        self.p.house.lock_up = lambda: self.fail("went round the doors")
        shut = []
        self.p.house.secure = shut.append
        self.p.house.go_to_den()
        self.assertEqual([2], shut)

    def test_goes_for_what_does_stand_there(self):
        self.p.notes.trips["stock"] = 1
        self.assertIsNone(self.why())

    def test_goes_in_a_whole_house_and_in_good_health_and_for_cloth(self):
        del self.p.notes.trips["breach"]
        self.assertIsNone(self.why())
        self.p.notes.trips["breach"] = [90, 90]
        self.p.body.bleeding = lambda s: True
        self.assertIsNone(self.why())
        self.p.body.bleeding = lambda s: False
        self.g.s["pain"] = ""
        self.assertIsNone(self.why())

    def test_counting_the_water_leads_nowhere(self):
        self.g.s["pos"] = [104, 90, 0]
        self.p.house.home = lambda: self.fail("walked to count it")
        self.assertEqual(0, self.p.water.litres())


class Fled(unittest.TestCase):
    """Aug 7: let out for a meal at 10:16, he fled from a soldier at 10:22, and was led out to them again to count the water."""
    def setUp(self):
        self.g = Noisy()
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 90, 0]")
        self.g.s["pos"] = [100, 90, 0]
        self.now = self.p.sky.hours(self.p.game.state())
        self.p.house.shut = lambda *_a: ""

    def hiding(self):
        return next(s for s in self.p.machine.made(day()) if type(s).__name__ == "Hiding")

    def test_a_flight_into_the_den_ends_the_leave_given_before(self):
        self.p.refuge.errand = self.p.notes.trips["let_out"] = self.now
        self.p.foes.about(self.now, ["zombie soldier"])
        self.assertFalse(self.p.refuge.behind_door(self.p.game.state()))
        self.p.refuge.hidden()
        self.assertTrue(self.p.refuge.behind_door(self.p.game.state()))

    def test_also_from_within_a_piece_of_work_that_had_leave(self):
        with self.p.refuge.leave():
            self.p.refuge.hidden()
        self.assertEqual(-99, self.p.notes.trips["let_out"])

    def test_behind_another_door_the_leave_stays(self):
        self.g.s["pos"] = [100, 100, 0]
        self.p.refuge.errand = self.now
        self.p.refuge.hidden()
        self.assertEqual(self.now, self.p.refuge.errand)

    def test_he_goes_to_the_den_before_anything_else(self):
        self.g.s["pos"] = [100, 100, 0]
        state, went = self.hiding(), []
        self.p.house.to_den = lambda: went.append(1)
        self.assertIsNone(state.wanted(self.p.machine.now()))
        self.p.foes.about(self.now, ["zombie soldier"])
        now = self.p.machine.now()
        self.assertIn("zombie soldier", state.wanted(now))
        state.act(now)
        self.assertEqual([1], went)
        self.assertIsNone(state.wanted(now))  # not again at once

    def test_not_into_a_den_without_a_door_nor_against_his_leave(self):
        self.g.s["pos"] = [100, 100, 0]
        self.p.foes.about(self.now, ["zombie soldier"])
        state, now = self.hiding(), self.p.machine.now()
        self.p.house.gaps = {(100, 91)}
        self.assertIsNone(state.wanted(now))
        self.p.house.gaps = set()
        self.p.refuge.errand = self.now
        self.assertIsNone(state.wanted(now))

    def test_no_walk_to_count_the_water_with_them_about(self):
        self.g.s["pos"] = [100, 95, 0]
        self.p.water.stock = 7
        self.p.foes.about(self.now, ["zombie soldier"])
        self.assertEqual(7, self.p.water.litres())
        self.assertEqual([100, 95, 0], self.g.s["pos"])

    def test_a_walk_ends_with_a_flight_behind_a_door(self):
        self.p.foes.hostiles = lambda _s, near=60: [{"name": "zombie soldier", "dist": 14, "dx": 14, "dy": 0}] if near == 15 else []
        self.p.combat.delayed = lambda *_a: None
        self.p.combat.fight = lambda: "over"
        self.p.house.shut_off = lambda *_a: True
        with self.assertRaises(Interrupted):
            self.p.walking.tile_by_tile([100, 97, 0], 0)
        self.assertEqual([100, 90, 0], self.g.s["pos"])
