"""Three levels: the rule where it is clear, the model where it is not, whoever watches where the model is not enough."""
import unittest

from .fake import Game, pilot


class Model:
    """Says what the test wants it to say."""
    UNSURE = .35

    def __init__(self, said, sure):
        self.says, self.sure, self.said, self.asked = said, sure, None, []

    def pick(self, kind, text, ask, options, rule, *_a, **_k):
        self.asked.append(kind)
        self.said = self.says
        return self.says or rule


class Levels(unittest.TestCase):
    WAYS = {"fight": "strike", "leave": "walk off"}

    def judge(self, said, sure, watched=True, ways=None, **more):
        """@return the choice, whether the model was asked, whether whoever watches was."""
        p = pilot(Game())
        p.mind.decider, p.mind.breaker, up = Model(said, sure), watched, []

        def handback(kind, why, options, text="", rule=None):
            up.append(why)
            return ["by hand", 1]
        p.mind.handback = handback
        return p.mind.judge("encounter", "a zombie", "What now?", ways or self.WAYS, "leave", **more), bool(p.mind.decider.asked), bool(up)

    def test_only_one_way_is_no_question(self):
        self.assertEqual(("leave", False, False), self.judge("fight", .9, ways={"leave": "walk off"}))

    def test_a_sure_model_decides(self):
        self.assertEqual(("fight", True, False), self.judge("fight", .9))

    def test_an_unsure_model_asks_further_up(self):
        self.assertEqual(("by hand", True, True), self.judge("fight", .2))

    def test_no_answer_from_the_model_asks_further_up(self):
        self.assertEqual(("by hand", True, True), self.judge(None, 0))

    def test_grave_and_bolder_than_the_careful_rule(self):
        self.assertEqual(("by hand", True, True), self.judge("fight", .9, grave=True))
        self.assertEqual(("leave", True, False), self.judge("leave", .9, grave=True))

    def test_going_out_is_always_asked(self):
        self.assertEqual(("by hand", True, True), self.judge("fight", .9, up=True))
        ways = {"stay": "rest", "forage": "pick berries"}
        self.assertEqual(("stay", True, False), self.judge("stay", .9, ways=ways, up=True))
        self.assertEqual(("by hand", True, True), self.judge("stay", .9, ways=ways, up="either way"))  # two portions left: staying is no safe choice

    def test_nobody_watches(self):
        self.assertEqual(("fight", True, False), self.judge("fight", .2, watched=False))
