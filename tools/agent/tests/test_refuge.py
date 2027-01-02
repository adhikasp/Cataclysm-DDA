"""Badly hurt he stays in: the walks that killed him are refused, whoever asks for them."""
import unittest

from pilot.days import day
from pilot.part import Alarm, Stop

from .fake import Game, pilot

SHOCK = {"effects": ["Severe Hypovolemic Shock"]}


class Fence(unittest.TestCase):
    def start(self, **state):
        self.g = Game(**state)
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[99, 94, 0]")
        return self.p

    def test_who_has_to_stay_behind_the_door_puts_the_loot_away_later(self):
        """Home with a full pack and groans at the wall, he stood for eight minutes as if smoke were in the way, then called for help."""
        p = self.start(pos=[99, 94, 0], carry="91%")
        p.house.in_den = lambda _s: True
        groans = [True]
        p.foes.stalked = p.foes.heard = lambda *_a: groans[0]
        laden = next(state for state in p.machine.made(day()) if state.name == "Laden")
        began = p.machine.now().hours
        self.assertTrue(p.machine.run([laden], began + .3))
        self.assertNotIn("drop all but", " ".join(self.g.asked))
        groans[0] = False
        p.machine.run([laden], p.machine.now().hours + .3)
        self.assertIn("drop all but", " ".join(self.g.asked))

    def puddle(self, minutes):
        """@return whether he got from the den to the store with acid in the door for so many minutes, and how often he waited."""
        waited = []

        class Puddle(Game):
            def __call__(self, line):
                if line.startswith("act pause 60"):
                    waited.append(line)
                if line.startswith("goto @100,100") and len(waited) < minutes:
                    return self.reply(ok=False, error="no way there that you know of (acid splatter at @99,98 lies in the way, "
                                                      "and fades by itself)")
                return super().__call__(line)

        self.g = Puddle(pos=[99, 97, 0])
        p = pilot(self.g)
        try:
            p.walking.walk_to([100, 100, 0])
        except Stop:
            return False, len(waited)
        return p.game.state()["pos"] == [100, 100, 0], len(waited)

    def test_acid_in_the_door_is_waited_out(self):
        """Aug 7: the blood of an acidic dog lay in the door of the den for fourteen minutes, and after eight he called for help."""
        self.assertEqual((True, 14), self.puddle(14))

    def test_but_not_for_ever(self):
        came, waited = self.puddle(1000)
        self.assertFalse(came)
        self.assertLess(waited, 60)

    def walks(self):
        return [line for line in self.g.asked if line.startswith(("goto", "travel"))]

    def test_hurt_he_goes_nowhere_far(self):
        p = self.start(**SHOCK)
        for line in ("goto @120,100 1", "travel 60,40"):
            r = p.game.ask(line)
            self.assertFalse(r["ok"])
            self.assertIn("has lost much blood", r["error"])
        self.assertEqual([], self.walks())
        self.assertTrue(p.game.ask("goto @99,94")["ok"])
        self.assertEqual(["goto @99,94 indoors"], self.walks())

    def test_from_distressing_pain_on_he_stays_in(self):
        for pain in ("Severe pain", "Intense pain", "Unmanageable pain", "Distressing pain"):
            r = self.start(pain=pain).game.ask("goto @130,100")
            self.assertFalse(r["ok"], pain)
            self.assertIn("too much pain", r["error"])
        self.assertTrue(self.start(pain="Distracting pain").game.ask("goto @130,100")["ok"])

    def test_he_may_always_come_nearer(self):
        p = self.start(**SHOCK, pos=[112, 100, 0])
        self.assertTrue(p.game.ask("goto @106,100")["ok"])
        self.assertFalse(p.game.ask("goto @113,100")["ok"])

    def test_with_blood_running_cloth_may_be_fetched_from_the_next_room(self):
        p = self.start(wounds=[{"part": "torso", "can_treat": True, "bleeding": "bad"}])
        self.assertTrue(p.game.ask("goto @108,100")["ok"])
        self.assertFalse(p.game.ask("goto @116,100")["ok"])

    def test_no_fence_for_the_well_the_attacked_the_far_and_the_let_out(self):
        foe = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 3, "dx": 3, "dy": 0}
        for state in ({}, {**SHOCK, "creatures": [foe]}, {**SHOCK, "pos": [300, 100, 0]}):
            self.start(**state).game.ask("goto @130,100")
            self.assertEqual(["goto @130,100"], self.walks())
        p = self.start(**SHOCK)
        p.notes.trips["let_out"] = p.sky.hours(p.game.state())
        self.assertTrue(p.game.ask("goto @130,100")["ok"])

    def test_no_walk_for_firewood(self):
        """Death No. 5: water to boil, no wood, and off through the dark house with soldiers at the wall."""
        p = self.start(**SHOCK)
        p.notes.seen["108,108,0"] = ["wooden chair"]
        self.assertFalse(p.fire.firewood())
        self.assertFalse(p.walking.walk_rooms())
        with self.assertRaises(Stop):
            p.kitchen.cook()
        self.assertEqual([], self.walks())

    def test_what_was_out_of_bounds_is_not_forgotten(self):
        p = self.start(**SHOCK)
        p.notes.seen["115,100,0"] = ["cotton sheet"]
        self.assertFalse(p.body.cotton())
        self.assertEqual(["cotton sheet"], p.notes.seen["115,100,0"])

    def test_the_day_begins_with_it(self):
        p = self.start(**SHOCK, hunger="Very hungry")
        now = p.machine.now()
        self.assertEqual("Recovering", next(s.name for s in p.machine.made(day()) if s.wanted(now)))

    def test_soldiers_near_the_house_count_as_lurking(self):
        p = self.start(creatures=[{"name": "feral soldier", "attitude": "hostile", "health": "|||||", "dist": 25, "dx": 25, "dy": 0}])
        self.assertTrue(p.foes.stalked(p.game.state()))


class Waiting(unittest.TestCase):
    def test_time_passes_with_and_without_a_watch(self):
        for watch in (True, False):
            g = Game()
            g.watch, before = watch, g.minutes
            self.assertTrue(pilot(g).work.wait(60))
            self.assertAlmostEqual(60, g.minutes - before, delta=1)

    def test_a_rest_that_is_none_is_given_up(self):
        g = Game(pain="Severe pain")
        g.frozen = True
        p = pilot(g)
        p.body.needs = lambda: None
        with self.assertRaises(Stop) as stop:
            p.body.rest(60)
        self.assertIn("no time passes", str(stop.exception))

    def test_who_comes_back_while_he_catches_breath_is_fought(self):
        """After a fight on the road he sat down and pressed `pause` forty times, while two of them held and bit him."""
        foe = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 2, "dx": 2, "dy": 0, "pace": .7}
        g, fights = Game(stamina="|", outside=True, pos=[300, 300, 0], creatures=[foe]), []
        p = pilot(g)
        p.mind.started = True

        def fight(_within=20):
            fights.append(g.minutes)
            g.s["creatures"] = []
            if len(fights) == 1:
                g.events.append(("act pause", lambda g: g.s.update(creatures=[{**foe, "dist": 1, "dx": 1}])))
            else:
                g.s["stamina"] = "|||||"
        p.combat.fight = fight
        p.game.do("state")
        self.assertEqual(2, len(fights))
        self.assertLessEqual(fights[1] - fights[0], 1)

    def test_slower_pursuers_are_outwalked(self):
        foe = {"name": "zombie", "attitude": "hostile", "health": "|||||", "dist": 21, "dx": 21, "dy": 0, "pace": .7}
        for more, goes_on in (({}, True), ({"pace": 1.2}, False), ({"dist": 4}, False)):
            p = pilot(Game(stamina="||", creatures=[{**foe, **more}]))
            s = p.game.ask("state")
            p.combat.facing = {"stance": "leave", "at": p.sky.hours(s), "names": {"zombie"}, "odds": 2, "hp": 5}
            self.assertEqual(goes_on, p.walking.outwalked(s))
        p.combat.facing = None
        self.assertFalse(p.walking.outwalked(s))

    def test_recovering_passes_the_time_near_the_den(self):
        g = Game(**SHOCK)
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left = p.kitchen.food_left = lambda *_a: 20
        before = g.minutes
        p.refuge.sit_out(3)
        self.assertGreaterEqual(g.minutes - before, 180)
        for line in g.asked:
            if line.startswith("goto @"):
                x, y = map(int, line.split()[1][1:].split(","))
                self.assertLessEqual(min(max(abs(x - 100), abs(y - 100)), max(abs(x - 99), abs(y - 94))), 4, line)

    def recovering(self, litres, meals=9, hour=10, **state):
        g = Game(**{**SHOCK, **state})
        g.minutes = hour * 60.
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left, p.kitchen.food_left, p.water.water_known = lambda: litres, lambda: meals, lambda: True
        self.asked, self.trips, self.ruled, self.open = [], [], [], []
        p.mind.handback = lambda kind, why, options, _text="", rule=None: self.ruled.append(rule) or self.asked.append((why, list(options))) or ["water" if "water" in options else "stay", 1]
        p.water.provide = lambda settled=False: self.trips.append(settled) or self.open.append(p.refuge.kept_in(p.game.state()))
        p.refuge.sit_out(2)
        return g, p

    def test_he_is_let_out_for_water_before_the_last_bottle_is_empty(self):
        _g, p = self.recovering(.8)
        self.assertEqual([("has lost much blood, only 0.8 L of water left", ["stay", "go", "water"])], self.asked)
        self.assertEqual([True], self.trips)
        self.assertEqual([None], self.open)  # the fence is open for the walk,
        self.assertTrue(p.refuge.kept_in(p.game.state()))  # and shut behind him

    def test_raw_water_at_home_is_boiled_before_anybody_walks_for_more(self):
        for steps, offered in ((8, True), (40, False)):
            g = Game(**SHOCK)
            g.minutes = 10 * 60.
            p = pilot(g)
            p.notes.den_file.write_text("[99, 94, 0]")
            p.notes.trips["hearth"] = [100 + steps, 100, 0]
            p.water.water_left, p.kitchen.food_left, p.water.water_known = lambda: 1., lambda: 9, lambda: True
            p.water.worth_boiling, p.fire.woodless = lambda: True, lambda: False
            ruled, cooked = [], []
            p.mind.handback = lambda kind, why, options, _text="", rule=None: ruled.append(rule) or [rule, 1]
            p.kitchen.cook = lambda told=False: cooked.append((told, p.refuge.kept_in(p.game.state())))
            p.refuge.sit_out(1)
            self.assertEqual("boil" if offered else "stay", ruled[0])
            self.assertEqual([(True, None)] if offered else [], cooked[:1])

    def test_raw_water_is_boiled_as_soon_as_it_is_light(self):
        """Aug 23: litres enough were counted at night, and when the question came at nine she had drunk them raw."""
        for clean, ruled in ((0, ["boil"]), (3, [])):
            g = Game(**SHOCK)
            g.minutes = 10 * 60.
            p, asked = pilot(g), []
            p.notes.den_file.write_text("[99, 94, 0]")
            p.notes.trips["hearth"] = [104, 100, 0]
            p.water.water_left, p.kitchen.food_left = lambda: 9., lambda: 9
            p.water.glasses = lambda fit, clean=clean: clean if fit else 5
            p.fire.woodless, p.kitchen.cook = lambda: False, lambda told=False: None
            p.mind.handback = lambda _kind, _why, _options, _text="", rule=None, asked=asked: asked.append(rule) or [rule, 1]
            p.refuge.sit_out(1)
            self.assertEqual(ruled, asked[:1])

    def test_dehydrated_by_day_he_is_told_of_the_dark_and_asked_again_when_it_falls(self):
        """Deaths 6 and 7: sent out for water by day, in shock. The nearer question of `needs` knew only now or never."""
        g = Game(**{**SHOCK, "thirst": "Dehydrated"})
        g.minutes = 20.5 * 60
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left, p.kitchen.food_left, p.water.water_known = lambda: 0, lambda: 9, lambda: True
        asked = []
        p.mind.handback = lambda kind, why, options, _text="", rule=None: asked.append((kind, rule, options["stay"])) or ["stay", 1]
        p.refuge.sit_out(2)
        self.assertEqual([("recovering", "stay"), ("recovering", "water")], [a[:2] for a in asked])
        self.assertIn("until dark", asked[0][2])

    def test_he_does_not_sleep_through_the_dark_he_waits_for(self):
        g = Game(**{**SHOCK, "thirst": "Dehydrated", "tiredness": "Tired"})
        g.minutes = 20 * 60
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left, p.kitchen.food_left, p.water.water_known = lambda: 0, lambda: 9, lambda: True
        done = []
        p.body.sleep = lambda *_a: done.append("slept") or g.s.update(tiredness="")
        p.mind.handback = lambda kind, why, options, _text="", rule=None: done.append(rule) or ["stay", 1]
        p.refuge.sit_out(3)
        self.assertEqual(["stay", "water", "slept"], done[:3])

    def test_hungry_and_sound_he_sets_the_alarm(self):
        """Twelve hours of sleep with two portions of food at home: the day for gathering went with them."""
        for food, torso, woken in ((2, "|||||", True), (30, "|||||", False), (2, "||...", False)):
            g = Game(tiredness="Tired")
            g.minutes = 27 * 60
            g.s["hp"] = {**g.s["hp"], "torso": torso}
            p = pilot(g)
            p.body.needs, p.house.to_den, p.kitchen.food_left = lambda: None, lambda: None, lambda food=food: food
            said, real = [], p.game.ask

            def ask(line):
                said.append(line)
                if line == "act sleep":
                    return {"ok": True, "category": "UILIST", "menu": {"title": "Set alarm to wake up in 8 hours"}}
                if line.startswith("pick"):
                    g.s["tiredness"] = ""
                    return {"ok": True, "category": "DEFAULTMODE"}
                return real(line)
            p.game.ask = ask
            p.body.sleep()
            self.assertEqual(woken, "pick Set alarm to wake up in 8 hours" in said, (food, torso))

    def asleep_with(self, said, every, times):
        """He lies down, and that noise asks him @p times whether to get up, each time so many seconds later."""
        g = Game(tiredness="Tired", pos=[99, 94, 0])
        g.minutes = 27 * 60
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.body.needs, p.house.to_den, p.kitchen.food_left = lambda: None, lambda: None, lambda: 30
        p.house.in_den, p.machine.heeds_alarms = lambda _s: True, lambda: True
        left, answers, real, g.said = [times], [], p.game.ask, []

        def ask(line):
            if line.startswith("messages"):
                return {"ok": True, "messages": g.said}
            if line not in ("act sleep", "act NO", "act YES"):
                return real(line)
            answers.append(line)
            left[0] -= line != "act sleep"
            g.minutes += every / 60
            g.said = [f"{int(g.minutes) // 60 % 24}:{int(g.minutes) % 60:02d}:00 AM {said}"]
            if left[0] > 0 and line != "act YES":
                return {"ok": True, "category": "CANCEL_ACTIVITY_OR_IGNORE_QUERY", "windows": [
                    {"name": "QUERY_POPUP", "lines": ["Heard whump! Stop trying to fall asleep? (Case Sensitive)"]}]}
            g.s["tiredness"] = ""
            return {"ok": True, "category": "DEFAULTMODE"}
        p.game.ask = ask
        return p, answers

    def test_pounding_somewhere_in_the_street_does_not_end_the_night(self):
        """In the new home something pounded to the south every twenty seconds; after forty times "No" he gave up and called for help."""
        p, answers = self.asleep_with("From the south you hear whump!", 20, 90)
        p.body.sleep()
        self.assertEqual(90, answers.count("act NO"))

    def test_a_question_that_comes_back_at_once_is_not_answered_for_ever(self):
        p, answers = self.asleep_with("From the south you hear whump!", 0, 900)
        self.assertRaises(Stop, p.body.sleep)
        self.assertLess(len(answers), 60)

    def test_blows_on_his_own_door_get_him_up(self):
        p, answers = self.asleep_with("You hear whump! x 3", 20, 90)
        self.assertRaises(Alarm, p.body.sleep)
        self.assertEqual("act YES", answers[-1])

    def test_dark_or_not_he_does_not_set_out_while_he_can_hardly_walk(self):
        """A runner met him at the door; the trip went on at a quarter of his speed, with 112% of what he could still carry."""
        g = Game(**{**SHOCK, "thirst": "Dehydrated", "tiredness": "Tired", "pain": "Severe pain"})
        g.minutes = 22 * 60
        p = pilot(g)
        p.notes.den_file.write_text("[99, 94, 0]")
        p.water.water_left, p.kitchen.food_left, p.water.water_known = lambda: 0, lambda: 9, lambda: True
        done = []
        p.body.sleep = lambda *_a: done.append("slept") or g.s.update(tiredness="")
        p.mind.handback = lambda kind, why, options, _text="", rule=None: done.append(rule) or ["stay", 1]
        p.refuge.sit_out(2)
        self.assertEqual([], done)  # neither asked nor gone to bed
        g.s["pain"] = "Distracting pain"
        p.refuge.sit_out(1)
        self.assertEqual("water", done[0])
        for late in ({"hour": 27}, {"hour": 22, "thirst": "Parched"}):  # the night is nearly over, or he is nearly dead
            self.recovering(0, **{"thirst": "Dehydrated", "pain": "Severe pain", **late})
            self.assertEqual("water", self.ruled[0])

    def test_unwatched_he_goes_for_water_only_when_no_blood_comes_back_any_more(self):
        self.recovering(0, thirst="Very thirsty")
        self.assertEqual("stay", self.ruled[0])
        self.recovering(0, thirst="Dehydrated")
        self.assertEqual("stay", self.ruled[0])  # by day, where all of them see him: death No. 7
        self.recovering(0, hour=22, thirst="Dehydrated")
        self.assertEqual("water", self.ruled[0])
        self.recovering(0, thirst="Parched")  # he would not live to see the night
        self.assertEqual("water", self.ruled[0])

    def test_short_of_food_is_said_and_plenty_is_not(self):
        self.recovering(5, 0)
        self.assertEqual([("has lost much blood, only 0 portions of food left", ["stay", "go"])], self.asked)
        self.recovering(5)
        self.assertEqual([], self.asked)

    def test_the_hours_are_waited_out_in_the_den(self):
        g, _p = self.recovering(5)
        where = None
        for line in g.asked:
            where = line if line.startswith("goto @") else where
            if line == "pick 30 minutes":
                self.assertTrue(where.startswith("goto @99,94"), where)


class Chased(unittest.TestCase):
    def start(self, foe, **state):
        g = Game(pos=[108, 100, 0], outside=True, **state)
        g.s["creatures"] = [{"name": "zombie runner", "attitude": "hostile", "health": "|||||", "pace": 1.5, "dist": max(map(abs, foe)),
                             "dx": foe[0], "dy": foe[1]}]
        g.events.append(("^goto @104,100", lambda g: g.s.update(outside=False)))
        p = pilot(g)
        p.notes.trips["doors"] = [[104, 100]]
        p.walking.walk_to = lambda *_a: g.asked.append("home")
        self.shut = []
        p.house.shut = lambda x, y, _name: g.asked.append("shut") or ""
        return g, p

    def test_the_door_is_shut_before_he_goes_to_the_store(self):
        g, p = self.start((16, 0))
        p.house.home()
        self.assertEqual(["goto @104,100", "shut", "home"], [a for a in g.asked if a in ("shut", "home") or a.startswith("goto")][:3])

    def test_not_with_the_enemy_as_near_to_the_door(self):
        g, p = self.start((-3, 0))
        p.game.state = lambda: g.reply()
        p.house.home()
        self.assertNotIn("shut", g.asked)


if __name__ == "__main__":
    unittest.main()
