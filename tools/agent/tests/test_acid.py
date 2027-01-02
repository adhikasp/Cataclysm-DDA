"""Acid or fire under his feet: off it first. Aug 11: he fought, waited and caught his breath for a minute in what a spitter had left."""
import unittest

from pilot.air import Burning
from pilot.combat import Combat
from pilot.fight import AGAIN, Fight
from tests.fake import Game, pilot

TOLD = "You're standing in a pool of acid!"


class Pool(Game):
    """Three by three tiles of acid around @p self.pool; a step into it from outside is asked about first."""
    pool = 100, 100

    def acid(self):
        return max(abs(self.s["pos"][i] - self.pool[i]) for i in (0, 1)) <= 1

    def reply(self, **more):
        ox, oy = (self.s["pos"][i] - 20 for i in (0, 1))
        rows = [["^" if max(abs(ox + x - self.pool[0]), abs(oy + y - self.pool[1])) <= 1 else "." for x in range(41)] for y in range(41)]
        rows[20][20] = "@"
        return super().reply(map=["".join(row) for row in rows], **more)

    def __call__(self, line):
        for name, (dx, dy) in {name: at for at, name in Combat.STEPS.items()}.items():
            if line == f"act {name}" and (dx or dy):
                self.asked.append(line)
                self.s["pos"][0] += dx
                self.s["pos"][1] += dy
                return self.reply(messages=[TOLD] if self.acid() else [])
        if line.startswith("look 1"):
            self.asked.append(line)
            return {"ok": True, "category": "DEFAULTMODE", "items": [],
                    "features": [{"name": "DANGER: pool of acid", "dx": 0, "dy": 0}] if self.acid() else []}
        return super().__call__(line)


class Acid(unittest.TestCase):
    def setUp(self):
        self.g = Pool(outside=True)
        self.p = pilot(self.g)
        self.p.game.messages.append(TOLD)
        self.p.guard.off = 1  # like inside a fight: no second one begins by itself

    def test_the_first_state_of_all_leads_out_of_it(self):
        burning = self.p.machine.made([Burning()])[0]
        self.assertIn("pool of acid", burning.wanted(self.p.machine.now()))
        burning.act(self.p.machine.now())
        self.assertFalse(self.g.acid())
        self.assertIsNone(burning.wanted(self.p.machine.now()))

    def test_out_of_it_before_the_next_blow_and_not_toward_them(self):
        self.g.enemy(dist=3, dx=3)
        fight = Fight(self.p.combat, 20)
        self.assertEqual(AGAIN, fight.look())
        self.assertEqual(AGAIN, fight.look())
        self.assertFalse(self.g.acid())
        self.assertLessEqual(self.g.s["pos"][0], 100)

    def test_who_is_held_deals_with_that_first(self):
        self.g.enemy(dist=1, dx=1)
        self.g.s["effects"] = ["Grabbed"]
        Fight(self.p.combat, 20).look()
        self.assertEqual([100, 100], self.g.s["pos"][:2])

    def test_nothing_is_looked_at_as_long_as_the_game_says_nothing_of_it(self):
        self.p.game.messages.clear()
        self.g.asked.clear()
        self.assertEqual("", self.p.air.burns(self.g.reply()))
        self.assertEqual([], self.g.asked)

    def test_the_fight_ends_outside_of_it(self):
        fight = Fight(self.p.combat, 20)
        fight.moves = ["hit"]
        fight.wrap_up()
        self.assertFalse(self.g.acid())


if __name__ == "__main__":
    unittest.main()
