"""Aug 12: something pounded behind the next house from noon to five, and all that time it passed for blows at his own walls: he did
not cook, fetched no water and left the windows open, and nobody ever asked who it was."""
from pilot.noise import Pounding

from .fake import ZOMBIE
from .test_hammered import Behind

EAST = "From the southeast you hear whump! x 4"


class Steady(Behind):
    def setUp(self):
        super().setUp()
        self.p.combat.answer_door = lambda: None
        self.hammered, (self.state,) = self.state, self.p.machine.made([Pounding()])
        self.answer, self.seen, self.looks = "look", [], 0
        self.p.mind.judge = lambda kind, text, _ask, _options, rule, **_how: self.asked.append((kind, text, rule)) or self.answer

        def look_out(_noise):
            self.looks += 1
            return self.seen
        self.p.noise.look_out = look_out

    def hear(self, *minutes, text=EAST):
        """It is read at each of these minutes of the day, as the pilot does whenever he minds the noise."""
        for self.g.minutes in minutes:
            self.g.said = [f"{(self.g.minutes // 60 - 1) % 12 + 1}:{self.g.minutes % 60:02d}:00 {'AM' if self.g.minutes < 720 else 'PM'} {text}"]
            self.p.foes.heard(self.p.game.state())

    def bothers(self):
        return self.p.foes.heard(self.p.game.state())


class Lasting(Steady):
    def test_asked_after_half_an_hour_and_not_before(self):
        self.hear(600, 610)
        self.assertFalse(self.round())
        self.hear(620, 631)
        self.assertIn("southeast goes on for 0.5 hours", self.round())
        self.assertEqual(("pounding", "look"), self.asked[0][::2])

    def test_no_door_is_opened_to_it_first(self):
        self.hear(600, 610, 620, 631)
        self.g.said = [self.g.said[0].replace("x 4", "x 40")]
        self.assertIsNone(self.hammered.wanted(self.p.machine.now()))
        self.g.said += [self.g.said[0].replace(EAST, "You hear whump! x 9")]
        self.assertTrue(self.hammered.wanted(self.p.machine.now()))
        self.assertIsNone(self.state.wanted(self.p.machine.now()))

    def test_a_pause_makes_it_another_one(self):
        self.hear(600, 620, 655)
        self.assertFalse(self.round())

    def test_from_the_room_next_door_it_is_the_same(self):
        self.hear(600, 615)
        self.hear(631, text=EAST.replace("southeast", "east"))
        self.assertTrue(self.round())

    def test_not_at_night_nor_hurt_nor_with_one_in_sight(self):
        self.hear(600, 620, 640)
        now = self.p.machine.now()
        self.assertTrue(self.state.wanted(now))
        self.assertFalse(self.state.wanted(now._replace(dark=True)))
        self.assertFalse(self.state.wanted(now._replace(s={**now.s, "creatures": [ZOMBIE]})))
        self.assertFalse(self.state.wanted(now._replace(s={**now.s, "pain": "Intense pain"})))

    def test_with_a_hunter_about_the_rule_is_to_stay(self):
        self.hear(600, 620, 640)
        self.p.notes.trips["stalked"] = self.p.sky.hours(self.p.game.state()) - 1
        self.round()
        self.assertEqual("stay", self.asked[0][2])


class Looked(Steady):
    def look(self):
        self.hear(600, 620, 640)
        self.assertTrue(self.bothers())
        self.assertTrue(self.round())

    def test_what_is_not_at_the_house_is_no_longer_counted(self):
        self.look()
        self.assertFalse(self.bothers())
        self.assertEqual((0, 0), self.p.foes.hammered(self.p.game.state()))
        self.hear(660, 680, 700, 720, 780)
        self.assertTrue(self.bothers())  # an hour of silence: it is another one
        self.assertEqual(1, self.looks)

    def test_blows_here_and_from_the_other_side_still_count(self):
        self.look()
        for other in "You hear whump! x 2", "From the west you hear whump! x 2", "From the southeast you hear crash! x 2":
            self.hear(645, text=other)
            self.assertTrue(self.bothers(), other)

    def test_with_someone_there_or_nothing_seen_it_goes_on_counting(self):
        for self.seen in [ZOMBIE], None:
            self.p.notes.trips.pop("noises", None)
            self.state.tried = -99
            self.look()
            self.assertTrue(self.bothers())

    def test_who_stays_in_is_asked_again_two_hours_later(self):
        self.answer = "stay"
        self.look()
        self.assertEqual((0, True), (self.looks, self.bothers()))
        self.hear(660, 680, 700, 720)
        self.assertFalse(self.round())
        self.hear(740, 761)
        self.assertTrue(self.round())


class TheLook(Behind):
    """One window east, one south, one west; a door in the east wall."""
    def setUp(self):
        super().setUp()
        self.noise, self.walked, house = self.p.noise, [], self.p.house
        house.panes = lambda _s: {(104, 105): (4, 103, 105), (100, 109): (5, 100, 108), (96, 105): (4, 97, 105)}
        house.spread = lambda *_a: {(103 - self.g.s["pos"][0], 102 - self.g.s["pos"][1]): 3}
        house.breaches = lambda: []
        self.p.notes.trips["doors"] = [[104, 102]]
        self.p.walking.steps_to = lambda _s, pos, _n: self.walked.append(tuple(pos[:2])) or True
        self.noise.through = lambda stand, door: self.walked.append(("door", door)) or []
        self.said, self.p.game.say = [], lambda text: self.said.append(text)

    def test_only_what_looks_that_way_and_back_behind_the_door(self):
        self.assertEqual([], self.noise.look_out({"what": "whump", "way": [1, 1]}))
        self.assertIn((103, 105), self.walked)
        self.assertIn((100, 108), self.walked)
        self.assertIn(("door", (104, 102)), self.walked)
        self.assertNotIn((97, 105), self.walked)
        self.assertEqual("(den)", self.g.asked[-1])
        self.assertIn("southeast", self.said[-1])

    def test_whoever_is_seen_ends_it(self):
        self.noise.in_view = lambda: [ZOMBIE]
        self.assertEqual([ZOMBIE], self.noise.look_out({"what": "whump", "way": [1, 1]}))
        self.assertNotIn(("door", (104, 102)), self.walked)
        self.assertEqual("(den)", self.g.asked[-1])

    def test_nowhere_to_look_from_is_no_look(self):
        self.p.walking.steps_to = lambda *_a: False
        self.assertIsNone(self.noise.look_out({"what": "whump", "way": [1, 1]}))
