"""Companions teach what they know."""
import unittest

from .fake import Game, pilot

FRIEND = {"name": "Francisco Guerrero", "person": True, "follows": True, "attitude": "friendly", "mood": "Following", "health": "|||||",
          "dist": 1, "dx": 1, "dy": 0, "wields": "cudgel"}
TOPICS = {
    "hello": ("What is it, friend?", {"What's your story?": "hello", "There's something I want you to do.": "do", "Bye.": None}),
    "do": ("I'm all ears, my friend.", {"Can you teach me anything?": "why", "Can you host a training seminar?": None,
                                        "I have something to teach you.": None}),
    "why": ("Why should I teach you?", {"[PERSUADE 61%] Come on, we're friends.": "list", "Never mind.": None}),
    "list": ("Here's what I can teach you…", {"Skill: bashing weapons: 1 (83%) -> 2 (0%)": None, "Skill: rifles: 0 (0%) -> 0 (66%)": "begin",
                                              "Proficiency: Lockpicking: ( 0%) -> (12%)": None, "Eh, never mind.": None}),
    "begin": ("Alright, let's begin.", {"Okay.  Lead the way.": None, "No, we'll be okay here.": "sure"}),
    "sure": ("Alright, let's begin.", {"Sounds good.": "training"}),
    "later": ("Give it some time, I'll show you something new later…", {"Ah, okay.": None})}


class Taught(unittest.TestCase):
    def setUp(self):
        self.game = Game(creatures=[FRIEND])
        self.pilot = pilot(self.game)
        self.people, self.topic, self.trained = self.pilot.people, None, 0
        answer = self.game.__call__

        def call(line):
            if line == "act chat":
                self.topic = "hello"
            elif line.startswith("pick ") and self.topic:
                self.topic = list(TOPICS[self.topic][1].values())[int(line.split()[1])]
                if self.topic == "training":
                    self.topic, self.trained = None, self.trained + 1
                    self.game.minutes += 60
                    self.game.s["skills"] = {"rifles": .6}
            elif line == "act QUIT":
                self.topic = None
            r = answer(line)
            if self.topic:
                said, answers = TOPICS[self.topic]
                r |= {"category": "DIALOGUE", "talk": {"with": "Francisco Guerrero, Patriot", "said": said, "answers": list(answers)}}
            return r
        self.pilot.game.ask = self.pilot.game.do = call
        self.people.welcome(self.pilot.game.state())

    def test_what_they_teach_is_asked_once(self):
        found = self.people.taught(self.pilot.game.state())
        self.assertEqual([1.83, 0, 1], [one[0] for one in found])
        self.assertIn("rifles: now 0 in theory, leads to 0.66", found[1][1])
        self.assertIsNone(self.topic)  # the talk is over
        self.game.asked.clear()
        self.assertEqual(found, self.people.taught(self.pilot.game.state()))
        self.assertNotIn("act chat", self.game.asked)

    def test_a_lesson_is_taken_and_the_next_one_waits(self):
        self.people.taught(self.pilot.game.state())
        self.assertTrue(self.people.lesson("Francisco Guerrero", "rifles"))
        self.assertEqual(1, self.trained)
        self.assertEqual([], self.people.taught(self.pilot.game.state()))
        self.game.minutes += 6 * 60
        self.assertEqual(3, len(self.people.taught(self.pilot.game.state())))

    def test_who_will_not_teach_is_left_alone_for_a_while(self):
        TOPICS["do"][1]["Can you teach me anything?"] = "later"
        self.addCleanup(TOPICS["do"][1].__setitem__, "Can you teach me anything?", "why")
        self.assertEqual([], self.people.taught(self.pilot.game.state()))
        self.game.asked.clear()
        self.assertEqual([], self.people.taught(self.pilot.game.state()))
        self.assertNotIn("act chat", self.game.asked)

    def test_words_are_heard_in_the_dark(self):
        learning = self.pilot.learning
        learning.house.bright_spot = lambda: False
        learning.notes.at_base = lambda: None
        offered = {}

        def judge(_kind, _text, _question, options, _rule):
            offered.update(options)
            return next(k for k, v in options.items() if "rifles" in v)
        learning.mind.judge = judge
        self.assertTrue(learning.learn(self.pilot.game.state()))
        self.assertEqual(1, self.trained)
        self.assertEqual(4, len(offered))
        self.game.s["creatures"] = []
        self.assertIsNone(learning.learn(self.pilot.game.state()))  # nobody near, and no light

    def test_what_was_in_the_way_of_one_lesson_does_not_end_all_learning(self):
        from pilot.game import Stop
        learning, offers = self.pilot.learning, []
        learning.house.bright_spot = lambda: False
        learning.notes.at_base = lambda: None

        def judge(_kind, _text, _question, options, _rule):
            offers.append([v for v in options.values() if "rifles" in v])
            return next((k for k, v in options.items() if "rifles" in v), "rest")
        learning.mind.judge = judge

        def in_the_way(*_):
            raise Stop("no way there: they stand in the only way")
        lesson, learning.people.lesson = learning.people.lesson, in_the_way
        self.assertFalse(learning.learn(self.pilot.game.state()))
        now = learning.sky.hours(self.pilot.game.state())
        self.assertLessEqual(learning.notes.trips["no_training"] - now, 1)
        learning.people.lesson = lesson
        learning.learn(self.pilot.game.state())
        self.assertEqual([1, 0], [len(o) for o in offers])  # the others are still offered

    def test_one_on_watch_is_called_off_first(self):
        orders = []
        self.game.s["creatures"] = [FRIEND | {"mood": "Ignoring"}]
        self.people.order = lambda text, name: orders.append((text, name)) or True
        self.assertEqual(3, len(self.people.taught(self.pilot.game.state())))
        self.assertEqual([("Tell .* to follow", "Francisco Guerrero")], orders)
        self.game.s["creatures"] = [FRIEND]
        self.assertFalse(self.people.off_guard("Francisco Guerrero"))


if __name__ == "__main__":
    unittest.main()
