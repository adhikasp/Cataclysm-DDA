"""Aug 12-13: besieged and very thirsty, he slept through the dark he had waited for; then he made five litres clean, went behind
the door without them, and sat there very thirsty for eight hours."""
import unittest

from pilot.days import Listening, Parched, Tired

from .fake import pilot
from .test_provisions import House

FULL = "plastic bottle > 500 mL clean water"


class DrySiege(unittest.TestCase):
    def start(self, lots, **state):
        self.g = House(lots, **state)
        self.p = p = pilot(self.g)
        p.notes.den_file.write_text("[100, 90, 0]")
        p.notes.trips["stock"] = 1.5
        p.foes.stalked = p.foes.heard = lambda *_a: True
        return p

    def test_the_water_goes_in_with_him(self):
        for pos, stands in (([100, 100, 0], 0), ([103, 100, 0], 0), ([100, 90, 0], 3)):
            with self.subTest(pos):
                p = self.start({(100, 100): {FULL: [3, 0]}}, pos=pos)
                p.refuge.take_water_along(p.game.state())
                self.assertEqual(stands, self.g.lots[(100, 100)].get(FULL, [0])[0])

    def test_not_with_one_of_them_in_the_room(self):
        p = self.start({(100, 100): {FULL: [3, 0]}}, pos=[100, 100, 0])
        p.guard.off = 1  # this is about the water, not the fight
        self.g.enemy(dist=4, dx=4, dy=0)
        p.refuge.take_water_along(p.game.state())
        self.assertEqual({}, self.g.pack)

    def test_great_thirst_is_borne_for_a_while_and_then_thought_over(self):
        for stock, asks in ((1.2, True), (0, False)):
            with self.subTest(stock):
                p, asked = self.start({}, pos=[100, 90, 0], thirst="Very thirsty"), []
                p.notes.trips["stock"] = stock
                p.house.breach = lambda *_a: [1, 1]
                p.mind.judge = lambda key, *_a, **_k: asked.append(key) or "eat"
                self.assertTrue(p.body.stays_in(p.game.state(), "Very thirsty"))
                self.assertEqual([], asked)
                self.g.minutes += 120
                self.assertEqual(not asks, p.body.stays_in(p.game.state(), "Very thirsty"))
                self.assertEqual(["hungry"] * asks, asked)

    def test_what_beats_at_that_very_door_is_another_question(self):
        p, asked = self.start({}, pos=[100, 90, 0], thirst="Dehydrated"), []
        p.mind.judge = lambda key, *_a, **_k: asked.append(key) or "eat"
        p.refuge.beaten = lambda *_a: True
        self.assertTrue(p.body.stays_in(p.game.state(), "Dehydrated"))
        self.assertEqual([], asked)

    def test_settled_until_light_he_is_not_sent_to_the_store_for_water_it_has_not(self):
        for hours, why, asks in ((3, "Dehydrated", False), (3, "Dehydrated, Famished", True), (3, "Parched", False), (-1, "Dehydrated", False)):
            with self.subTest(hours=hours, why=why):
                p, told = self.start({}, pos=[100, 90, 0], thirst="Dehydrated"), []
                p.notes.trips |= {"stock": 0, "water_light": p.sky.hours(p.game.state()) + hours}
                p.mind.judge = lambda _key, text, *_a, **_k: told.append(text) or "wait"
                self.assertTrue(p.body.stays_in(p.game.state(), why))
                self.assertEqual(asks, bool(told))

    def test_parched_with_a_dry_store_the_way_to_the_water_is_the_question(self):
        for stock, dry in ((0, True), (1, False)):
            with self.subTest(stock):
                p = self.start({}, pos=[100, 90, 0], thirst="Parched")
                p.notes.trips["stock"] = stock
                p.foes.stalked, p.water.from_den = lambda *_a: True, lambda *_a: False
                p.mind.judge = lambda *_a, **_k: "wait"
                p.refuge.kept_in = lambda *_a: "badly hurt"
                p.body.meet_needs()
                self.assertEqual(dry, "Parched" in p.body.lacking)

    def listening(self, answer="listen", heard=True, pos=(100, 90, 0), **state):
        """The state that minds who is about before he opens the den for water, and what came of it."""
        p = self.start({}, pos=list(pos), **{"thirst": "Dehydrated"} | state)
        p.foes.heard, p.water.water_left = lambda *_a: heard, lambda: 0
        p.house.in_den = lambda s: s["pos"] == [100, 90, 0]
        self.asked, self.sat = [], []
        p.mind.judge = lambda key, text, *_a, **_k: self.asked.append((key, text)) or answer
        p.days.sit_in = lambda minutes, **_k: self.sat.append(minutes)
        return p, *p.machine.made([Listening(), Parched()])

    def test_he_listens_before_he_opens_the_den_for_water(self):
        p, listens, goes = self.listening()
        now = p.machine.now()
        self.assertTrue(listens.wanted(now))
        listens.act(now)
        self.assertEqual(("hush", [60]), (self.asked[0][0], self.sat))
        self.assertIsNone(listens.wanted(now))
        self.assertIsNone(goes.wanted(now))  # settled for that hour
        self.g.minutes += 61
        now = p.machine.now()
        self.assertTrue(listens.wanted(now))
        listens.act(now)
        self.assertIn("kept still for 1 hours", self.asked[1][1])

    def test_to_go_all_the_same_is_not_asked_twice(self):
        p, listens, goes = self.listening("go")
        now = p.machine.now()
        listens.act(now)
        self.assertEqual([], self.sat)
        self.assertIsNone(listens.wanted(now))
        self.assertTrue(goes.wanted(now))

    def test_nothing_to_listen_for(self):
        for case in ({"heard": False}, {"pos": (103, 100, 0)}, {"thirst": "Parched"}):
            with self.subTest(case):
                p, listens, goes = self.listening(**case)
                self.assertIsNone(listens.wanted(p.machine.now()))
                self.assertTrue(goes.wanted(p.machine.now()))

    def test_water_before_sleep_once_it_is_dark(self):
        for dark, left, goes in ((True, 0, True), (False, 0, False), (True, 2, False)):
            with self.subTest(dark=dark, left=left):
                p, done = self.start({}, thirst="Very thirsty", tiredness="Tired"), []
                p.sky.dark = lambda *_a, dark=dark: dark
                p.water.water_left = lambda left=left: left
                p.water.water_known = lambda: True
                p.notes.trips["water_waits"] = p.sky.hours(p.game.state())
                p.water.provide = lambda done=done: done.append("water")
                p.water.empties = lambda *_a: ["plastic bottle"]
                p.body.sleep = lambda done=done: done.append("sleep")
                state = p.machine.made([Tired()])[0]
                state.act(p.machine.now())
                self.assertEqual(["water"] * goes + ["sleep"], done)


if __name__ == "__main__":
    unittest.main()
