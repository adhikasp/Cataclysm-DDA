"""Aug 5: something beat at the den from seven in the morning on, nobody minded it, and at dusk a crowd stood there. And he went
on outside with the last four rounds in the gun when five more came."""
import unittest

from pilot.part import Interrupted
from pilot.refuge import Hammered

from .fake import ZOMBIE, pilot
from .test_corpses import House
from .test_shut_in import Noisy

ROOM = ["." * 41] * 21 + ["." * 20 + "+" + "." * 20] + ["." * 41] * 19  # a door just south of him


class Den(Noisy):
    """He sits in the den, its door shut; the rifle has @p rounds in it, and a full magazine beside it if @p more."""
    rounds, more = 20, 30

    def __call__(self, line):
        r = super().__call__(line)
        if line.startswith("inv"):
            return {**r, "inventory": [f"wielding M4 carbine [{self.rounds}/30 rounds]: STANAG 30-round magazine",
                                       f"vest > 2 items: STANAG 30-round magazine ({self.more} x 5.56x45mm NATO M855)" if self.more else "vest > 1 item: whistle"]}
        if line == "act DOWN":
            self.s["map"] = [row.replace("+", "'") for row in ROOM]
        return r


class Hammering(unittest.TestCase):
    def setUp(self):
        self.g = Den(wielding="M4 carbine (20/30)", map=ROOM)
        self.g.s["pos"] = [100, 101, 0]
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[100, 100, 0]")
        self.p.notes.base_file.write_text("[100, 105, 0]")
        self.p.guns.feeds = lambda gun: ["5.56x45mm NATO M855", "STANAG 30-round magazine"]
        self.p.guns.arm = self.p.guns.fill = lambda: None
        self.p.house.to_den = lambda: self.g.asked.append("(den)")
        self.p.house.shut = lambda *_door: self.g.asked.append("(shut)") or ""
        self.p.combat.fight = lambda *_a, **_k: True
        self.state, = self.p.machine.made([Hammered()])
        self.asked = []
        self.p.mind.judge = lambda kind, text, *_more, **_how: self.asked.append((kind, text)) or "answer"

    def round(self):
        now = self.p.machine.now()
        if why := self.state.wanted(now):
            self.state.act(now)
        return why

    def test_what_beats_at_the_room_is_told_from_what_beats_elsewhere(self):
        self.g.said = ["9:50:00 AM You hear whump! x 4", "9:55:00 AM From the north you hear crash! x 2", "9:10:00 AM You hear whack! x 9",
                       "9:56:00 AM From your position you hear smash! x 5", "9:57:00 AM From the west you hear groaning."]
        self.assertEqual((4, 2), self.p.foes.hammered(self.p.game.state()))

    def test_asked_by_day_and_once_an_hour(self):
        self.p.combat.answer_door = lambda: None
        self.assertFalse(self.round())
        self.g.said = ["9:55:00 AM You hear whump! x 2"]
        self.assertFalse(self.round())
        self.g.said = ["9:55:00 AM You hear whump! x 4"]
        self.assertTrue(self.round())
        self.assertIn("4 at the door or walls of this room", self.asked[0][1])
        self.assertIn("20 in the M4 carbine, and a magazine with 30", self.asked[0][1])
        self.assertFalse(self.round())
        self.g.minutes, self.g.said = 11 * 60 + 5, ["11:01:00 AM From the east you hear crash! x 12"]
        self.assertTrue(self.round())
        self.g.minutes, self.g.said = 21 * 60, ["8:55:00 PM You hear whump! x 9"]
        self.assertFalse(self.round())

    def test_not_while_he_is_hurt_nor_with_one_in_sight(self):
        self.g.said = ["9:55:00 AM You hear whump! x 9"]
        self.g.s["pain"] = "Intense pain"
        self.assertFalse(self.round())
        self.g.s["pain"] = ""
        now = self.p.machine.now()
        self.assertTrue(self.state.wanted(now))
        self.assertFalse(self.state.wanted(now._replace(s={**now.s, "creatures": [ZOMBIE]})))

    def test_with_the_last_rounds_in_the_gun_the_door_stays_shut(self):
        self.g.said, self.g.rounds, self.g.more = ["9:55:00 AM You hear whump! x 9"], 7, 0
        self.assertTrue(self.round())
        self.assertEqual([], self.asked)
        self.p.combat.answer_door()
        self.assertNotIn("act DOWN", self.g.asked)

    def test_a_fuller_magazine_is_more_than_the_last_rounds(self):
        self.g.rounds, self.g.more = 2, 30
        self.assertFalse(self.p.guns.spent())
        self.g.more = 0
        self.assertTrue(self.p.guns.spent())

    def test_opens_waits_and_shuts_again(self):
        self.p.combat.answer_door()
        self.assertEqual(1, self.g.asked.count("act DOWN"))
        self.assertEqual(["(shut)", "(den)"], [a for a in self.g.asked if a.startswith("(")])
        self.assertEqual(-99, self.p.notes.trips["let_out"])

    def test_the_last_magazine_ends_it(self):
        """Two came, and two more would have."""
        fights = []

        def fight(_within):
            fights.append(self.g.rounds)
            self.g.rounds -= 12
            self.g.more = 0
        self.p.combat.fight = fight
        self.g.s["creatures"] = []
        self.g.events = [("act DOWN", lambda g: g.s.update(creatures=[{**ZOMBIE, "dist": 6, "dy": 6, "dx": 0}]))]
        self.p.house.shut = lambda *_door: self.g.s.update(creatures=[]) or self.g.asked.append("(shut)") or ""
        self.p.combat.answer_door()
        self.assertEqual([20], fights)
        self.assertIn("(shut)", self.g.asked)

    def test_the_door_is_shut_though_they_keep_coming(self):
        """One stands in the doorway at first: it is fought out of there before the next try."""
        said, fights, tries = [], [], []
        self.p.game.say = said.append

        def fight(within):
            fights.append(within)
            if within == 12:
                raise Interrupted("they keep coming")
        self.p.combat.fight = fight
        self.g.events = [("act DOWN", lambda g: g.s.update(creatures=[{**ZOMBIE, "dist": 1, "dy": 1, "dx": 0}]))]
        self.p.house.shut = lambda *door: tries.append(door) or ("still open" if len(tries) < 3 else "")
        self.p.combat.answer_door()
        self.assertEqual([(100, 102, "open")] * 3, tries)
        self.assertEqual([12, 2, 2], fights)
        self.assertFalse([t for t in said if "not shut" in t])


class Smashed(unittest.TestCase):
    def test_bodies_that_are_still_whole_are_not_told_as_done(self):
        g = House()
        p, told = pilot(g), []
        p.game.say = told.append
        g.events = [("act smash", lambda game: None)]
        p.combat.pulp(12)
        self.assertIn("pulped the corpses on 1 tiles", told)
        g.whole, g.s["pos"] = True, [100, 100, 0]
        p.work.activity = lambda *_a: setattr(g, "whole", True)  # cut short each time
        p.combat.pulp(12)
        self.assertIn("pulped the corpses on 0 tiles, on 1 they are still whole", told)
