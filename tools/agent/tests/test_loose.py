"""What was put down or taken off is not forgotten, however the work ended."""
import unittest

from pilot.loose import ARMS, BAGS, LOAD, TAKEN_OFF

from .fake import Game, pilot


class LooseEnds(unittest.TestCase):
    def setUp(self):
        self.g = Game()
        self.p = pilot(self.g)
        self.loose = self.p.loose
        self.p.combat.fight = lambda within: self.g.quiet()
        self.p.combat.pulp = lambda *_a: None

    def test_noted_and_struck_off(self):
        self.loose.note(BAGS, ["backpack", "sling"])
        self.loose.done(BAGS, "sling")
        self.assertEqual(["put down: backpack"], [self.loose.told(e) for e in self.loose.open])
        self.loose.done(BAGS, "backpack")
        self.assertEqual([], self.loose.open)

    def test_kept_from_one_run_to_the_next(self):
        self.loose.note(BAGS, ["backpack"])
        self.p.run(["nope"])
        self.p.notes.keep_notes()
        self.p.notes.load_notes()
        self.assertEqual(1, len(self.loose.open))

    def test_kept_though_the_skill_was_cut_off(self):
        """Aug 3: the pack with the M4 was put down for a fight, the piece was cut off there, and nobody knew of it any more."""
        self.p.notes.keep_notes()
        self.loose.note(BAGS, ["assault pack", "sling"], holds=["M4 carbine"])
        self.loose.done(BAGS, "sling")
        self.p.notes.load_notes()
        self.assertEqual(["put down: assault pack"], [self.loose.told(e) for e in self.loose.open])

    def test_no_leg_of_a_walk_before_his_bags_are_on_again(self):
        """As a state of its own, before each leg: whoever put them down may long be gone."""
        for walk in (lambda: self.p.walking.walk_to([160, 200, 0]), lambda: self.p.walking.way("@160,200")):
            for near, enemy in ((True, False), (False, False), (True, True)):
                self.g.s["pos"] = [200, 200, 0]
                self.loose.open.clear()
                self.g.worn.clear()
                self.g.asked.clear()
                self.p.combat.lurks_at = lambda *_a: enemy
                self.p.walking.away = lambda _s: True
                self.loose.note(BAGS, ["assault pack"], at=[204 if near else 250, 200, 0])
                walk()
                worn = [n for n, a in enumerate(self.g.asked) if a == "wear assault pack"]
                gone = [n for n, a in enumerate(self.g.asked) if a.startswith("goto @160,200")]
                self.assertTrue(gone)
                self.assertEqual(near and not enemy, bool(worn), (near, enemy))
                self.assertTrue(not worn or worn[0] < gone[0])

    def test_club_and_spear_do_not_change_places_all_day(self):
        """Aug 12: each was laid down for the other, and taken up again for that."""
        self.g.s["pos"], self.g.s["wielding"] = [200, 200, 0], "spear"
        self.p.notes.seen["200,200,0"] = ["large wooden club"]
        self.p.notes.note_items = lambda *_a: None
        for club, taken in ((8, []), (9.5, []), (14, ["large wooden club"])):
            got = []
            self.p.gear.weapons = lambda *_a, club=club: [(9, "spear", "wielded", 1), (club, "|\\ large wooden club", "nearby", 1)]
            self.p.gear.wield = lambda name, got=got: got.append(name) or True
            self.loose.open.clear()
            self.loose.note(ARMS, ["large wooden club"], at=[200, 200, 0])
            self.assertTrue(self.loose.settle(self.loose.open[0]))
            self.assertEqual(taken, got, club)

    def test_a_weapon_laid_down_for_another_is_taken_up_again(self):
        """Jul 31: the cudgel went to the ground for a knife, the frog was left alone, and she walked on without the cudgel."""
        gear, s = self.p.gear, self.g.s
        for bagged in (True, False):
            self.loose.open.clear()
            s["wielding"], gear.against, gear.changed = "|\\ cudgel", None, -99
            gear.arm = lambda *_a, **_k: s.update(wielding="pocket knife")
            gear.carried = lambda name: bagged and "cudgel" in name
            gear.suit([{"name": "mimic treefrog", "dist": 3, "dx": 3, "dy": 0, "harm": .5}])
            self.assertEqual([] if bagged else ["laid down for another weapon: cudgel"], [self.loose.told(e) for e in self.loose.open])
        gear.wield = lambda name: s.update(wielding="|\\ " + name) or True
        self.assertTrue(self.loose.settle(self.loose.near(s)))
        self.assertEqual("|\\ cudgel", s["wielding"])
        self.assertEqual([], self.loose.open)

    def test_said_at_the_end_of_a_skill(self):
        self.loose.note(BAGS, ["backpack"])
        said, _ = self.p.run(["hours", "day"])
        self.assertIn("NOT SETTLED YET: @100,100 put down: backpack", said)

    def test_what_was_taken_off_goes_on_again(self):
        self.loose.note(TAKEN_OFF, ["army jacket"])
        self.assertTrue(self.loose.settle(self.loose.open[0]))
        self.assertIn("wear army jacket", self.g.asked)
        self.assertEqual([], self.loose.open)

    def test_a_bag_that_did_not_go_on_is_not_settled(self):
        """Put down on a camp's land it had become the camp's: `wear` went well, and the pistol in it stayed there."""
        self.g.not_his = ("sling",)
        self.loose.note(BAGS, ["sling"])
        seen = self.p.notes.note_items
        self.p.notes.note_items = lambda look: seen(look) or self.p.notes.seen.update({"100,100,0": ["sling > pistol"]})
        self.assertFalse(self.loose.settle(self.loose.open[0]))
        self.assertEqual(["sling"], self.loose.open[0]["what"])
        self.g.not_his = ()
        self.assertTrue(self.loose.settle(self.loose.open[0]))

    def test_what_a_grab_tore_off_is_picked_up_again(self):
        bag = ["wielding |\\ meat cleaver", "++ assault pack > 2 items [5.9 of 66.2 L]: M4 carbine+1 [30/30 rounds], 3 x makeshift bandage"]
        answers = {"inv": {"ok": True, "inventory": bag}, "look 3": {"ok": True, "center": [100, 100, 0], "features": [], "items": [
            {"dx": 1, "dy": 0, "names": ["M4 carbine+1 (30/30)", "pebble"]}]}}
        for name in ("ask", "do"):
            setattr(self.p.game, name, lambda line, *a, _was=getattr(self.p.game, name), **k: answers.get(line) or _was(line, *a, **k))
        before = self.loose.carried()
        self.assertEqual({"meat cleaver": 1, "assault pack": 1, "M4 carbine+1": 1, "makeshift bandage": 3}, dict(before))
        answers["inv"] = {"ok": True, "inventory": [bag[0], "++ assault pack"]}
        self.loose.fell(before, self.loose.carried(), [100, 100, 0])
        self.assertEqual(["torn off in a fight: M4 carbine+1, makeshift bandage"], [self.loose.told(e) for e in self.loose.open])
        e = self.loose.open[0]
        self.assertFalse(self.loose.settle(e))  # the bandages are not there
        self.assertIn("take @101,100 M4 carbine+1", self.g.asked)
        self.assertEqual(["makeshift bandage"], e["what"])

    def test_what_he_wears_again_is_not_looked_for(self):
        self.loose.note(BAGS, ["assault pack", "sling"], at=[300, 100, 0])
        ask = self.p.game.ask
        self.p.game.ask = lambda line, *a, **k: {"ok": True, "worn": ["++ MOLLE assault pack+3 > 2 items: encumbrance 22, 7.1 kg"]} \
            if line == "gear" else ask(line, *a, **k)
        self.loose.worn_again()
        self.assertEqual(["put down: sling"], [self.loose.told(e) for e in self.loose.open])

    def test_far_off_is_a_trip_and_not_settled_in_passing(self):
        self.loose.note(BAGS, ["assault pack"], at=[300, 100, 0], holds=["M4A1"])
        self.assertIsNone(self.loose.near(self.p.game.state()))
        self.p.places.way_facts = lambda *_a: "200 m"
        (text, _do), = self.loose.trips()
        self.assertIn("assault pack, with M4A1 in it", text)

    def test_the_stairs_come_first(self):
        """Aug 26: the spear lay above the cellar she sat in, and the walk ended with "no way there that you know of"."""
        went = []
        self.p.walking.to_floor = lambda tile: went.append(tile) or True
        self.p.walking.go = went.append
        self.p.house.home = lambda: went.append("home")
        self.loose.settle = lambda _e: None
        self.loose.bring({"kind": ARMS, "what": ["spear"], "at": [3978, 2390, 0], "to": None, "holds": []})
        self.assertEqual([[3978, 2390, 0], "@3978,2390", "home"], went)

    def test_given_up_after_a_few_tries(self):
        self.loose.note(BAGS, ["backpack"])
        self.loose.open[0]["tries"] = self.loose.TRIES
        self.assertIsNone(self.loose.near(self.p.game.state()))

    def test_attacked_with_a_load(self):
        """He lets go for the fight, and takes hold again where he stood, or it is written down."""
        self.p.walking.grab("plank", "@100,110")
        self.g.events = [("use", lambda g: g.enemy())]
        self.p.game.do("use hammer")
        self.assertEqual(("plank", "@100,110"), tuple(self.p.walking.dragged))
        self.p.walking.unwound()
        self.assertEqual(LOAD, self.loose.open[0]["kind"])
        self.assertFalse(self.p.walking.dragged)
