"""Aug 5: something beat at the den from seven in the morning on, nobody minded it, and at dusk a crowd stood there. And he went
on outside with the last four rounds in the gun when five more came."""
import unittest

from pilot.machine import State
from pilot.may import ALL
from pilot.part import Interrupted, Stop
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
                                       f"vest > 2 items: STANAG 30-round magazine [{self.more}/30 rounds]" if self.more else "vest > 1 item: whistle"]}
        if line == "act DOWN":
            self.s["map"] = [row.replace("+", "'") for row in ROOM]
        return r


class Behind(unittest.TestCase):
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


class PillsInTheDen(Behind):
    """139 multivitamins on him, and the food store is five steps from the den."""
    def setUp(self):
        super().setUp()
        self.pills, answer = 9, self.g.__call__

        def ask(line):
            if line == "eat multivitamin":
                self.asked.append(line)
                self.pills -= self.pills > 0
                return {"ok": self.pills > 0}
            return {"ok": False} if line.startswith("eat ") else answer(line)
        self.p.game.ask, self.p.kitchen.consume = ask, lambda *_a: None

    def taken(self, rounds=3):
        for _ in range(rounds):
            self.p.body.meet_needs()
        return self.asked.count("eat multivitamin")

    def test_he_takes_one_a_day_from_his_pack(self):
        self.assertEqual(1, self.taken())

    def test_one_is_not_a_days_need(self):
        diet = self.p.kitchen.diet
        self.p.kitchen.pantry = lambda: diet.update({k: 40 * (9 - self.pills) for k in ("iron", "calcium", "vitamin c")})
        self.assertEqual(2, self.taken())
        self.assertEqual({"iron", "calcium", "vitamin c"}, set(self.p.notes.trips["fed"]))

    def test_with_none_left_he_does_not_look_every_time(self):
        self.pills = 0
        self.assertEqual(1, self.taken())


class WaterInTheDen(Behind):
    """The den is a bathroom: a toilet with six litres two steps north, and another one behind the door."""
    def setUp(self):
        super().setUp()
        self.raw, self.clean, self.toilets, self.tablets = 0, 0, {(100, 99): "water [6.00 L]", (100, 104): "water [6.00 L]"}, 3
        self.g.s.update(thirst="Dehydrated", pos=[100, 101, 0])
        self.said, water, answer = [], self.p.water, self.g.__call__
        self.p.game.say = self.said.append
        self.p.foes.stalked = lambda _s: True
        water.glasses = lambda clean: self.clean if clean else self.raw

        def ask(line):
            if line.startswith("look 4 water"):
                x, y, _z = self.g.s["pos"]
                return {"ok": True, "items": [{"dx": a - x, "dy": b - y, "names": [what]} for (a, b), what in self.toilets.items()]}
            return answer(line)

        def fill(_tile=None):
            self.drawn_at, self.raw = self.g.s["pos"][:2], 8

        def make(_what, **_how):
            if not self.tablets:
                raise Stop("cannot make clean water: missing: hotplate")
            self.tablets, self.raw, self.clean = self.tablets - 1, self.raw - 4, self.clean + 4

        def consume(_drink):
            if self.clean or self.raw:
                self.drank, self.g.s["thirst"] = "clean" if self.clean else "raw", ""
                return self.drank
        self.drawn_at = self.drank = None
        self.p.game.ask, water.fill, self.p.crafts.make, self.p.kitchen.consume = ask, fill, make, consume

    def test_he_draws_it_and_makes_it_clean_without_opening_the_door(self):
        self.p.body.meet_needs()
        self.assertEqual(([100, 99], "clean", 1), (self.drawn_at, self.drank, self.tablets))
        self.assertNotIn("act DOWN", self.g.asked)

    def test_without_tablets_he_drinks_it_as_it_is_before_he_dries_out(self):
        self.tablets = 0
        self.p.body.meet_needs()
        self.assertEqual(([100, 99], "raw"), (self.drawn_at, self.drank))

    def test_what_stands_behind_the_door_is_left_there(self):
        del self.toilets[100, 99]
        self.g.s["map"] = ROOM[:21] + ["#" * 20 + "+" + "#" * 20] + ROOM[22:]
        self.p.body.stays_in = lambda *_a: True
        self.p.body.meet_needs()
        self.assertEqual((None, None), (self.drawn_at, self.drank))


class DoorGone(Behind):
    """Aug 6, noon: the door he sat behind was smashed, and for an hour all went on as if it were shut."""
    def setUp(self):
        super().setUp()
        self.named, answer = "empty door frame", self.g.__call__
        self.g.s["map"] = [row.replace("+", ".") for row in ROOM]
        self.g.said = ["9:59:30 AM You hear whump! x 9"]
        self.p.game.ask = lambda line: {"features": [{"dx": 0, "dy": 1, "name": self.named}]} if line == "look 9 door" else answer(line)
        self.p.foes.stalked = lambda _s: True

    def test_an_empty_frame_is_no_door(self):
        s = self.p.game.state()
        self.assertEqual((100, 102), self.p.house.doorless(s))
        self.assertIsNone(self.p.house.den_door(s))
        self.assertFalse(self.p.house.shut_in(s) or self.p.refuge.beaten(s))
        self.assertIsNone(self.round())
        self.assertEqual("@100,102", self.p.lodging.open_at())

    def test_a_new_door_in_it_is_one(self):
        self.p.house.doorless(self.p.game.state())
        self.named = "closed makeshift door"
        s = self.p.game.state()
        self.assertIsNone(self.p.house.doorless(s))
        self.assertTrue(self.p.house.shut_in(s) and self.p.refuge.beaten(s))
        self.assertEqual("", self.p.lodging.open_at())


class Hammering(Behind):
    def test_what_beats_at_the_room_is_told_from_what_beats_elsewhere(self):
        self.g.said = ["9:50:00 AM You hear whump! x 4", "9:55:00 AM From the north you hear crash! x 2", "9:10:00 AM You hear whack! x 9",
                       "9:56:00 AM From your position you hear smash! x 5", "9:57:00 AM From the west you hear groaning."]
        self.assertEqual((4, 2), self.p.foes.hammered(self.p.game.state()))

    def test_blows_of_one_that_lies_dead_or_of_before_he_opened_are_over(self):
        for end in "You open the closed wood door.", "The zombie dog dies!":
            self.g.said = ["9:59:20 AM You hear whump! x 5", "9:59:30 AM " + end]
            self.assertEqual((0, 0), self.p.foes.hammered(self.p.game.state()))
            self.assertFalse(self.p.foes.heard(self.p.game.state()) or self.p.foes.at_the_house(self.p.game.state()))
            self.g.said += ["9:59:40 AM You hear whump! x 3"]
            self.assertEqual((3, 0), self.p.foes.hammered(self.p.game.state()))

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

    def test_with_a_good_blade_the_last_rounds_do_not_decide(self):
        """Aug 12: two thousand blows waited out with an army bayonet on his belt."""
        self.g.said, self.g.rounds, self.g.more = ["9:55:00 AM You hear whump! x 9"], 7, 0
        ask, wielded = self.p.game.ask, []
        self.p.game.ask = lambda line: {"ok": True, "weapons": [
            "hammer (carried): damage per second Best 10.7, Vs. Agile 7.4, Vs. Armored 0.7, 79 moves, 0.9% of stamina per blow",
            "Army bayonet (carried): damage per second Best 21.5, Vs. Agile 15.0, Vs. Armored 0.6, 75 moves, 0.8% of stamina per blow"]} \
            if line == "gear" else ask(line)
        self.p.gear.wield = lambda name: wielded.append(name) or self.g.s.update(wielding=name) or True
        self.p.notes.trips.update(stalked=self.p.sky.hours(self.g.reply()) - 2, stalkers=["SWAT zombie"])
        self.assertTrue(self.round())
        self.assertIn("for blows the Army bayonet", self.asked[0][1])
        self.assertIn("2.0 hours ago: SWAT zombie", self.asked[0][1])
        self.assertEqual("Army bayonet", wielded[-1])
        self.assertIn("act DOWN", self.g.asked)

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


class Pressed(Behind):
    """Aug 6: he waited for a storm to pass, waved thirty warnings off, and had half a minute from the first blow on his own
    door until it broke, rifle slung."""
    HEARD = {"category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY", 
             "windows": [{"name": "QUERY_POPUP", "lines": ["Heard whump! Stop waiting? (Case Sensitive)"]}]}

    def setUp(self):
        super().setUp()
        self.did, self.options = [], []
        self.p.combat.await_door = lambda: self.did.append("ready")
        self.p.combat.answer_door = lambda: self.did.append("answer")

        def judge(_kind, text, _question, options, default, **_how):
            self.options.append((text, list(options)))
            self.ready, self.rule = options["ready"], default
            return default
        self.p.mind.judge = judge

    def test_blows_at_his_own_door_are_met_ready(self):
        self.g.said = ["9:59:20 AM You hear whump! x 3"]
        self.assertTrue(self.round())
        self.assertEqual(["ready"], self.did)
        self.assertEqual(["answer", "stay", "ready"], self.options[0][1])
        self.assertFalse(self.round())  # it was decided just now

    def test_his_thirst_is_told_and_how_often_he_stood_there_for_nothing(self):
        self.g.s["thirst"], self.p.notes.trips["stock"] = "Very thirsty", 1.2
        self.g.said = ["9:59:20 AM You hear whump! x 9"]
        for _ in range(3):
            self.p.refuge.answered = -99
            self.round()
        self.assertIn("He is Very thirsty; in here are 0.0 L", self.options[0][0])
        self.assertIn("beyond that door 1.2 L", self.options[0][0])
        self.assertNotIn("in a row", self.options[1][0])
        self.assertIn("2 times in a row", self.options[2][0])

    def test_a_door_that_held_for_hours_is_told_so_and_asked_about_less_often(self):
        for minute in range(10 * 60, 12 * 60, 4):
            self.g.minutes = minute
            self.g.said = [f"{(minute - 1) // 60}:{(minute - 1) % 60:02}:20 AM You hear whump! x 3"]
            self.round()
        self.assertIn("half a minute", self.options[0][0])
        self.assertRegex(self.options[-1][0], r"have for 1\.[5-9] hours.*too weak")
        self.assertIn("ends nothing", self.ready)
        self.assertLess(len(self.options), 10)
        self.g.minutes, self.g.said = 15 * 60, ["2:59:20 PM You hear whump! x 3"]  # somebody else, hours later
        self.assertTrue(self.round())
        self.assertIn("half a minute", self.options[-1][0])

    def test_after_standing_ready_in_vain_for_an_hour_the_weak_one_is_met_while_it_is_alone(self):
        """Aug 13: a shambler that could hardly walk beat there for twelve hours, until a devourer heard it and took the door in four seconds."""
        rules = []
        for minute in range(10 * 60, 12 * 60, 4):
            self.g.minutes = minute
            self.g.said = [f"{(minute - 1) // 60}:{(minute - 1) % 60:02}:20 AM You hear whump! x 3"]
            if self.round():
                rules.append(self.rule)
        self.assertEqual("ready", rules[0])
        self.assertIn("answer", rules)
        self.assertIn("draws others: a strong one breaks such a door in seconds", self.options[-1][0])

    def test_hurt_by_night_or_short_of_rounds_he_still_gets_ready_but_opens_to_nobody(self):
        self.g.said, self.g.rounds, self.g.more = ["9:59:20 AM You hear whump! x 3"], 3, 0
        self.g.s["pain"] = "Intense pain"
        self.assertTrue(self.round())
        self.assertEqual(["stay", "ready"], self.options[0][1])
        self.g.minutes, self.g.said = 23 * 60, ["10:59:20 PM You hear whump! x 3"]
        self.assertTrue(self.round())
        self.assertEqual(["ready"] * 2, self.did)

    def wait(self, *said):
        """An hour's wait inside the hour of another state, as on that day, with the game's question in it."""
        calls, p = [], self.p
        ask = p.game.ask

        def asks(line):
            if line == "pick 1 hour" or line == "act NO" and calls.count("act NO") < 5:
                calls.append(line)
                self.g.said = said
                return {**ask("state"), "ok": True, **self.HEARD}
            calls.append(line)
            return ask(line)
        p.game.ask = asks

        class Inner(State):
            may = ALL
            lasting = True

            def wanted(self, _now):
                return "time"

            def act(self, now):
                if "pick 1 hour" in calls:
                    self.game.minutes = 0
                    raise Stop("waited")
                self.work.activity("pick 1 hour")

        class Outer(Inner):
            def act(self, now):
                self.machine.run(self.machine.made([Inner()]), now.hours + 1)
        try:
            p.machine.run(p.machine.made([Hammered(), Outer()]), p.machine.now().hours + 1)
        except Stop:
            pass
        return calls

    def test_the_wait_ends_for_them(self):
        calls = self.wait("9:59:20 AM You hear whump! x 3")
        self.assertEqual(["ready"], self.did)
        self.assertNotIn("act NO", calls[:calls.index("act YES")])

    def test_blows_far_off_do_not_end_it(self):
        calls = self.wait("9:59:20 AM From the west you hear whump! x 3")
        self.assertEqual([], self.did)
        self.assertEqual(6, calls.count("act NO"))


class Awaiting(Behind):
    def test_takes_the_gun_and_fights_what_comes_through(self):
        fights = []

        def fight(within):
            fights.append(within)
            self.g.s["creatures"] = []
        self.g.s["wielding"], self.g.s["creatures"] = "hatchet", []
        self.p.gear.wield = lambda name: self.g.asked.append(f"(wield {name})")
        self.p.combat.fight = fight
        self.g.events = [("act pause 5", lambda g: g.s.update(creatures=[{**ZOMBIE, "dist": 2, "dy": 2, "dx": 0}]))]
        self.p.combat.await_door()
        self.assertIn("(wield M4 carbine)", self.g.asked)
        self.assertEqual([12], fights)
        self.assertLessEqual(self.g.asked.count("act pause 5"), self.p.combat.QUIET + 1)
        self.assertNotIn("act DOWN", self.g.asked)


class WayOut(Behind):
    def test_leave_to_go_out_does_not_open_a_beaten_door(self):
        """Aug 6, 2 PM: dehydrated, with water two rooms away and something beating at the den, leave to go out was all it took."""
        self.p.notes.trips["let_out"] = self.p.sky.hours(self.p.game.ask("state"))
        self.g.said = ["9:59:30 AM From the east you hear whump! x 9"]
        self.assertFalse(self.p.refuge.fenced("goto @115,96 1")[1])
        self.g.said = ["9:59:30 AM You hear whump! x 9"]
        self.assertIn("beats at the very door", self.p.refuge.fenced("goto @115,96 1")[1])
        self.assertFalse(self.p.refuge.fenced("goto @100,99")[1])  # a step back from it is free
        self.p.notes.trips["let_out"], self.p.errands.chosen = -99, True  # sent for water by hand: the same door, the same hunter
        self.assertIn("beats at the very door", self.p.refuge.fenced("goto @115,96 1")[1])
        with self.p.machine.danger():  # in a fight, and when he goes out to meet it, it is his to open
            self.assertFalse(self.p.refuge.fenced("goto @115,96 1")[1])
        self.g.said = ["9:55:00 AM You hear whump! x 9"]
        self.assertFalse(self.p.refuge.fenced("goto @115,96 1")[1])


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
