"""What stays on him, what is taken along, and what is put down for it."""
import unittest

from .fake import Game, pilot

KIT = [["wielded", "Halligan bar", 1, 4.8, 3.], ["carried", "plastic bottle > 500mL clean water", 4, .5, .5],
       ["carried", "ESAPI ballistic plate", 2, 2.5, 1.5], ["carried", "box > 66 alcohol wipes", 1, .1, .2], ["carried", "box > 30 alcohol wipes", 1, .05, .1]]


class Inventory(unittest.TestCase):
    def setUp(self):
        self.game = Game()
        self.pilot = pilot(self.game)
        self.inventory = self.pilot.inventory
        self.pilot.guns.armoury = lambda: []
        self.questions = []
        self.answer = None
        self.pilot.mind.judge = self.judge

    def judge(self, kind, _text, _ask, options, rule, **_more):
        self.questions.append((kind, list(options)))
        return self.answer or rule

    def has(self, *things, capacity=50.):
        """Gives him the kit and these, and the strength to carry so many kg."""
        self.game.things = [list(t) for t in (*KIT, *things)]
        self.game.capacity = capacity
        self.game.s["carry"] = f"{100 * self.game.carried() / capacity:.0f}%"

    def on_him(self):
        return [t[1] for t in self.game.things if t[0] != "near"]

    def test_the_kit_stays_and_no_more_of_it(self):
        self.has(["carried", "ESAPI ballistic plate (spare)", 1, 2.5, 1.5], ["carried", "Coding for Beginners", 1, 1., 1.])
        loose = [(t.count, t.name) for t in self.inventory.loose_things(self.inventory.things()[0])]
        self.assertEqual([(1, "box > 30 alcohol wipes"), (1, "ESAPI ballistic plate (spare)"), (1, "Coding for Beginners")], loose)
        self.assertIn("1 Halligan", self.inventory.keeps())
        self.assertIn("2 ESAPI ballistic plate", self.inventory.keeps())

    def test_all_of_it_when_there_is_room(self):
        self.has(["near", "M4 carbine", 1, 3.4, 3.], ["near", "Coding for Beginners", 1, 1., 1.])
        self.inventory.take(101, 100, ["M4 carbine", "Coding for Beginners"])
        self.assertLessEqual({"M4 carbine", "Coding for Beginners"}, set(self.on_him()))
        self.assertEqual([], self.questions)

    def test_the_best_first_and_never_too_much(self):
        self.has(["near", "Introduction to Algorithms", 1, 1.5, 1.], ["near", "M4 carbine", 1, 3.4, 3.], capacity=16.)
        said = self.inventory.take(101, 100, ["Introduction to Algorithms", "M4 carbine"])["messages"]
        self.assertIn("M4 carbine", self.on_him())
        self.assertNotIn("Introduction to Algorithms", self.on_him())
        self.assertLessEqual(self.game.carried(), 16)
        self.assertIn("too heavy", said[-1])

    def test_a_trifle_makes_room_for_a_rifle_unasked(self):
        self.has(["carried", "Coding for Beginners", 3, 1., 1.], ["near", "M4 carbine", 1, 3.4, 3.], capacity=16.)
        self.inventory.take(101, 100, ["M4 carbine"])
        self.assertIn("M4 carbine", self.on_him())
        self.assertEqual([], self.questions)
        self.assertFalse(self.inventory.wants((100, 100), "Coding for Beginners"))  # not picked up again at once

    def test_one_rifle_for_another_is_asked(self):
        self.has(["carried", "M16A4", 1, 3.4, 3.], ["near", "M4 carbine", 1, 3.4, 3.], capacity=15.5)
        self.answer = "swap"
        self.inventory.take(101, 100, ["M4 carbine"])
        self.assertEqual(["swap"], [q[0] for q in self.questions])
        self.assertIn("M4 carbine", self.on_him())
        self.assertNotIn("M16A4", self.on_him())

    def test_too_much_goes_down(self):
        self.has(["carried", "Coding for Beginners", 3, 1., 1.], ["carried", "M4 carbine", 1, 3.4, 3.], capacity=17.)
        self.assertTrue(self.inventory.unburden())
        self.assertLessEqual(self.game.carried(), 17)
        self.assertIn("M4 carbine", self.on_him())
        self.assertIn("Halligan bar", self.on_him())

    def test_the_kit_alone_too_much_is_not_for_a_rule(self):
        self.has(capacity=8.)
        asked = []
        self.pilot.mind.handback = lambda kind, *_a, **_k: asked.append(kind)
        self.assertFalse(self.inventory.unburden())
        self.assertEqual(["load"], asked)


if __name__ == "__main__":
    unittest.main()
