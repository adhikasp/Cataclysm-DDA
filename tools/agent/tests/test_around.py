"""Aug 3, death No. 9: each "go home" went straight at the house, on that line stood an axe murderer, and behind him the next."""
import unittest

from pilot.around import legs, stretch
from pilot.part import Interrupted

from .fake import Game, pilot

OPEN = {(x, y): 0 for x in range(-20, 21) for y in range(-20, 21)}


class Stretch(unittest.TestCase):
    def test_straight_when_the_way_is_open(self):
        self.assertEqual(([(0, n) for n in range(1, 11)], 99), stretch(OPEN, [], (0, 80)))

    def test_around_the_one_ahead(self):
        way, near = stretch(OPEN, [(0, 9, 1)], (0, 80))
        self.assertGreater(near, 2.5)
        self.assertGreater(max(abs(x) for x, _y in way), 4)

    def test_between_two_it_takes_the_open_side(self):
        way, _near = stretch(OPEN, [(3, 9, 1), (10, 8, 1)], (0, 80))
        self.assertLess(min(x for x, _y in way), -3)

    def test_through_the_gate_if_there_is_but_one(self):
        walled = {at: c for at, c in OPEN.items() if at[1] != 5 or at[0] == 7}
        way, _near = stretch(walled, [], (0, 80))
        self.assertIn((7, 5), way)

    def test_legs_end_where_the_way_ends(self):
        self.assertEqual([(0, 5), (0, 7)], legs([(0, n) for n in range(1, 8)]))


class Home(unittest.TestCase):
    def setUp(self):
        self.g = Game(pos=[200, 200, 0])
        self.p = pilot(self.g)
        self.walks = lambda: [tuple(int(v) for v in a[6:].split()[0].split(",")) for a in self.g.asked if a.startswith("goto @")]

    def home(self):
        self.g.asked.clear()
        self.p.walking.steps_home(self.g.reply(), [200, 300, 0])
        return self.walks()

    def test_he_does_not_walk_up_to_the_axe_murderer(self):
        self.g.enemy(dist=9, dx=0, dy=9, name="axe murderer")
        walks = self.home()
        self.assertNotIn((200, 300), walks)
        self.assertTrue(walks)
        for x, y in walks:
            self.assertGreater(max(abs(x - 200), abs(y - 209)), 4)

    def test_nor_when_the_dark_hides_him_again(self):
        self.g.enemy(dist=9, dx=0, dy=9, name="axe murderer")
        self.p.walking.about(self.g.reply(), self.p.foes.hostiles(self.g.reply()))
        self.g.quiet()
        self.assertNotIn((200, 300), self.home())
        self.g.minutes += 30
        self.g.s["pos"] = [200, 200, 0]
        self.assertEqual((200, 300), self.home()[0])

    def test_the_road_is_left_for_one_seen_far_ahead(self):
        """He followed the road up to the fat zombie that he had seen 18 m ahead."""
        self.g.enemy(dist=18, dx=0, dy=18, name="fat zombie")
        self.p.combat.fight = lambda *_a: self.fail("he walked up to it")
        self.g.asked.clear()
        self.p.walking.steps_home = lambda *_a: self.g.asked.append("around") or self.g.s.update(pos=[200, 300, 0]) or True
        self.p.walking.walk_to([200, 300, 0])
        self.assertIn("around", self.g.asked)
        self.assertFalse([a for a in self.g.asked if a.startswith("travel")])

    def test_one_that_moved_is_not_counted_twice(self):
        self.g.enemy(dist=9, dx=0, dy=9, name="axe murderer")
        foes = self.p.foes.hostiles(self.g.reply())
        self.p.walking.about(self.g.reply(), foes)
        self.g.minutes += .2
        foes[0]["dy"] = 4
        self.assertEqual(1, len(self.p.walking.about(self.g.reply(), foes)))

    def test_no_retreat_past_one_of_them(self):
        self.g.enemy(dist=6, dx=6, dy=0, name="zombie", pace=.3)
        s = self.g.reply()
        foes = self.p.foes.hostiles(s)
        for _lead, x, y in self.p.house.way_out(s, foes, past=foes):
            self.assertFalse(x > 206 and abs(y - 200) < 2, (x, y))

    def test_no_retreat_through_deep_water(self):
        """In the trial five ways in a row led through a pond, the game asked about what gets wet, and he stood and fought three."""
        self.g.enemy(dist=1, dx=0, dy=1, name="zombie", pace=.3)
        s = self.g.reply()
        rx, ry = s["map_radius"]
        # a pond to the north and the east with him on its rim, and one gap of land through it straight north-west
        s["map"] = ["".join("~" if (x > 0 or y < 0) and x != y and abs(x) < 9 and abs(y) < 9 else "." for x in range(-rx, rx + 1))
                    for y in range(-ry, ry + 1)]
        foes = self.p.foes.hostiles(s)
        places = self.p.house.way_out(s, foes, True)
        self.assertTrue(places)
        dry = self.p.house.dry(s)
        px, py, _z = s["pos"]
        for _lead, x, y in places:
            self.assertLess(dry[x - px, y - py], 99)
        self.g.asked.clear()
        with self.p.guard.off_duty():  # as inside a fight
            self.p.house.leave(s, places)
        x, y = (int(n) for n in next(a for a in self.g.asked if a.startswith("goto")).split()[1].lstrip("@").split(","))
        self.assertLessEqual(dry[x - px, y - py], 6)

    def met(self, moved):
        """A walk of his meets one and the fight leaves him @p moved tiles further on. @return where he goes then."""
        def fight(*_a):
            self.g.quiet()
            self.g.s["pos"] = [200, 200 + moved, 0]
        self.p.combat.fight = fight
        self.g.enemy(dist=8, dx=-8, dy=0, name="fat zombie")
        self.g.asked.clear()
        self.p.game.do("state")
        return self.walks()

    def test_a_walk_goes_on_from_where_the_fight_left_him(self):
        """Ten tiles further on toward home he turned round, to where he had first seen them, and two shady zombies had him."""
        with self.p.guard.on_the_way():
            self.assertEqual([], self.met(10))

    def test_work_is_taken_up_where_it_was(self):
        self.assertEqual([(200, 200)], self.met(10))

    def test_but_not_where_those_he_fled_from_stand(self):
        self.p.combat.fled = {"who": "fat zombie", "at": [(192, 200)], "hour": self.p.sky.hours(self.g.reply())}
        with self.assertRaises(Interrupted):
            self.met(10)
        self.assertEqual([], self.walks())
