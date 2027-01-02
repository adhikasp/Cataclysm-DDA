"""What a looting trip brings home: the good things next door too, and the second load in the same bag as the first."""
import unittest

from .fake import Game, pilot


class Looting(unittest.TestCase):
    def setUp(self):
        self.game = Game(pos=[500, 500, 0])
        self.pilot = pilot(self.game)
        self.pilot.guns.armoury = lambda: []
        self.pilot.mind.judge = lambda _kind, _text, _ask, _options, rule, **_more: rule

    def on_him(self):
        return [t[1] for t in self.game.things if t[0] != "near"]

    def test_what_lies_next_door_is_fetched_before_going_home(self):
        self.game.things = [["near", "army helmet", 1, 1.5, 2.]]
        self.pilot.notes.seen["530,510,0"] = ["army helmet"]
        self.pilot.looting.search_in = lambda *_a: None
        self.pilot.looting.search(24, haul=True)
        self.assertEqual(["army helmet"], self.on_him())

    def test_what_belongs_to_others_stays_there_and_is_not_asked_for_again(self):
        self.pilot.notes.seen.update({"503,500,0": ["backpack"], "504,500,0": ["hammer"]})
        self.pilot.inventory.wants = lambda _at, _name: True
        self.pilot.inventory.take = lambda x, y, names: self.pilot.looting.pick_up(x, y, names)
        self.game.events = [("^take ", lambda g: g.s.update(ok=False, error="belongs to The Tacoma Commune: backpack"))]
        self.pilot.looting.search_in(24, "", True)
        self.assertEqual(1, len([line for line in self.game.asked if line.startswith("take ")]))
        self.assertTrue(self.pilot.notes.owned(503, 500))

    def test_not_past_an_enemy(self):
        self.game.things = [["near", "army helmet", 1, 1.5, 2.]]
        self.pilot.notes.seen["530,510,0"] = ["army helmet"]
        self.game.enemy(dx=28, dy=10, dist=28)
        self.pilot.looting.snatch(45)
        self.assertEqual([], self.on_him())

    def test_lesser_things_are_put_down_for_it(self):
        self.game.things = [["near", "army helmet", 1, 1.5, 2.], ["carried", "Coding for Beginners", 3, 1., 1.]]
        self.game.capacity = 3.5
        self.pilot.notes.seen["530,510,0"] = ["army helmet"]
        self.pilot.looting.snatch(45)
        self.assertIn("army helmet", self.on_him())

    def test_the_bag_goes_back_for_the_second_load(self):
        done = []
        self.pilot.notes.seen["503,500,0"] = ["M4 carbine", "Desert Eagle"]
        self.pilot.inventory.take = lambda *_a: {"ok": True, "messages": ["You pick up: M4 carbine", "Desert Eagle is not picked up: no room"]} \
            if not done else {"ok": True, "messages": ["You pick up: Desert Eagle"]}
        self.pilot.gear.stash = lambda: done.append("stash")
        self.pilot.gear.wear_bag = lambda: done.append("bag")
        self.pilot.walking.walk_to = lambda _to: done.append("back")

        self.pilot.looting.search_in(24, "", True)
        self.assertEqual(["stash", "bag", "back"], done)

    def test_one_plank_too_many_is_no_reason_to_go_home(self):
        done = []
        self.pilot.notes.seen["503,500,0"] = ["string", "plank"]
        self.pilot.inventory.wants = lambda at, name: not self.pilot.inventory.was_put_down(at, name)
        self.pilot.inventory.take = lambda *a: done.append(a[2]) or {
            "ok": True, "messages": ["You pick up: string", "plank is not picked up: no room"]}
        self.pilot.gear.stash = lambda: done.append("stash")
        self.pilot.looting.search_in(24, "", True)
        self.assertEqual([["string", "plank"]], done)


if __name__ == "__main__":
    unittest.main()
