"""What lies whole in the house gets up again: smashed before he rests, and met with a weapon if it is too late for that."""
import unittest

from pilot.part import Interrupted

from .fake import Game, pilot


class House(Game):
    """With one body in it, three steps from the den."""
    whole = True

    def __call__(self, line):
        r = super().__call__(line)
        if line.startswith("look") and "corpse" in line and self.whole:
            x, y = self.s["pos"][:2]
            return {**r, "items": [{"dx": 101 - x, "dy": 97 - y, "names": ["bruised corpse of a zombie (fresh)"]}]}
        if line == "act smash" and self.s["pos"][:2] == [101, 97]:
            self.whole = False
        return r


class Acid(House):
    """That body is full of acid, and lies upon one already pulped."""
    refusal = "You cannot pulp acid-filled corpses, they need to be slowly dismembered to prevent acid spraying on your skin."

    def __call__(self, line):
        before, r = self.whole, super().__call__(line)
        if line.startswith("look") and r["items"]:
            r["items"][0]["names"] = ["pulped corpse of a zombie dog (rotten)", "damaged corpse of a acidic zombie dog (fresh)"]
        elif line == "act smash":
            self.whole = before
            return {**r, "messages": [self.refusal]}
        elif line == "act butcher":
            return {**r, "category": "UILIST", "menu": {"entries": ["> 0: zombie dog", "1: acidic zombie dog", "2: Butcher everything"]}}
        elif line == "pick acidic zombie dog":
            return {**r, "category": "UILIST", "menu": {"entries": ["0: Quick butchery  | can't see!  (disabled)", "> 6: Dismember corpse  | 2 minutes"]}}
        elif line == "pick Dismember corpse":
            self.whole = False
        return r


class Body(unittest.TestCase):
    def setUp(self):
        self.g = House(effects=["Severe Hypovolemic Shock"])
        self.p = pilot(self.g)
        self.p.notes.den_file.write_text("[99, 94, 0]")
        self.p.house.secure = lambda *_a: self.g.asked.append("(doors)")

    def test_a_body_full_of_acid_is_taken_apart(self):
        self.g = Acid()
        self.p = pilot(self.g)
        self.p.combat.pulp(12)
        self.assertFalse(self.g.whole)
        self.assertEqual(1, self.g.asked.count("act smash"))

    def test_so_is_one_too_big_to_smash_with_what_he_has(self):
        """Aug 29: with only a spear a zombie cow could not be pulped, and got up again twice."""
        self.g = Acid()
        self.g.refusal = "You cannot pulp this corpse, for you have no tool heavy enough to deal with it quickly."
        self.p = pilot(self.g)
        self.p.combat.pulp(12)
        self.assertFalse(self.g.whole)

    def far_from_the_den(self, *pos):
        for f in (self.p.notes.den_file, self.p.notes.base_file):
            f.write_text("[80, 90, 0]")
        self.g.s["pos"], self.g.asked[:] = [*pos, 0], []
        self.p.combat.pulp(12)

    def test_hurt_he_sees_to_the_one_beside_him(self):
        """Aug 6: in too much pain to go anywhere he sat one step from a hunter that would have got up again."""
        self.far_from_the_den(100, 99)
        self.assertFalse(self.g.whole)

    def test_further_off_it_is_left_and_he_asks_once(self):
        fenced, asked = self.p.refuge.fenced, []
        self.p.refuge.fenced = lambda line: (line.startswith("goto") and asked.append(line), fenced(line))[1]
        self.far_from_the_den(93, 97)
        self.assertTrue(self.g.whole)
        self.assertEqual(1, len(asked))

    def test_behind_a_wall_it_is_not_at_hand(self):
        self.g.s["pos"] = [100, 99, 0]
        self.assertTrue(self.p.combat.at_hand((101, 97)))
        rx, ry = self.g.s["map_radius"]
        self.g.s["map"] = ["#" * (2 * rx + 1) if y == ry - 1 else "." * (2 * rx + 1) for y in range(2 * ry + 1)]
        self.assertFalse(self.p.combat.at_hand((101, 97)))

    def test_smashed_before_the_door_is_shut(self):
        """Jul 29: it rose beside him, in the room whose door he had just shut."""
        self.p.house.to_den()
        self.assertFalse(self.g.whole)
        self.assertEqual([99, 94, 0], self.g.s["pos"])
        self.assertLess(self.g.asked.index("act smash"), self.g.asked.index("(doors)"))
        self.assertIn("goto @101,97 indoors", self.g.asked)

    def test_the_well_do_it_too(self):
        self.g.s["effects"] = []
        self.p.house.lock_up = lambda: None
        self.p.house.to_den()
        self.assertFalse(self.g.whole)
        self.assertEqual([99, 94, 0], self.g.s["pos"])

    def test_not_with_an_enemy_in_the_room(self):
        self.p.guard.off = 1
        self.g.enemy(dist=5, dx=5)
        self.p.combat.lay_to_rest([99, 94, 0])
        self.assertTrue(self.g.whole)

    def test_not_again_from_within(self):
        self.p.body.rest = lambda *_a: self.p.house.to_den()
        self.p.house.to_den()
        self.assertEqual(1, self.g.asked.count("act smash"))


class Armed(unittest.TestCase):
    def test_goes_on_to_what_one_arm_can_hold(self):
        p = pilot(Game(wielding="nothing"))
        names = ["great mace", "halberd", "pike", "sledge hammer", "fire axe", "steak knife"]
        p.gear.weapons = lambda *_a: [(9 - i, n, "nearby", 2) for i, n in enumerate(names)]
        p.gear.wield = lambda name: name == "steak knife"
        self.assertTrue(p.gear.arm())


class BackToWork(unittest.TestCase):
    def setUp(self):
        self.g, self.fights = Game(), 0
        self.p = pilot(self.g)
        self.p.combat.pulp = lambda *_a: None
        self.p.combat.fight = self.fight

    def fight(self, _within):
        self.fights += 1
        self.g.quiet()
        if self.fights == 1:  # got away from it, and it waits where he worked
            self.g.s["pos"] = [104, 100, 0]

    def test_what_waits_on_the_way_back_is_fought(self):
        def walk(line):  # the walk ends beside it
            if line == "goto @100,100" and self.fights == 1:
                self.g.enemy(dist=1, dx=1)
                return self.g.reply(stopped="an enemy")
            return self.g(line)
        self.p.game.send = walk
        self.g.events = [("use", lambda g: g.enemy())]
        try:
            self.p.game.do("use hammer")
        except Interrupted as e:
            self.fail(f"given up: {e}")
        self.assertEqual(2, self.fights)
        self.assertEqual([100, 100, 0], self.g.s["pos"])


if __name__ == "__main__":
    unittest.main()
