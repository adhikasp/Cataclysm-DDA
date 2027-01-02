"""Aug 6: a dead dog lay in the doorway of his den. With two of them behind him it took nine seconds to get it out, and once the
door was shut he was led back through it, to where he had met them."""
import unittest

from pilot.loose import ARMS
from pilot.part import Interrupted, Stop
from pilot.refuge import Threshold

from .fake import ZOMBIE, Game, pilot

WALL = 21  # the column of the map right of him


def walled(door):
    """A wall along the whole map right of him, with one door in it beside him."""
    return ["." * WALL + (door if y == 20 else "#") + "." * 19 for y in range(41)]


class HeldUp(Game):
    """The first walk ends after two steps, before an enemy."""
    met = False

    def __call__(self, line):
        if not line.startswith("goto") or self.met:
            return super().__call__(line)
        self.met = True
        self.asked.append(line)
        self.s["pos"] = [102, 100, 0]
        self.enemy()
        return self.reply()


class LedBack(unittest.TestCase):
    def setUp(self):
        self.g = HeldUp()
        self.p = pilot(self.g)
        self.p.combat.pulp = lambda *_a: None
        self.p.combat.fight = self.fight

    def fight(self, _within):
        self.g.quiet()
        self.after()

    def after(self):
        self.g.s["pos"] = [104, 100, 0]

    def test_a_walk_goes_on_from_where_the_fight_left_him(self):
        self.p.game.do("goto @110,100")
        walks = [a for a in self.g.asked if a.startswith("goto")]
        self.assertEqual({"goto @110,100"}, set(walks))
        self.assertEqual([110, 100, 0], self.g.s["pos"])

    def test_not_out_again_through_the_door_he_shut(self):
        def after():
            self.g.s.update(pos=[104, 100, 0], map=walled("+"))
            self.p.house.closed = 105, 100
        self.after = after
        with self.assertRaisesRegex(Interrupted, "behind a door"):
            self.p.game.do("goto @110,100")
        self.assertEqual([104, 100, 0], self.g.s["pos"])

    def test_what_lies_on_his_own_side_is_gone_on_with(self):
        def after():
            self.g.s.update(pos=[104, 100, 0], map=walled("+"))
            self.p.house.closed = 105, 100
        self.after = after
        self.p.game.do("goto @98,100")
        self.assertEqual([98, 100, 0], self.g.s["pos"])


class Clogged(unittest.TestCase):
    def setUp(self):
        self.g = Game(map=walled("'"))
        self.p = pilot(self.g)
        self.p.notes.den_tile = lambda: [100, 100, 0]
        self.body, self.held = [101, 100], False
        self.p.game.ask = self.ask
        self.p.walking.steps_to = self.steps_to
        self.p.game.do = lambda _line: {**self.g.reply(), "center": self.g.s["pos"], "features": [], "items": []}
        self.now = self.p.parts["machine"].now

    def ask(self, line):
        if line == "act close":
            shut = self.body != [101, 100]
            self.g.s["map"] = walled("+" if shut else "'")
            return self.g.reply(messages=["You close the door." if shut else "The corpse is too big to just nudge out of the way."])
        if line.startswith("haul"):
            self.held = line == "haul all" and self.g.s["pos"][:2] == self.body
        if line == "look 9 corpse":
            (x, y), (px, py, _z) = self.body, self.g.s["pos"]
            return {"ok": True, "center": self.g.s["pos"], "items": [{"name": "corpse", "dx": x - px, "dy": y - py}], "features": []}
        if line == "look 9 door":
            return {"ok": True, "features": [{"name": "open door", "dx": 101 - self.g.s["pos"][0], "dy": 0}]}
        return self.g.reply()

    def steps_to(self, _s, pos, _steps):
        self.g.s["pos"] = [*pos[:2], 0]
        if self.held:
            self.body = list(pos[:2])
        return True

    def test_remembered_until_it_shuts(self):
        self.p.house.clear_way = lambda *_a: False
        self.p.house.shut(101, 100, "open")
        self.assertEqual([101, 100, 0], self.p.notes.trips["clogged"])
        self.body = [103, 100]
        self.p.house.shut(101, 100, "open")
        self.assertNotIn("clogged", self.p.notes.trips)
        self.assertEqual((101, 100), self.p.house.closed)

    def test_seen_before_anybody_tried_the_door(self):
        self.assertEqual((101, 100), self.p.house.clogged(self.g.reply()))
        self.p.notes.trips.clear()
        self.body = [103, 100]
        self.assertIsNone(self.p.house.clogged(self.g.reply()))

    def test_hunted_it_is_dragged_in(self):
        self.g.enemy(dist=15, dx=15)
        self.p.house.shut(101, 100, "open")
        self.assertEqual(([100, 100], True), (self.body, self.p.house.clapped))

    def test_too_near_to_begin_with_it(self):
        self.g.enemy(dist=4, dx=4)
        self.p.house.shut(101, 100, "open")
        self.assertEqual(([101, 100], False), (self.body, self.p.house.clapped))

    def test_the_state_clears_it_while_it_is_quiet(self):
        (state,), now = self.p.parts["machine"].made([Threshold()]), self.now
        self.g.enemy(dist=15, dx=15)
        self.assertIsNone(state.wanted(now()))
        self.g.quiet()
        self.assertTrue(state.wanted(now()))
        state.act(now())
        self.assertTrue(self.p.house.clapped)
        self.assertIsNone(state.wanted(now()))

    def test_a_hideout_counts_the_clearing(self):
        self.p.house.shelters = lambda _s, _reach=7: iter([(1, (101, 100, "open door"), (102, 100)), (2, (99, 100, "open door"), (98, 100))])
        foe = {**ZOMBIE, "dx": 0, "dy": 5, "dist": 5}
        self.assertEqual((101, 100), self.p.house.hideout(self.g.reply(), [foe])[1][:2])
        self.p.notes.trips["clogged"] = [101, 100, 0]
        self.assertEqual((99, 100), self.p.house.hideout(self.g.reply(), [foe])[1][:2])


class Ended(unittest.TestCase):
    def test_no_new_fight_after_the_stop(self):
        g = Game()
        p, fights = pilot(g), []
        p.combat.fight = lambda _within: fights.append(1) or g.quiet()

        def skill(_args):
            g.enemy()
            raise Stop("he was told to stop")
        p.skills["ends"] = type("Skill", (), {"run": staticmethod(skill)})()
        p.parts["loose"].open.append({"kind": ARMS, "what": ["hatchet"], "at": [100, 100, 0]})
        p.parts["loose"].worn_again = lambda: p.game.do("state")
        p.run(["ends"])
        self.assertEqual([], fights)


if __name__ == "__main__":
    unittest.main()
