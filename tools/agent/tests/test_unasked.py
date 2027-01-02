"""Death No. 13. Somebody hammered on the refrigerator in the doorway for half an hour and "did not come"; when he was
inside, a helper that only wanted the rifle in hand began the fight, and nobody was asked while he ran in circles."""
import unittest

from pilot.fight import Fight
from pilot.moves import go_home
from pilot.part import Stop

from . import test_fight
from .fake import Game, pilot
from .test_mind import Model

HAMMERS = {"name": "zombie child", "dist": 2, "dx": -2, "dy": 0, "pace": 1.1}
WALLED = ["." * 19 + "#" + "." * 21] * 41  # between him and it
CLANG = ["You hear clang! x 317"]


class NothingStarted(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.fights = 0
        self.p.combat.fight = self.fight
        self.p.mind.started = False
        self.g.enemy()

    def fight(self, _within):
        self.fights += 1
        self.g.quiet()

    def test_who_only_looks_sees_them(self):
        self.assertEqual(1, len(self.p.game.do("state")["creatures"]))
        self.assertEqual(0, self.fights)

    def test_who_wants_the_rifle_is_told(self):
        with self.assertRaisesRegex(Stop, "No skill was started"):
            self.p.game.do("wield M4 carbine")
        self.assertEqual(0, self.fights)

    def test_a_skill_fights(self):
        self.p.mind.started = True
        self.p.game.do("wield M4 carbine")
        self.assertEqual(1, self.fights)


class BeatingItsWayIn(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.p.notes.base_file.write_text("[100, 100, 0]")
        self.g.s.update(outside=False, map=WALLED)
        self.g.enemy(**HAMMERS)
        self.fights = 0
        self.p.combat.fight = self.fight

    def fight(self, _within):
        self.fights += 1
        return "alone"

    def test_it_is_looked_at_again_while_it_hammers(self):
        self.p.game.messages[:] = CLANG
        self.p.game.do("state")
        self.p.game.do("state")
        self.assertEqual(1, self.fights)
        self.g.minutes += 20
        self.p.game.do("state")
        self.assertEqual(2, self.fights)

    def test_a_quiet_one_is_left_alone(self):
        self.p.game.messages[:] = ["You finish the carving."]
        self.p.game.do("state")
        self.g.minutes += 20
        self.p.game.do("state")
        self.assertEqual(1, self.fights)

    def test_what_counts_as_blows(self):
        s, foes = self.g.reply(), [HAMMERS]
        for said, yes in ((CLANG, True), (["From the northwest you hear clang! x 5"], True), (["You hear metal screeching! x 3"], True),
                          (["You hear clang!"], False), (["From your position you hear clang! x 9"], False),
                          (["You hear a dog bark. x 9"], False)):
            self.p.game.messages[:] = said
            self.assertEqual(yes, self.p.house.battered(s, foes), said)
        self.p.game.messages[:] = CLANG
        self.assertFalse(self.p.house.battered(s, [{**HAMMERS, "dist": 9}]))
        self.assertFalse(self.p.house.battered({**s, "outside": True}, foes))
        self.assertFalse(self.p.house.battered({**s, "map": ["." * 41] * 41}, foes))  # it stands in the room with him


class Asked(test_fight.AFight):
    """Only the setting is borrowed."""

    def at_home(self, *foes, ignored=0, said=CLANG, **state):
        self.p.notes.base_file.write_text("[100, 100, 0]")
        self.g.s["creatures"] = [{**test_fight.ZOMBIE, **f} for f in foes]
        self.g.s.update(outside=False, map=WALLED, **state)
        self.p.game.messages[:] = said
        fight = Fight(self.p.combat, 20)
        fight.look()
        fight.ignored, fight.closest, fight.moves = ignored, foes[0]["dist"], ["wait"] * ignored
        return fight, fight.look()

    def test_the_one_at_the_wall_is_not_called_harmless(self):
        _fight, t = self.at_home(HAMMERS, ignored=20)
        self.assertNotEqual("alone", t)
        self.assertTrue(t.breaking)
        self.assertEqual("alone", self.at_home(HAMMERS, ignored=20, said=["You wait."])[1])

    def test_it_is_asked_what_to_do_about_it(self):
        fight, t = self.at_home(HAMMERS, ignored=20)
        fight.weigh(t)
        t.stance, t.options, t.away, fight.asked_hp = "fight", {}, None, 5
        self.assertIn("beating its way into the house", fight.doubt(t, "wait"))

    def doubts(self, moves, odds=1.5, **state):
        self.odds, self.stance = odds, "leave"
        fight, t = self.turn({"dist": 2, "dx": 2, "dy": 0, "pace": 1.1}, outside=True, **state)
        fight.moves, fight.asked_hp = moves, 5
        fight.weigh(t)
        return fight.doubt(t, "run_away") or ""

    def test_running_in_circles_is_asked_about(self):
        self.assertIn("not shaken off", self.doubts(["hit_1"] * 2 + ["run_away"] * 6))
        self.assertNotIn("not shaken off", self.doubts(["hit_1"] * 6 + ["run_away"] * 2))
        self.assertIn("no breath left", self.doubts(["hit_1"] * 4 + ["run_away"] * 4, stamina="|"))

    def test_no_way_home_from_room_to_room(self):
        self.p.notes.base_file.write_text("[92, 100, 0]")
        self.stance = "leave"
        self.assertNotIn("go_home", self.turn({"dist": 2, "dx": 2}, outside=False)[1].every)

    def test_no_way_home_that_only_leads_around_the_crowd(self):
        """Lost fight no. 22: thirty times "home", from 9 m to 23 m away from it, and the breath gone."""
        self.p.notes.base_file.write_text("[130, 100, 0]")
        self.stance = "leave"
        fight, t = self.turn({"dist": 6, "dx": -6})
        self.assertIn("go_home", t.every)
        self.g.s["pos"] = [100, 100, 0]
        fight.came_nearer([99, 100, 0])
        self.assertEqual([30, 0], fight.homeward)
        for x in (92, 84, 76):
            self.g.s["pos"] = [x, 100, 0]
            fight.came_nearer([x + 8, 100, 0])
        self.assertEqual([30, 24], fight.homeward)
        self.assertNotIn("go_home", self.ways(fight))
        self.g.s["pos"] = [98, 100, 0]  # ten steps from here lead nearer than ever
        self.assertIn("go_home", self.ways(fight))

    def ways(self, fight):
        t = fight.look()
        fight.weigh(t)
        t.stance = self.stance
        return [key for key, _text, _call in go_home(fight, t)]


class Ordered(unittest.TestCase):
    WAYS = {"fight": "strike", "leave": "walk off"}

    def judge(self, said, keep):
        p = pilot(Game())
        p.mind.breaker, p.mind.decider = True, Model(said, .95)
        p.mind.handback = lambda *_a, **_k: ("fight", 1)
        return p.mind.judge("encounter", "", "?", self.WAYS, "leave", keep=keep), p.mind.asked

    def test_the_model_does_not_turn_the_watchers_word_around(self):
        self.assertEqual(("fight", True), self.judge("leave", "fight"))
        self.assertEqual(("fight", False), self.judge("fight", "fight"))
        self.assertEqual(("leave", False), self.judge("leave", None))


class Fog(unittest.TestCase):
    def test_what_they_see(self):
        p = pilot(Game())
        p.sky.dark = lambda _s: False
        self.assertIn("fog", p.sky.seen_from({"weather": "Fog"}))
        self.assertIn("40 tiles far", p.sky.seen_from({"weather": "Clear"}))


for name in [n for n in dir(test_fight.AFight) if n.startswith("test_")]:
    setattr(Asked, name, None)  # they run where they stand

if __name__ == "__main__":
    unittest.main()
