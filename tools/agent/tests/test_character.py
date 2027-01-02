"""One pilot, many characters: what is particular about each stands in a file of their own, and so do their notes."""
import json
import tempfile
import unittest
from pathlib import Path

import kept
from decide import Decider
from pilot import Pilot
from pilot.character import SETTINGS, change, file_of, from_words, listed, usual
from pilot.part import Stop

from .fake import Game, pilot

ANN = {"name": "Ann O'Hara", "world": "Hill Valley", "sex": "female", "profession": "Chef", "traits": ["Vegetarian"]}
BOB = {"name": "Bob", "world": "Hill Valley", "sex": "male", "profession": "Soldier", "traits": []}


def folder():
    return Path(tempfile.mkdtemp(prefix="pilot-test-"))


def play(who, state, **more):
    game = Game(**more)
    game.who = who
    return Pilot(game, Decider(state), state)


class Settings(unittest.TestCase):
    def test_every_setting_has_its_constant_and_takes_its_own_usual_value(self):
        state = folder()
        for key in SETTINGS:
            value = usual(key)
            words = {True: "yes", False: "no"}[value] if isinstance(value, bool) else value if isinstance(value, str) else json.dumps(value)
            if SETTINGS[key].kind == "words":
                words = ", ".join(value)
            change(state, None, key, words)
            self.assertEqual(value, from_words(key, words), key)
        p = play(None, state)
        for key, s in SETTINGS.items():
            part, name = s.of.split(".")
            self.assertEqual(usual(key), getattr(p.mind.decider if part == "decider" else p.parts[part], name), key)

    def test_what_is_set_holds_for_the_part_and_for_this_pilot_only(self):
        state = folder()
        p = play(ANN, state)
        p.character.set("sure_shot", "75")
        self.assertEqual(75, p.guns.SURE)
        self.assertEqual(usual("sure_shot"), play(BOB, folder()).guns.SURE)
        self.assertEqual(75, play(ANN, state).guns.SURE)
        p.character.set("sure_shot", "default")
        self.assertEqual(usual("sure_shot"), p.guns.SURE)

    def test_a_slip_is_told_and_changes_nothing(self):
        state = folder()
        for key, text in (("shure_shot", "70"), ("shure_shot", "default"), ("sure_shot", "many"), ("sure_shot", "500"), ("alcohol", "maybe"), ("hours", "noon"),
                          ("never_eat", "meat("), ("carry_also", '[["rope"]]'), ("carry_also", "rope")):
            with self.assertRaises(Stop, msg=f"{key} {text}"):
                change(state, None, key, text)
        self.assertFalse(file_of(state, None).exists())

    def test_a_broken_file_stops_the_start_but_not_a_fight(self):
        state = folder()
        p = play(ANN, state)
        p.character.set("hours", "day")
        file_of(state, p.character.who).write_text("hours = day")
        p.character.reread()
        self.assertEqual("day", p.sky.HOURS)
        with self.assertRaisesRegex(Stop, "ann-o-hara@hill-valley.toml"):
            play(ANN, state)

    def test_changed_from_outside_while_a_skill_waits(self):
        state = folder()
        p = play(ANN, state)
        p.notes.keep_notes()
        change(state, p.character.who, "strangers", "leave")
        p.notes.load_notes()
        self.assertEqual("leave", p.people.STRANGERS)

    def test_the_list_names_all_and_marks_what_is_set(self):
        state = folder()
        change(state, None, "alcohol", "no")
        text = listed(state, None)
        self.assertIn("alcohol = no  (set)", text)
        for key in SETTINGS:
            self.assertIn(f"  {key} = ", text)
        self.assertEqual(4, len(listed(state, None, "alcohol").splitlines()))


class Notes(unittest.TestCase):
    def test_somebody_else_starts_fresh_and_the_first_gets_theirs_back(self):
        state = folder()
        ann = play(ANN, state)
        ann.notes.base_file.write_text("[1, 2, 0]")
        ann.notes.trips["hazards"].append([0, 0, 2, 1, "zombie hulk"])
        ann.notes.keep_notes()
        bob = play(BOB, state)
        self.assertIsNone(bob.notes.store_tile())
        self.assertEqual([], bob.notes.trips["hazards"])
        bob.notes.base_file.write_text("[7, 7, 0]")
        bob.notes.keep_notes()
        ann = play(ANN, state)
        self.assertEqual([1, 2, 0], ann.notes.store_tile())
        self.assertEqual("zombie hulk", ann.notes.trips["hazards"][0][4])
        self.assertEqual([7, 7, 0], play(BOB, state).notes.store_tile())

    def test_notes_from_before_are_of_whoever_is_played(self):
        state = folder()
        (state / "base.json").write_text("[1, 2, 0]")
        change(state, None, "alcohol", "no")
        p = play(ANN, state)
        self.assertEqual([1, 2, 0], p.notes.store_tile())
        self.assertFalse(p.kitchen.DRINKS)

    def test_an_older_game_goes_on_as_before(self):
        state = folder()
        (state / "base.json").write_text("[1, 2, 0]")
        p = play(None, state)
        self.assertEqual([1, 2, 0], p.notes.store_tile())
        self.assertFalse((state / "whose.json").exists())

    def test_settings_are_no_part_of_a_kept_save(self):
        state = folder()
        play(ANN, state).character.set("alcohol", "no")
        self.assertEqual(["whose.json"], [f.name for f in kept.notes_of(state)])

    def test_the_hour_among_old_notes_becomes_a_setting(self):
        state = folder()
        (state / "trips.json").write_text('{"visited": {}, "hazards": [], "hours": "day"}')
        p = play(ANN, state)
        self.assertEqual("day", p.sky.when())
        self.assertNotIn("hours", p.notes.trips)
        p.character.set("hours", "auto")
        p.notes.trips["hours"] = "day"  # an old save came back
        p.notes.keep_notes()
        p.notes.load_notes()
        self.assertEqual("night", p.sky.when())


class Bite(unittest.TestCase):
    """That each of them does what it says."""

    def test_the_model_hears_who_it_is_but_not_the_name(self):
        d = play(ANN, folder()).mind.decider
        self.assertEqual("The survivor: female, Chef. Traits: Vegetarian.", d.born)

    def test_never_eat(self):
        menu = ["  CALORIES  QUENCH  JOY/MAX", "a cooked meat      +300      +0      +3", "b broccoli         +50      +2      +0"]
        p = pilot(lambda line: {"ok": True, "category": "INVENTORY", "text": menu, "date": "Sunday, Jul 27"})
        names = lambda: [f[0] for f in (p.kitchen.pantry(), p.kitchen.larder)[1]]
        self.assertEqual(["cooked meat", "broccoli"], names())
        p.character.set("never_eat", r"\bmeat|bacon")
        self.assertEqual(["broccoli"], names())

    def test_never_wield(self):
        gear = {"ok": True, "weapons": [f"{n} (carried): x Vs. Agile {v}, Vs. Armored 5.0, uses 3.0% of stamina" for n, v in (("machete", 20.0), ("crowbar", 9.0))]}
        inv = {"ok": True, "inventory": ["Glock 19 [5/15 rounds]"]}
        p = pilot(lambda line: gear if line == "gear" else inv if line.startswith("inv") else {"ok": True})
        self.assertEqual("machete", p.gear.weapons()[0][1])
        self.assertEqual(1, len(p.guns.at_hand()))
        p.character.set("never_wield", "machete|glock")
        self.assertEqual(["crowbar"], [w[1] for w in p.gear.weapons()])
        self.assertEqual([], p.guns.at_hand())

    def test_what_is_packed(self):
        p = pilot(Game())
        before = p.inventory.kit()
        p.character.set("carry_also", '[["to climb with", ["grappling hook"], 1]]')
        p.character.set("leave_home", "^hammer$")
        after = p.inventory.kit()
        self.assertIn(("to climb with", ["grappling hook"], 1), after)
        self.assertEqual(len(before), len(after))
        self.assertFalse(any("hammer" in names for _why, names, _n in after))

    def test_strangers_are_met_as_set(self):
        for way, asked in (("leave", []), ("judge", ["meet"])):
            p = pilot(Game(creatures=[{"name": "Kim", "person": True, "follows": False, "attitude": "neutral", "mood": "Calm", "wields": "", "health": "|||||",
                                       "dist": 5, "dx": 5, "dy": 0}]))
            p.notes.trips["people"] = {"Kim": {"follower": False, "stands": ""}}
            p.people.welcome = lambda s: None
            p.character.set("strangers", way)
            calls = []
            p.mind.judge = lambda kind, *a, **k: calls.append(kind) or "leave"
            p.people.meet(p.game.state())
            self.assertEqual(asked, calls)
            self.assertIn("met Kim, who holds nothing: leave", "\n".join(p.game.log_lines))

    def test_no_alcohol(self):
        menu = [f"{'':20}{'CALORIES':>10}{'QUENCH':>10}{'JOY/MAX':>10}", f"{'a fruit wine':20}{'+90':>10}{'+20':>10}{'+80':>10}"]
        eat = {"ok": True, "category": "INVENTORY", "text": menu, "date": "Sunday, Jul 27"}
        for allowed, offered in (("yes", ["fruit\\ wine"]), ("no", [])):
            p = pilot(lambda line: eat if line == "act eat" else Game(thirst="Very thirsty").reply())
            p.character.set("alcohol", allowed)
            tried = []
            p.game.choose = lambda what, *a, **k: tried.append(what.split("(?!")[0])
            p.kitchen.consume(True)
            self.assertEqual(offered, tried)

    def test_learn_first(self):
        p = pilot(Game(skills={"cooking": 1, "handguns": 4}))
        p.learning.shelf = lambda: ({"a cookbook": ("cooking", 5, "1 hour"), "a gun book": ("handguns", 6, "1 hour")}, [])
        order = lambda: [one[2] for one in p.learning.lessons(p.game.state(), {})]
        self.assertEqual(["cooking", "handguns"], order())
        p.character.set("learn_first", "Handguns")
        self.assertEqual(["handguns", "cooking"], order())
