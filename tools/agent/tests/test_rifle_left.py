"""The morning he was driven out of his house: what he had put down, what was left in the rifle, and the door nobody offered."""
import re

from pilot.fight import Fight

from .fake import Game, pilot
from .test_fight import AFight as Turns

HELD = "wielding M4 carbine+1 [{0}/30 rounds]: STANAG magazine [{0}/30 rounds]"
VEST = "++ US ballistic vest+8 > STANAG magazine [18/30 rounds], STANAG magazine [4/30 rounds]"


class RifleLeft(Turns):
    """Not the tests of the other one again, only its helpers."""

    def carries(self, *lines, feeds=("STANAG magazine",)):
        plain, self.p.game.ask = self.p.game.ask, None

        def ask(line, *more, **kw):
            return self.g.reply(inventory=list(lines)) if line in ("inv", "inv rounds") else plain(line, *more, **kw)
        self.p.game.ask = ask
        self.p.guns.feeds = lambda _name: list(feeds)

    def near(self, rounds, *lines, foe=None, **state):
        self.odds = .9
        self.carries(HELD.format(rounds), *lines)
        return self.with_rifle(60, foe or {"name": "zombie soldier", "dist": 2, "dx": 2}, rounds=rounds, **state)

    def test_the_fuller_magazine_goes_in_before_he_changes_to_a_blade(self):
        fight, t = self.near(2, VEST)
        self.p.guns.aims = lambda: ({}, None)
        self.assertIn("18 rounds in place of 2", t.options["reload_gun"])
        t.aims = {}
        t.options = {k: v for k, v in t.options.items() if k in ("reload_gun", "take_weapon", "hit_1", "run_away")}
        t.options["take_weapon"] = "the crowbar"
        self.assertEqual("reload_gun", self.rule(fight, t))

    def test_nothing_to_gain_by_reloading(self):
        self.assertNotIn("reload_gun", self.near(12, VEST)[1].options)
        self.assertNotIn("reload_gun", self.near(2)[1].options)
        self.assertNotIn("reload_gun", self.near(3, VEST.replace("[18/", "[3/").replace("[4/", "[1/"))[1].options)

    def test_a_rifle_shot_empty_is_no_weapon(self):
        self.p.guns.at_hand, self.odds = lambda: [], .9
        self.p.gear.carried = lambda _name: True
        make = Fight.__init__

        def begin(fight, *args):
            make(fight, *args)
            fight.weapon = "crowbar"
        Fight.__init__ = begin
        try:
            _fight, t = self.turn({"dist": 3, "dx": 3}, wielding="M4 carbine+1")
        finally:
            Fight.__init__ = make
        self.assertIn("take_weapon", t.options)

    def test_blows_do_not_stop_the_change(self):
        rounds = [2]
        said = []

        def ask(line, *_a, **_k):
            said.append(line)
            if line in ("inv", "inv rounds"):
                return {"ok": True, "inventory": [HELD.format(rounds[0]), VEST]}
            if line.startswith("reload") or said.count("act NO") < 2:
                return {"ok": True, "category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY", "messages": []}
            rounds[0] = 18
            return {"ok": True, "category": "DEFAULTMODE", "messages": []}
        self.p.game.ask, self.p.guns.feeds = ask, lambda _name: ["STANAG magazine"]
        self.assertTrue(self.p.guns.change("M4 carbine+1"))
        self.assertEqual(2, said.count("act NO"))

    def test_the_quick_one_beside_him_is_shot_not_run_from(self):
        foes = {"name": "zombie runner", "dist": 1, "dx": 1, "pace": 1.6}, {"dist": 5, "dx": 5}, {"dist": 6, "dx": 6}, {"dist": 6, "dx": -6}
        self.odds = .9
        fight, t = self.with_rifle(60, *foes)
        t.crowd, t.shoots, t.away = True, True, "run_away"
        t.options.setdefault("run_away", "run")
        self.assertRegex(self.rule(fight, t), "^shoot")
        t.foes[0]["dist"] = 7
        self.assertEqual("run_away", self.rule(fight, t))

    def test_the_bag_with_the_rifle_stays_on(self):
        self.g = Game()
        p = pilot(self.g)
        plain = p.game.ask
        worn = ["assault pack: encumbrance 9, 2 kg", "duffel bag: encumbrance 9, 2 kg"]
        lines = ["wielding steak knife", "assault pack > M4 carbine [30/30 rounds], rag", "duffel bag > rock"]
        p.game.ask = lambda line, *a, **k: self.g.reply(worn=worn) if line == "gear" else self.g.reply(inventory=lines) \
            if line in ("inv", "inv rounds") else plain(line, *a, **k)
        self.assertEqual(["duffel bag"], p.gear.lighten())
        lines[1] = lines[1].replace("M4 carbine [30/30 rounds]", "M4 carbine [0/30 rounds]")
        self.assertEqual(["assault pack", "duffel bag"], p.gear.lighten())

    FAR = {"name": "zombie soldier", "dist": 14, "dx": 14, "dy": 0, "pace": .9}

    def test_a_door_he_has_shut_before_they_are_there(self):
        self.odds = 1.5
        self.assertIn("gives time to aim", self.hut(self.FAR)[1].options["indoors"])
        self.assertNotIn("indoors", self.hut({**self.FAR, "pace": 9})[1].options)
        self.odds = .2
        self.assertNotIn("indoors", self.hut(self.FAR)[1].options)

    def test_a_run_in_the_open_has_a_door_for_its_goal(self):
        """Fourteen steps to the door, and a bar of breath left over: farther than he looked before, and he ran on to nowhere."""
        self.odds, self.step = 3, 14
        ways = {bars: self.hut({**self.FAR, "pace": 1.1}, stamina=bars)[1].options for bars in ("|||||", "|\\", "|||")}
        self.assertEqual([True, False, True], ["indoors" in o for o in ways.values()])
        self.assertIn("14 steps through a door", ways["|||||"]["indoors"])

    def test_the_way_out_is_no_shelter(self):
        self.odds = 1.5
        self.assertIsNone(self.p.house.hideout({**self.hut(self.FAR)[1].s, "outside": False}, []))

    step = 5  # steps until he is through the door of the hut and it can be shut

    def hut(self, *foes, **more):
        """A strange hut behind him, its door three steps away or `step` less two; it is his own one only for the last test."""
        rows = [list("." * 41) for _ in range(41)]
        wall = 21 - self.step
        for x in range(wall - 5, wall + 1):
            for y in range(16, 25):
                rows[y][x] = "#" if x in (wall - 5, wall) or y in (16, 24) else "."
        rows[20][wall] = "+"
        self.p.notes.trips["doors"] = [[96, 100]] if "way_out" in self._testMethodName else []
        self.p.combat.sheltered = -99
        plain = self.p.game.ask
        door = {"features": [{"dx": wall - 20, "dy": 0, "name": "open wood door"}]}
        self.p.game.ask = lambda line, *a, **k: self.g.reply(**door) if re.match(r"look \d+ door", line) else plain(line, *a, **k)
        return self.turn(*foes, outside=True, map=["".join(r) for r in rows], **more)


for name in [n for n in dir(Turns) if n.startswith("test_")]:  # those run where they stand
    setattr(RifleLeft, name, None)
del Turns
